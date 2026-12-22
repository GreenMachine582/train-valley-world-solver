"""Per-cell overlay geometry (perception/cell_geometry.py) and its board map schema 3.

Synthetic pinhole cameras as in test_perception_terrain.py; the last tests read the committed
EXP-007 terrace frame ``pan-mid-004``. Overlay geometry only: nothing here is a game rule.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from tvw_solver.perception import BoardCalibration, filters, terrain
from tvw_solver.perception import cell_geometry as cg
from tvw_solver.perception.board_map import (
    BoardMap,
    GeometryDetectorRef,
    SourceFrame,
    merge_board_map,
)
from tvw_solver.perception.cells import candidate_cells

CX, CY = 720.0, 540.0
PROFILE = "session/calibration.json"
ROOT = Path(__file__).resolve().parents[2]
EXP7_PROFILE = ROOT / "experiments" / "evidence" / "exp-007" / "calibration-session.json"


def projection(
    focal: float = 4100.0, elevation: float = 54.7, yaw: float = 45.0, distance: float = 120.0,
    target: tuple[float, float] = (10.0, 10.0),
) -> NDArray[np.float64]:  # fmt: skip
    """3 x 4 projection of board (u, v, h, 1), h up, looking at ``target``."""
    e, a = np.radians(elevation), np.radians(yaw)
    forward = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), -np.sin(e)])
    right = np.array([np.sin(a), -np.cos(a), 0.0])
    down = np.cross(forward, right)
    r = np.stack([right, down, forward])
    centre = np.array([*target, 0.0]) - distance * forward
    k = np.array([[focal, 0.0, CX], [0.0, focal, CY], [0.0, 0.0, 1.0]])
    p = k @ np.column_stack([r, -r @ centre])
    return np.asarray(p / p[2, 3], dtype=np.float64)


def frame_camera(p: NDArray[np.float64], frame_id: str) -> cg.FrameCamera:
    h = np.asarray(p[:, [0, 1, 3]], dtype=np.float64)
    return cg.FrameCamera(frame_id, f"sha256:{frame_id}", h, terrain.fit_camera(h, (CX, CY)))


def true_px(p: NDArray[np.float64], u: float, v: float, h: float) -> tuple[float, float]:
    q = p @ np.array([u, v, h, 1.0])
    return float(q[0] / q[2]), float(q[1] / q[2])


def shapes(g: cg.Geometry, cam: cg.FrameCamera, cells: list[tuple[int, int]]) -> dict:  # type: ignore[type-arg]
    return {(s.u, s.v): s for s in cg.cell_shapes(g, cam, cells)}


NEIGHBOURS = [(4, 4), (5, 4), (4, 5), (5, 5)]  # the four cells that touch vertex (5, 5)


# -- linked and unlinked corners --------------------------------------------------------------


def test_moving_a_linked_vertex_moves_every_cell_that_touches_it() -> None:
    cam = frame_camera(projection(), "a")
    g = cg.apply_edit(cg.Geometry(), cg.GeometryEdit("move-vertex", u=5, v=5, h=0.5))
    assert g.vertices[(5, 5)] == cg.VertexPoint(0.0, 0.0, 0.5, "human", True)
    flat = shapes(cg.Geometry(), cam, [*NEIGHBOURS, (7, 7)])
    moved = shapes(g, cam, [*NEIGHBOURS, (7, 7)])
    # corner k of each neighbour that sits on vertex (5, 5)
    for (u, v), k in zip(NEIGHBOURS, (2, 3, 1, 0), strict=True):
        assert cg.corner_vertex(u, v, k) == (5, 5)
        assert moved[(u, v)].polygon[k] != pytest.approx(flat[(u, v)].polygon[k], abs=0.5)
        assert moved[(u, v)].polygon[k] == pytest.approx(cam.project(5, 5, 0.5))
        assert moved[(u, v)].corners[k].known and moved[(u, v)].corners[k].linked
    assert moved[(7, 7)].polygon == flat[(7, 7)].polygon


def test_an_unlinked_corner_moves_only_its_own_cell() -> None:
    cam = frame_camera(projection(), "a")
    g = cg.apply_edit(cg.Geometry(), cg.GeometryEdit("move-corner", u=4, v=4, corner=2, h=-0.5))
    assert g.vertices == {} and not g.cell_corners(4, 4)[2].linked
    flat = shapes(cg.Geometry(), cam, NEIGHBOURS)
    moved = shapes(g, cam, NEIGHBOURS)
    assert moved[(4, 4)].polygon[2] == pytest.approx(cam.project(5, 5, -0.5))
    for key in NEIGHBOURS[1:]:
        assert moved[key].polygon == flat[key].polygon
    # moving the shared vertex now leaves the unlinked corner where it is
    g2 = cg.apply_edit(g, cg.GeometryEdit("move-vertex", u=5, v=5, h=1.0))
    again = shapes(g2, cam, NEIGHBOURS)
    assert again[(4, 4)].polygon[2] == moved[(4, 4)].polygon[2]
    assert again[(5, 5)].polygon[0] == pytest.approx(cam.project(5, 5, 1.0))
    # relinked, it follows the vertex again
    g3 = cg.apply_edit(g2, cg.GeometryEdit("relink", u=4, v=4, corner=2))
    assert (4, 4) not in g3.corners
    assert shapes(g3, cam, [(4, 4)])[(4, 4)].polygon[2] == pytest.approx(cam.project(5, 5, 1.0))


def test_unlink_keeps_the_corner_where_it_is_drawn() -> None:
    g = cg.apply_edit(cg.Geometry(), cg.GeometryEdit("move-vertex", u=5, v=5, du=0.1, h=0.5))
    g = cg.apply_edit(g, cg.GeometryEdit("unlink", u=5, v=5, corner=0))
    assert g.cell_corners(5, 5)[0] == cg.Corner(False, 0.1, 0.0, 0.5, "human")


def test_raising_a_cluster_moves_each_shared_vertex_once_and_stretches_the_rim() -> None:
    cluster = [(0, 0), (1, 0), (0, 1), (1, 1)]
    g = cg.apply_edit(cg.Geometry(), cg.GeometryEdit("raise", cells=tuple(cluster), dh=0.5))
    assert set(g.vertices) == {(u, v) for u in range(3) for v in range(3)}
    assert {p.h for p in g.vertices.values()} == {0.5}
    g = cg.apply_edit(g, cg.GeometryEdit("raise", cells=((0, 0),), dh=0.5))
    assert g.vertices[(0, 0)].h == 1.0 and g.vertices[(1, 1)].h == 1.0
    assert g.vertices[(2, 2)].h == 0.5
    cam = frame_camera(projection(), "a")
    rim = shapes(g, cam, [(2, 2)])[(2, 2)]  # outside the cluster: one corner raised
    assert rim.polygon[0] == pytest.approx(cam.project(2, 2, 0.5))
    assert rim.polygon[2] == pytest.approx(cam.project(3, 3, 0.0))


def test_nudges_move_one_point_in_one_frame() -> None:
    cam_a, cam_b = frame_camera(projection(), "a"), frame_camera(projection(), "b")
    g = cg.apply_edit(
        cg.Geometry(), cg.GeometryEdit("nudge", frame_id="a", u=5, v=5, dx=2.0, dy=-1.0)
    )
    a, b = shapes(g, cam_a, NEIGHBOURS), shapes(g, cam_b, NEIGHBOURS)
    flat = shapes(cg.Geometry(), cam_a, NEIGHBOURS)
    x, y = flat[(5, 5)].polygon[0]
    assert a[(5, 5)].polygon[0] == pytest.approx((x + 2.0, y - 1.0))
    assert a[(4, 4)].polygon[2] == pytest.approx((x + 2.0, y - 1.0))  # every linked corner
    assert b[(5, 5)].polygon[0] == pytest.approx((x, y))
    cleared = cg.apply_edit(g, cg.GeometryEdit("nudge", frame_id="a", u=5, v=5, dx=0, dy=0))
    assert cleared.nudges == ()


def test_bad_edits_are_refused() -> None:
    with pytest.raises(ValueError, match="corner must be 0..3"):
        cg.apply_edit(cg.Geometry(), cg.GeometryEdit("unlink", u=0, v=0, corner=4))
    with pytest.raises(ValueError, match="needs dh"):
        cg.apply_edit(cg.Geometry(), cg.GeometryEdit("raise", cells=((0, 0),)))
    with pytest.raises(ValueError, match="needs u, v"):
        cg.apply_edit(cg.Geometry(), cg.GeometryEdit("move-vertex"))


# -- unknown vertices ---------------------------------------------------------------------------


def test_unknown_vertices_are_interpolated_where_enclosed_else_flat() -> None:
    known = {(0, 0): cg.VertexPoint(h=0.5), (4, 0): cg.VertexPoint(h=0.5)}
    known |= {(2, -2): cg.VertexPoint(h=0.5), (2, 3): cg.VertexPoint(h=0.0)}
    res = cg.Resolver(cg.Geometry(known))
    du, dv, h, ok = res.vertex(2, 0)  # enclosed along u (0.5, 0.5) and v (0.5, 0.0 at 2/5)
    assert (du, dv, ok) == (0.0, 0.0, False)
    assert h == pytest.approx((0.5 + (0.5 + (0.0 - 0.5) * 2 / 5)) / 2)
    assert res.vertex(1, 0)[2] == pytest.approx(0.5)  # enclosed along u only
    assert res.vertex(30, 30) == (0.0, 0.0, 0.0, False)  # nothing around: flat, unknown
    assert res.vertex(0, 0) == (0.0, 0.0, 0.5, True)


# -- projection across frames --------------------------------------------------------------------


def test_one_edit_is_drawn_where_each_frames_camera_sees_that_board_point() -> None:
    p_a = projection()
    p_b = projection(distance=60.0, target=(14.0, 8.0))  # zoomed in and panned
    g = cg.apply_edits(
        cg.Geometry(),
        [
            cg.GeometryEdit("move-vertex", u=5, v=5, du=0.2, h=0.5),
            cg.GeometryEdit("move-corner", u=8, v=6, corner=1, dv=-0.1, h=-0.5),
        ],
    )
    for p, fid in ((p_a, "a"), (p_b, "b")):
        cam = frame_camera(p, fid)
        s = shapes(g, cam, [(5, 5), (8, 6)])
        assert s[(5, 5)].polygon[0] == pytest.approx(true_px(p, 5.2, 5.0, 0.5), abs=1e-6)
        assert s[(8, 6)].polygon[1] == pytest.approx(true_px(p, 9.0, 5.9, -0.5), abs=1e-6)
        assert s[(8, 6)].polygon[0] == pytest.approx(true_px(p, 8.0, 6.0, 0.0), abs=1e-6)


def test_a_camera_without_perspective_draws_flat() -> None:
    h = np.array([[20.0, 20.0, 300.0], [15.0, -15.0, 200.0], [0.0, 0.0, 1.0]])
    cam = cg.FrameCamera("a", "sha256:a", h, terrain.fit_camera(h, (CX, CY)))
    assert cam.camera is None
    g = cg.apply_edit(cg.Geometry(), cg.GeometryEdit("move-vertex", u=1, v=1, h=0.5))
    assert shapes(g, cam, [(1, 1)])[(1, 1)].polygon[0] == pytest.approx((340.0, 200.0))


# -- the detector's vertex table -----------------------------------------------------------------


def _reading(heights: dict[tuple[int, int], float]) -> cg.FrameGeometry:
    cam = frame_camera(projection(), "x")
    return cg.FrameGeometry(cam, heights, frozenset(), ())


def test_vertices_are_known_where_every_clear_reading_agrees() -> None:
    a = _reading({(0, 0): 0.5, (1, 0): 0.0, (2, 0): 0.5})
    b = _reading({(0, 0): 0.5, (1, 0): -0.5})
    table = cg.detect_vertices([a, b])
    assert table == {(0, 0): cg.VertexPoint(h=0.5), (2, 0): cg.VertexPoint(h=0.5)}


def test_merge_keeps_human_vertices_and_replaces_detector_ones() -> None:
    old = {(0, 0): cg.VertexPoint(h=0.5), (1, 1): cg.VertexPoint(h=1.0, source="human")}
    new = {(0, 0): cg.VertexPoint(h=0.0), (1, 1): cg.VertexPoint(h=0.5), (2, 2): cg.VertexPoint()}
    merged = cg.merge_vertices(old, new)
    assert merged == {
        (0, 0): cg.VertexPoint(h=0.0),
        (1, 1): cg.VertexPoint(h=1.0, source="human"),
        (2, 2): cg.VertexPoint(),
    }
    assert cg.merge_vertices(old, None) == old


def test_snap_and_clear_fits() -> None:
    assert cg.snap(0.483, 0.5) == 0.5 and cg.snap(-0.02, 0.5) == 0.0
    cfg = cg.GeometryConfig()
    fit = terrain.PatchHeight((0, 0), 0.49, 0.6, (1, 0), 2.0, 3.0)
    assert cg._clear_height(fit, cfg) == 0.5
    assert cg._clear_height(terrain.PatchHeight((0, 0), 0.49, 1.2, (1, 0), 2.0, 3.0), cfg) is None
    assert cg._clear_height(terrain.PatchHeight((0, 0), 0.49, 0.6, (1, 0), 2.0, 1.1), cfg) is None
    assert cg._clear_height(terrain.PatchHeight((0, 0), 0.32, 0.6, (1, 0), 2.0, 3.0), cfg) is None
    assert cg.GeometryConfig.from_dict(cfg.to_dict()) == cfg
    with pytest.raises(ValueError, match="unknown geometry config keys"):
        cg.GeometryConfig.from_dict({"nope": 1})


# -- the board map, schema 3 ---------------------------------------------------------------------


def _frames() -> list[SourceFrame]:
    return [SourceFrame(f, f"{f}.png", f"sha256:{f}", None, False) for f in ("a", "b")]


def _geometry_map() -> BoardMap:
    board = merge_board_map(
        PROFILE, _frames(), {}, {},
        vertices={(0, 0): cg.VertexPoint(h=0.5), (3, 3): cg.VertexPoint(h=-0.5)},
        geometry_detector=GeometryDetectorRef(cg.VERSION, cg.GeometryConfig().to_dict()),
    )  # fmt: skip
    return board.edit_geometry(
        [
            cg.GeometryEdit("move-vertex", u=1, v=1, du=0.12345678, h=0.5),
            cg.GeometryEdit("move-corner", u=2, v=2, corner=3, h=-0.5),
            cg.GeometryEdit("nudge", frame_id="a", u=1, v=1, dx=1.5, dy=-0.25),
            cg.GeometryEdit("nudge", frame_id="b", u=2, v=2, corner=3, dx=-1.0, dy=0.0),
        ]
    )


def test_a_geometry_map_round_trips_through_json(tmp_path: Path) -> None:
    board = _geometry_map()
    assert BoardMap.from_dict(json.loads(board.to_json())) == board
    board.save(tmp_path / "map.json")
    assert BoardMap.load(tmp_path / "map.json") == board
    d = board.to_dict()
    assert d["schema"] == 3
    assert d["vertices"][1] == {
        "u": 1, "v": 1, "du": 0.1235, "dv": 0.0, "h": 0.5, "source": "human", "known": True,
    }  # fmt: skip
    cell = next(c for c in d["cells"] if (c["u"], c["v"]) == (2, 2))
    assert cell["corners"] == [{"linked": True}] * 3 + [
        {"linked": False, "du": 0.0, "dv": 0.0, "h": -0.5, "source": "human"}
    ]
    assert cell["terrain"] == "unknown"  # a blank record carries the corners
    assert [(n["frame_id"], n["corner"]) for n in d["nudges"]] == [("a", None), ("b", 3)]
    assert d["geometry_detector"]["version"] == cg.VERSION


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d["vertices"].append(dict(d["vertices"][0])), "listed twice"),
        (lambda d: d["vertices"][0].update(h="high"), "finite number"),
        (lambda d: d["vertices"][0].update(source="guess"), "unknown source"),
        (lambda d: d["nudges"][0].update(corner=7), "corner must be null or 0..3"),
        (lambda d: d["cells"][0].update(corners=[{"linked": True}] * 4), "only when one"),
        (lambda d: d["cells"][0].update(corners=[{"linked": True}]), "list of 4"),
        (lambda d: d.update(schema=2), "unknown keys"),
        (lambda d: d["geometry_detector"]["config"].update(nope=1), "unknown geometry config"),
    ],
)
def test_bad_geometry_is_refused(mutate, message: str) -> None:  # type: ignore[no-untyped-def]
    d = json.loads(_geometry_map().to_json())
    d["cells"].sort(key=lambda c: "corners" not in c)
    mutate(d)
    with pytest.raises(ValueError, match=message):
        BoardMap.from_dict(d)


def test_a_schema_2_map_loads_without_geometry() -> None:
    d = merge_board_map(PROFILE, _frames(), {}, {}).to_dict()
    for k in ("vertices", "nudges", "geometry_detector"):
        del d[k]
    d["schema"] = 2
    board = BoardMap.from_dict(d)
    assert board.vertices == {} and board.nudges == () and board.geometry.corners == {}


def test_a_rebuild_keeps_human_geometry_and_remeasures_the_detectors() -> None:
    old = _geometry_map()
    new = merge_board_map(
        PROFILE, _frames(), {}, {}, existing=old,
        vertices={(0, 0): cg.VertexPoint(h=0.0), (1, 1): cg.VertexPoint(h=-0.5)},
    )  # fmt: skip
    assert new.vertices[(0, 0)] == cg.VertexPoint(h=0.0)  # detector: measured again
    assert (3, 3) not in new.vertices  # detector, not measured this time
    assert new.vertices[(1, 1)] == old.vertices[(1, 1)]  # human
    assert new.geometry.corners == old.geometry.corners
    assert new.nudges == old.nudges
    labels_only = merge_board_map(PROFILE, _frames(), {}, {}, existing=old)
    assert labels_only.vertices == old.vertices
    assert labels_only.geometry_detector == old.geometry_detector


# -- a real terrace frame -------------------------------------------------------------------------

needs_exp7 = pytest.mark.skipif(not EXP7_PROFILE.is_file(), reason="EXP-007 evidence not present")


@needs_exp7
def test_the_served_polygons_sit_on_the_terrace_crossings_of_pan_mid_004() -> None:
    """EXP-008 follow-up: the flat overlay is off the +0.5 terrace by about 10 px; the geometry
    brings the off-plane crossings to within a few px of a drawn corner."""
    cal = BoardCalibration.load(EXP7_PROFILE)
    fc = cal.frames["pan-mid-004"]
    image = filters.load_rgb(ROOT / str(fc.path))
    fg = cg.measure_frame(image, fc)
    assert fg.camera.refit_points > 300 and fg.camera.camera is not None
    assert 54.5 < fg.camera.camera.elevation_deg < 55.0
    assert set(fg.heights.values()) == {0.0, 0.5}
    cells = candidate_cells(fc)
    flat = [fc.board_cell_polygon(u, v) for u, v in cells]
    served = [
        s.polygon for s in cg.cell_shapes(cg.Geometry(cg.frame_vertices(fg)), fg.camera, cells)
    ]
    off = np.abs(fg.grid_point_z) > 0.25
    before = cg.corner_distances(fg.grid_points[off], flat)
    after = cg.corner_distances(fg.grid_points[off], served)
    assert len(before) > 300 and len(after) > 300
    assert np.median(before) > 8.0
    assert np.median(after) < 1.0 and np.mean(after) < 0.25 * np.mean(before)
    # a second call is served from the cache
    assert cg.measure_frame(image, fc) is fg


@needs_exp7
def test_measure_frame_refuses_another_image() -> None:
    cal = BoardCalibration.load(EXP7_PROFILE)
    fc = cal.frames["pan-mid-003"]
    other = filters.load_rgb(ROOT / str(cal.frames["pan-mid-004"].path))
    with pytest.raises(ValueError, match="not the calibrated frame"):
        cg.measure_frame(other, fc)
