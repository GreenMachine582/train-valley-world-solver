"""Per-cell overlay geometry: where each board cell's four corners are drawn in a frame.

**Overlay geometry only, not a game rule.** The heights here say where the game draws its grid
lines on screen, so the studio's overlay sits on the picture around hills, cliffs and water. Which
level a cell is on, and whether a build is valid there, are found out live in the game; the
solver must not read a height as a level, as passability or as a build rule (AGENTS.md rule 1).

The model (the owner's, after EXP-008):

- **Every cell holds its own 4 corners**, in the order (u, v), (u+1, v), (u+1, v+1), (u, v+1).
  Each corner is a 3-D board point (u + du, v + dv, h): ``du`` and ``dv`` in cells, ``h`` in cell
  lengths, positive towards the camera. A frame draws it through its own pinhole camera
  (`terrain.fit_camera` on the frame's ground homography), so one edit applies to every frame of
  the session.
- **Linked corners** (the default) take their value from the shared vertex table, keyed by board
  vertex: every cell that touches the vertex with a linked corner moves with it, so a terrace
  cluster moves as one. An **unlinked** corner holds its own (du, dv, h) and distorts only its
  cell. A cliff is a cell like any other, drawn stretched between its neighbours.
- A vertex missing from the table is **unknown**: it is interpolated from known vertices where
  it is enclosed along u or v (within ``enclose_radius``), else drawn flat (h = 0).
- A per-frame **nudge** (a 2-D screen offset, human only) moves one point in one frame: a vertex
  (every linked corner on it) or one unlinked corner.

The detector (`measure_frame`, `detect_vertices`): per frame, the grid's crossings
(`grid.crossing_score` maxima) are split into patches of one lattice phase
(`terrain.plane_patches`). The frame's homography is refitted on its main flat patch only (the
`pan-001` bias of EXP-008), the camera is fitted to that ground homography, and each patch's
height is fitted (`terrain.fit_patch_height`). A patch's vertices get its height snapped to
``height_step`` when the fit is clear: RMS at most ``max_rms_px``, the next-best relabelling at
least ``min_alias_ratio`` times worse, and the height within ``snap_tolerance`` of a step. A
vertex is known when every frame that reads it clearly gives the same snapped height.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any, Literal, get_args

import numpy as np
from numpy.typing import NDArray

from tvw_solver.perception import filters, grid, lattice, terrain
from tvw_solver.perception.calibration import FrameCalibration
from tvw_solver.perception.models import GridDetectionConfig

log = logging.getLogger(__name__)

VERSION = "cell-geometry-1"
CORNER_OFFSETS: tuple[tuple[int, int], ...] = ((0, 0), (1, 0), (1, 1), (0, 1))
DIGITS = 4  # du, dv, h and nudges are rounded to this many decimals when set
GRID_POINT_RMS_PX = 1.5  # patches fitting better than this count as the game's grid (EXP-008)

GeometrySource = Literal["detector", "human"]
GEOMETRY_SOURCES: tuple[str, ...] = get_args(GeometrySource)
Vertex = tuple[int, int]
Matrix = NDArray[np.float64]


def _r(x: float) -> float:
    return round(float(x), DIGITS) + 0.0  # + 0.0 turns -0.0 into 0.0


@dataclass(frozen=True)
class GeometryConfig:
    """Thresholds of the geometry detector and of the drawn model (module docstring)."""

    principal_point: tuple[float, float] | None = None  # None: the frame's centre
    height_step: float = 0.5
    max_rms_px: float = 1.0
    min_alias_ratio: float = 2.0
    snap_tolerance: float = 0.15
    min_patch_points: int = 12
    patch_tolerance: float = 0.12
    max_shift: int = 6
    flat_z: float = 0.05
    min_refit_points: int = 50
    refit_threshold_px: float = 2.0
    crossing_min_score: float = 0.15
    enclose_radius: int = 6

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.principal_point is not None:
            d["principal_point"] = list(self.principal_point)
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> GeometryConfig:
        names = {f.name for f in fields(cls)}
        extra = sorted(set(d) - names)
        if extra:
            raise ValueError(f"unknown geometry config keys: {', '.join(extra)}")
        kw = dict(d)
        if kw.get("principal_point") is not None:
            x, y = kw["principal_point"]
            kw["principal_point"] = (float(x), float(y))
        return cls(**kw)


# -- the stored model --------------------------------------------------------------------------


@dataclass(frozen=True)
class VertexPoint:
    """A shared vertex's 3-D offset from its board vertex: (u + du, v + dv) at height h."""

    du: float = 0.0
    dv: float = 0.0
    h: float = 0.0
    source: GeometrySource = "detector"
    known: bool = True


@dataclass(frozen=True)
class Corner:
    """One corner of one cell. Linked: the value is the vertex table's. Unlinked: its own
    (du, dv, h) from the corner's board vertex."""

    linked: bool = True
    du: float = 0.0
    dv: float = 0.0
    h: float = 0.0
    source: GeometrySource = "human"


LINKED = Corner()
ALL_LINKED: tuple[Corner, Corner, Corner, Corner] = (LINKED, LINKED, LINKED, LINKED)


@dataclass(frozen=True)
class Nudge:
    """A screen offset (pixels) of one point in one frame: vertex (u, v) when ``corner`` is
    None (it moves every linked corner on that vertex), else the unlinked corner ``corner`` of
    cell (u, v)."""

    frame_id: str
    u: int
    v: int
    corner: int | None
    dx: float
    dy: float

    @property
    def key(self) -> tuple[str, int, int, int | None]:
        return (self.frame_id, self.u, self.v, self.corner)


@dataclass(frozen=True)
class Geometry:
    """The overlay geometry of a board: the vertex table, the cells with an unlinked corner,
    and the nudges. Cells absent from ``corners`` have every corner linked."""

    vertices: Mapping[Vertex, VertexPoint] = field(default_factory=dict)
    corners: Mapping[Vertex, tuple[Corner, Corner, Corner, Corner]] = field(default_factory=dict)
    nudges: tuple[Nudge, ...] = ()

    def cell_corners(self, u: int, v: int) -> tuple[Corner, Corner, Corner, Corner]:
        return self.corners.get((u, v), ALL_LINKED)


def corner_vertex(u: int, v: int, k: int) -> Vertex:
    du, dv = CORNER_OFFSETS[k]
    return (u + du, v + dv)


class Resolver:
    """Resolves corners and vertices of one `Geometry`, with the interpolation of unknown
    vertices memoised."""

    def __init__(self, geometry: Geometry, enclose_radius: int = 6) -> None:
        self.geometry = geometry
        self.radius = enclose_radius
        self._memo: dict[Vertex, tuple[float, float, float, bool]] = {}

    def vertex(self, u: int, v: int) -> tuple[float, float, float, bool]:
        """(du, dv, h, known) of vertex (u, v)."""
        hit = self._memo.get((u, v))
        if hit is not None:
            return hit
        p = self.geometry.vertices.get((u, v))
        out = (p.du, p.dv, p.h, p.known) if p is not None else (*self._interpolate(u, v), False)
        self._memo[(u, v)] = out
        return out

    def _anchor(self, u: int, v: int) -> VertexPoint | None:
        p = self.geometry.vertices.get((u, v))
        return p if p is not None and p.known else None

    def _interpolate(self, u: int, v: int) -> tuple[float, float, float]:
        estimates: list[NDArray[np.float64]] = []
        for au, av in ((1, 0), (0, 1)):
            lo = hi = None
            for d in range(1, self.radius + 1):
                if lo is None and (p := self._anchor(u - au * d, v - av * d)) is not None:
                    lo = (d, p)
                if hi is None and (p := self._anchor(u + au * d, v + av * d)) is not None:
                    hi = (d, p)
                if lo is not None and hi is not None:
                    break
            if lo is None or hi is None:
                continue
            t = lo[0] / (lo[0] + hi[0])
            a = np.array([lo[1].du, lo[1].dv, lo[1].h])
            b = np.array([hi[1].du, hi[1].dv, hi[1].h])
            estimates.append(a + (b - a) * t)
        if not estimates:
            return 0.0, 0.0, 0.0
        m = np.mean(estimates, axis=0)
        return float(m[0]), float(m[1]), float(m[2])

    def corner(self, u: int, v: int, k: int) -> tuple[float, float, float, bool, bool]:
        """Board point (u', v', h) of corner k of cell (u, v), whether known, whether linked."""
        c = self.geometry.cell_corners(u, v)[k]
        bu, bv = corner_vertex(u, v, k)
        if c.linked:
            du, dv, h, known = self.vertex(bu, bv)
            return bu + du, bv + dv, h, known, True
        return bu + c.du, bv + c.dv, c.h, True, False


# -- frames: camera and projection -------------------------------------------------------------


@dataclass(frozen=True)
class FrameCamera:
    """How one frame draws board points: its ground homography and the pinhole camera fitted
    to it (None when the homography has no usable perspective: heights are then not drawn).
    ``refit_points`` is the number of flat crossings the homography was refitted on (0: the
    profile's own homography), ``refit_shift_px`` the largest move of a vertex that caused."""

    frame_id: str
    content_hash: str
    homography: Matrix
    camera: terrain.CameraFit | None
    refit_points: int = 0
    refit_shift_px: float = 0.0

    @property
    def projection(self) -> Matrix:
        """3 x 4: board (u, v, h, 1) to homogeneous pixels."""
        if self.camera is not None:
            return self.camera.projection
        h = self.homography
        return np.column_stack([h[:, 0], h[:, 1], np.zeros(3), h[:, 2]])

    def project_many(self, uvh: NDArray[np.float64]) -> NDArray[np.float64]:
        p = np.asarray(uvh, dtype=np.float64).reshape(-1, 3)
        q = np.column_stack([p, np.ones(len(p))]) @ self.projection.T
        return np.asarray(q[:, :2] / q[:, 2:3], dtype=np.float64)

    def project(self, u: float, v: float, h: float = 0.0) -> tuple[float, float]:
        x, y = self.project_many(np.array([[u, v, h]]))[0]
        return float(x), float(y)


def principal_point(frame: FrameCalibration, config: GeometryConfig) -> tuple[float, float]:
    return config.principal_point or (frame.width / 2.0, frame.height / 2.0)


def flat_camera(frame: FrameCalibration, config: GeometryConfig | None = None) -> FrameCamera:
    """The frame's camera on its profile homography, without looking at the image."""
    cfg = config or GeometryConfig()
    h = frame.board_to_screen_matrix
    return FrameCamera(
        frame.frame_id, frame.content_hash, h, terrain.fit_camera(h, principal_point(frame, cfg))
    )


@dataclass(frozen=True)
class CornerShape:
    point: tuple[float, float, float]  # the 3-D board point drawn
    linked: bool
    known: bool
    nudge: tuple[float, float]


@dataclass(frozen=True)
class CellShape:
    """One cell as a frame draws it: the polygon (pixels) and its corners."""

    u: int
    v: int
    polygon: tuple[tuple[float, float], ...]
    corners: tuple[CornerShape, ...]

    @property
    def known(self) -> bool:
        return all(c.known for c in self.corners)


def cell_shapes(
    geometry: Geometry,
    camera: FrameCamera,
    cells: Iterable[Vertex],
    config: GeometryConfig | None = None,
) -> list[CellShape]:
    """Each cell's polygon in the camera's frame: its 4 corners (linked: the vertex table,
    unlinked: its own point) projected, plus the frame's nudges."""
    cfg = config or GeometryConfig()
    res = Resolver(geometry, cfg.enclose_radius)
    nudges = {n.key[1:]: (n.dx, n.dy) for n in geometry.nudges if n.frame_id == camera.frame_id}
    cells = list(cells)
    pts = np.empty((len(cells) * 4, 3))
    meta: list[tuple[bool, bool, tuple[float, float]]] = []
    for i, (u, v) in enumerate(cells):
        for k in range(4):
            bu, bv, h, known, linked = res.corner(u, v, k)
            pts[i * 4 + k] = (bu, bv, h)
            key = (*corner_vertex(u, v, k), None) if linked else (u, v, k)
            meta.append((linked, known, nudges.get(key, (0.0, 0.0))))
    xy = camera.project_many(pts) if cells else np.empty((0, 2))
    out = []
    for i, (u, v) in enumerate(cells):
        poly = []
        corners = []
        for k in range(4):
            linked, known, nudge = meta[i * 4 + k]
            x, y = xy[i * 4 + k]
            poly.append((float(x + nudge[0]), float(y + nudge[1])))
            p = pts[i * 4 + k]
            corners.append(
                CornerShape((float(p[0]), float(p[1]), float(p[2])), linked, known, nudge)
            )
        out.append(CellShape(u, v, tuple(poly), tuple(corners)))
    return out


# -- the detector ------------------------------------------------------------------------------


@dataclass(frozen=True)
class PatchReading:
    points: int
    z: float
    rms_px: float
    alias_rms_px: float
    height: float | None  # the snapped height when the fit is clear, else None


@dataclass(frozen=True)
class FrameGeometry:
    """What one frame shows of the geometry: its camera, the snapped heights of the vertices it
    reads clearly, the vertices it sees but does not resolve, and the grid crossings of its
    well-fitting patches (pixels, with their patch's height) for measurements."""

    camera: FrameCamera
    heights: Mapping[Vertex, float]
    unclear: frozenset[Vertex]
    patches: tuple[PatchReading, ...]
    grid_points: NDArray[np.float64] = field(default_factory=lambda: np.empty((0, 2)))
    grid_point_z: NDArray[np.float64] = field(default_factory=lambda: np.empty(0))


def snap(z: float, step: float) -> float:
    return round(z / step) * step + 0.0


def _clear_height(fit: terrain.PatchHeight, cfg: GeometryConfig) -> float | None:
    if fit.rms_px > cfg.max_rms_px or fit.alias_rms_px < cfg.min_alias_ratio * fit.rms_px:
        return None
    s = snap(fit.z, cfg.height_step)
    return s if abs(fit.z - s) <= cfg.snap_tolerance else None


def _ground_refit(
    points: lattice.Points,
    weights: NDArray[np.float64],
    h0: Matrix,
    camera: terrain.CameraFit,
    cfg: GeometryConfig,
) -> tuple[Matrix, int, float]:
    """The homography refitted on the main flat patch, with its point count and the largest
    vertex move; ``(h0, 0, 0.0)`` when there is no flat patch big enough."""
    patches = terrain.plane_patches(
        points, weights, h0, tolerance=cfg.patch_tolerance, min_points=cfg.min_patch_points
    )
    flat = []
    for p in patches:
        fit = terrain.fit_patch_height(p, camera, max_shift=cfg.max_shift)
        if fit is not None and abs(fit.z) < cfg.flat_z and fit.shift == (0, 0):
            flat.append(p)
    if not flat:
        return h0, 0, 0.0
    main = max(flat, key=lambda p: len(p.points))
    uv = main.labels.astype(np.float64)
    if len(uv) < cfg.min_refit_points:
        return h0, 0, 0.0
    h1 = lattice.fit_homography(uv, main.points)
    if h1 is None:
        return h0, 0, 0.0
    keep = lattice.residuals(h1, uv, main.points) < cfg.refit_threshold_px
    if int(keep.sum()) < cfg.min_refit_points:
        return h0, 0, 0.0
    h2 = lattice.fit_homography(uv[keep], main.points[keep])
    if h2 is None:
        return h0, 0, 0.0
    h2 = h2 / h2[2, 2]
    moved = np.linalg.norm(
        lattice.apply_homography(h0, uv) - lattice.apply_homography(h2, uv), axis=1
    )
    return np.asarray(h2, dtype=np.float64), int(keep.sum()), float(moved.max())


_CACHE: OrderedDict[tuple[Any, ...], FrameGeometry] = OrderedDict()
_CACHE_SIZE = 32
_LOCK = threading.Lock()


def measure_frame(
    image: filters.RgbArray,
    frame: FrameCalibration,
    config: GeometryConfig | None = None,
    grid_config: GridDetectionConfig | None = None,
) -> FrameGeometry:
    """The geometry one frame shows (module docstring). Results are cached per process by the
    frame's content hash, homography and configs. Raises ``ValueError`` when the image is not
    the calibrated frame (its content hash differs)."""
    cfg = config or GeometryConfig()
    gcfg = grid_config or GridDetectionConfig()
    h0 = frame.board_to_screen_matrix
    key = (frame.content_hash, frame.frame_id, h0.tobytes(), cfg, gcfg)
    if filters.content_hash(image) != frame.content_hash:  # also on a cache hit
        raise ValueError(f"frame {frame.frame_id!r}: the image is not the calibrated frame")
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
            return hit
    result = _measure(image, frame, cfg, gcfg)
    with _LOCK:
        _CACHE[key] = result
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
    return result


def _measure(
    image: filters.RgbArray, frame: FrameCalibration, cfg: GeometryConfig, gcfg: GridDetectionConfig
) -> FrameGeometry:
    h0 = frame.board_to_screen_matrix
    pp = principal_point(frame, cfg)
    cam0 = terrain.fit_camera(h0, pp)
    plain = FrameCamera(frame.frame_id, frame.content_hash, h0, cam0)
    gray = filters.to_gray(image)
    cs = grid.crossing_score(gray, grid.search_mask(gray.shape, gcfg), gcfg)
    if cs is None or cam0 is None:
        return FrameGeometry(plain, {}, frozenset(), ())
    centre = lattice.apply_homography(np.linalg.inv(h0), np.array([pp]))[0]
    pitch = terrain.local_pitch(h0, float(centre[0]), float(centre[1]))
    pts, w = terrain.crossing_points(
        cs.score, cs.level, min_score=cfg.crossing_min_score, nms_radius=max(5, round(0.2 * pitch))
    )
    h1, n_refit, moved = _ground_refit(pts, w, h0, cam0, cfg)
    cam1 = terrain.fit_camera(h1, pp) if n_refit else cam0
    if cam1 is None:  # the refit lost the perspective: keep the profile's homography
        h1, n_refit, moved, cam1 = h0, 0, 0.0, cam0
    camera = FrameCamera(frame.frame_id, frame.content_hash, h1, cam1, n_refit, moved)
    patches = terrain.plane_patches(
        pts, w, h1, tolerance=cfg.patch_tolerance, min_points=cfg.min_patch_points
    )
    heights: dict[Vertex, float] = {}
    seen: set[Vertex] = set()
    clash: set[Vertex] = set()
    readings = []
    grid_pts: list[NDArray[np.float64]] = []
    grid_z: list[NDArray[np.float64]] = []
    for p in patches:
        fit = terrain.fit_patch_height(p, cam1, max_shift=cfg.max_shift)
        if fit is None:
            continue
        height = _clear_height(fit, cfg)
        readings.append(PatchReading(len(p.points), fit.z, fit.rms_px, fit.alias_rms_px, height))
        if fit.rms_px <= GRID_POINT_RMS_PX:
            grid_pts.append(p.points)
            grid_z.append(np.full(len(p.points), fit.z))
        verts = p.labels + np.array(fit.shift, dtype=np.int64)
        for u, v in verts:
            key = (int(u), int(v))
            seen.add(key)
            if height is None:
                continue
            if key in heights and heights[key] != height:
                clash.add(key)
            heights[key] = height
    for key in clash:
        del heights[key]
    log.info(
        "frame geometry measured: %d clear vertices, %d unclear, refit on %d points",
        len(heights),
        len(seen - set(heights)),
        n_refit,
        extra={
            "event": "frame_geometry",
            "frame_id": frame.frame_id,
            "refit_points": n_refit,
            "refit_shift_px": round(moved, 3),
            "focal_px": round(cam1.focal_px, 1),
            "elevation_deg": round(cam1.elevation_deg, 3),
        },
    )
    return FrameGeometry(
        camera,
        heights,
        frozenset(seen - set(heights)),
        tuple(readings),
        np.concatenate(grid_pts) if grid_pts else np.empty((0, 2)),
        np.concatenate(grid_z) if grid_z else np.empty(0),
    )


def detect_vertices(frames: Iterable[FrameGeometry]) -> dict[Vertex, VertexPoint]:
    """The vertex table the frames agree on: a vertex is known when every frame that reads it
    clearly gives the same snapped height (frames that do not resolve it do not count)."""
    readings: dict[Vertex, set[float]] = {}
    for f in frames:
        for key, h in f.heights.items():
            readings.setdefault(key, set()).add(h)
    out = {k: VertexPoint(h=next(iter(s))) for k, s in sorted(readings.items()) if len(s) == 1}
    disagree = sum(1 for s in readings.values() if len(s) > 1)
    if disagree:
        log.info(
            "%d vertices read at different heights in different frames: left unknown",
            disagree,
            extra={"event": "geometry_vertices_disagree", "count": disagree},
        )
    return out


def frame_vertices(frame: FrameGeometry) -> dict[Vertex, VertexPoint]:
    """The vertex table of one frame alone (the overlay of a frame without a board map)."""
    return detect_vertices([frame])


def merge_vertices(
    existing: Mapping[Vertex, VertexPoint] | None,
    detected: Mapping[Vertex, VertexPoint] | None,
) -> dict[Vertex, VertexPoint]:
    """A rebuild's vertex table: human vertices are kept; detector vertices are replaced by
    ``detected`` (kept as they are when nothing was detected, ``detected`` None)."""
    old = dict(existing or {})
    if detected is None:
        return dict(sorted(old.items()))
    out = {k: p for k, p in old.items() if p.source == "human"}
    for k, p in detected.items():
        out.setdefault(k, p)
    return dict(sorted(out.items()))


# -- edits -------------------------------------------------------------------------------------

GeometryOp = Literal[
    "move-vertex", "move-corner", "unlink", "relink", "raise", "nudge", "forget-vertex"
]
GEOMETRY_OPS: tuple[str, ...] = get_args(GeometryOp)


@dataclass(frozen=True)
class GeometryEdit:
    """One person's geometry edit (`apply_edit`):

    - ``move-vertex`` (u, v; any of du, dv, h): sets the shared vertex (u, v).
    - ``move-corner`` (u, v, corner; any of du, dv, h): unlinks corner ``corner`` of cell (u, v)
      if linked, and sets its own point.
    - ``unlink`` (u, v, corner): unlinks the corner at its current point; ``relink`` links it.
    - ``raise`` (cells, dh): moves every corner of the cells by dh (each shared vertex once).
    - ``nudge`` (frame_id, u, v, corner or None, dx, dy): sets a screen offset (0, 0 removes it).
    - ``forget-vertex`` (u, v): removes the vertex from the table (unknown again).
    """

    op: GeometryOp
    u: int | None = None
    v: int | None = None
    corner: int | None = None
    du: float | None = None
    dv: float | None = None
    h: float | None = None
    cells: tuple[Vertex, ...] = ()
    dh: float | None = None
    frame_id: str | None = None
    dx: float | None = None
    dy: float | None = None


def _need(e: GeometryEdit, *names: str) -> None:
    missing = [n for n in names if getattr(e, n) is None]
    if missing:
        raise ValueError(f"{e.op}: needs {', '.join(missing)}")


def _corner_index(e: GeometryEdit) -> int:
    if e.corner is None or not 0 <= e.corner <= 3:
        raise ValueError(f"{e.op}: corner must be 0..3")
    return e.corner


def apply_edit(g: Geometry, e: GeometryEdit, enclose_radius: int = 6) -> Geometry:
    """``g`` with one edit applied (`GeometryEdit`). Raises ``ValueError`` on a malformed one."""
    if e.op not in GEOMETRY_OPS:
        raise ValueError(f"unknown geometry edit {e.op!r}")
    res = Resolver(g, enclose_radius)
    vertices = dict(g.vertices)
    corners = dict(g.corners)
    if e.op in ("move-vertex", "forget-vertex"):
        _need(e, "u", "v")
        assert e.u is not None and e.v is not None
        if e.op == "forget-vertex":
            vertices.pop((e.u, e.v), None)
        else:
            du, dv, h, _ = res.vertex(e.u, e.v)
            vertices[(e.u, e.v)] = VertexPoint(
                _r(du if e.du is None else e.du),
                _r(dv if e.dv is None else e.dv),
                _r(h if e.h is None else e.h),
                "human",
                True,
            )
        return replace(g, vertices=dict(sorted(vertices.items())))
    if e.op in ("move-corner", "unlink", "relink"):
        _need(e, "u", "v")
        assert e.u is not None and e.v is not None
        k = _corner_index(e)
        cell = list(g.cell_corners(e.u, e.v))
        if e.op == "relink":
            cell[k] = LINKED
        else:
            bu, bv, h, _, _ = res.corner(e.u, e.v, k)
            vu, vv = corner_vertex(e.u, e.v, k)
            du, dv = bu - vu, bv - vv
            if e.op == "move-corner":
                du = du if e.du is None else e.du
                dv = dv if e.dv is None else e.dv
                h = h if e.h is None else e.h
            cell[k] = Corner(False, _r(du), _r(dv), _r(h), "human")
        return _with_cell(g, corners, (e.u, e.v), cell)
    if e.op == "raise":
        _need(e, "dh")
        assert e.dh is not None
        if not e.cells:
            raise ValueError("raise: needs cells")
        moved: set[Vertex] = set()
        for u, v in dict.fromkeys(e.cells):
            cell = list(g.cell_corners(u, v))
            for k, c in enumerate(cell):
                if c.linked:
                    key = corner_vertex(u, v, k)
                    if key not in moved:
                        moved.add(key)
                        du, dv, h, _ = res.vertex(*key)
                        vertices[key] = VertexPoint(_r(du), _r(dv), _r(h + e.dh), "human", True)
                else:
                    cell[k] = replace(c, h=_r(c.h + e.dh), source="human")
            if any(not c.linked for c in cell):
                corners[(u, v)] = (cell[0], cell[1], cell[2], cell[3])
        return replace(
            g, vertices=dict(sorted(vertices.items())), corners=dict(sorted(corners.items()))
        )
    # nudge
    _need(e, "frame_id", "u", "v", "dx", "dy")
    assert e.frame_id is not None and e.u is not None and e.v is not None
    assert e.dx is not None and e.dy is not None
    if e.corner is not None:
        _corner_index(e)
    n = Nudge(e.frame_id, e.u, e.v, e.corner, _r(e.dx), _r(e.dy))
    nudges = {x.key: x for x in g.nudges}
    if n.dx == 0.0 and n.dy == 0.0:
        nudges.pop(n.key, None)
    else:
        nudges[n.key] = n
    return replace(g, nudges=sort_nudges(nudges.values()))


def _with_cell(
    g: Geometry,
    corners: dict[Vertex, tuple[Corner, Corner, Corner, Corner]],
    key: Vertex,
    cell: list[Corner],
) -> Geometry:
    if all(c.linked for c in cell):
        corners.pop(key, None)
    else:
        corners[key] = (cell[0], cell[1], cell[2], cell[3])
    return replace(g, corners=dict(sorted(corners.items())))


def sort_nudges(nudges: Iterable[Nudge]) -> tuple[Nudge, ...]:
    return tuple(
        sorted(nudges, key=lambda n: (n.frame_id, n.u, n.v, -1 if n.corner is None else n.corner))
    )


def apply_edits(g: Geometry, edits: Sequence[GeometryEdit], enclose_radius: int = 6) -> Geometry:
    for e in edits:
        g = apply_edit(g, e, enclose_radius)
    return g


# -- measurement -------------------------------------------------------------------------------


def corner_distances(
    points: NDArray[np.float64], polygons: Sequence[Sequence[tuple[float, float]]]
) -> NDArray[np.float64]:
    """For each point (a grid crossing), the distance in pixels to the nearest polygon corner.
    Points outside every polygon's bounding box (grown by half its size) are left out."""
    if not polygons or len(points) == 0:
        return np.empty(0)
    corners = np.unique(np.round(np.asarray(polygons, dtype=np.float64).reshape(-1, 2), 3), axis=0)
    boxes = np.asarray(polygons, dtype=np.float64)
    lo, hi = boxes.min(axis=1), boxes.max(axis=1)
    grow = 0.5 * (hi - lo)
    lo, hi = lo - grow, hi + grow
    out = []
    for chunk in np.array_split(points, max(1, len(points) // 512)):
        inside = (
            (chunk[:, None, 0] >= lo[None, :, 0])
            & (chunk[:, None, 0] <= hi[None, :, 0])
            & (chunk[:, None, 1] >= lo[None, :, 1])
            & (chunk[:, None, 1] <= hi[None, :, 1])
        ).any(axis=1)
        c = chunk[inside]
        if len(c):
            d = np.linalg.norm(c[:, None, :] - corners[None, :, :], axis=2)
            out.append(d.min(axis=1))
    return np.concatenate(out) if out else np.empty(0)


__all__ = [
    "ALL_LINKED",
    "CORNER_OFFSETS",
    "GEOMETRY_OPS",
    "GEOMETRY_SOURCES",
    "LINKED",
    "VERSION",
    "CellShape",
    "Corner",
    "CornerShape",
    "FrameCamera",
    "FrameGeometry",
    "Geometry",
    "GeometryConfig",
    "GeometryEdit",
    "Nudge",
    "PatchReading",
    "Resolver",
    "VertexPoint",
    "apply_edit",
    "apply_edits",
    "cell_shapes",
    "corner_distances",
    "corner_vertex",
    "detect_vertices",
    "flat_camera",
    "frame_vertices",
    "measure_frame",
    "merge_vertices",
    "snap",
]
