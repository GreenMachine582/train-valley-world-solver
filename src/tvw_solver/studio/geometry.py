"""The overlay geometry the studio serves (docs/studio-api.md, "Overlay geometry").

Thin glue over `perception.cell_geometry`: which vertex table a frame is drawn with (a board
map's, filled from the frame's own clear readings; or the frame's alone), the frame's camera,
and the API shapes. Overlay geometry only, not a game rule.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from tvw_solver.perception import cell_geometry as cg
from tvw_solver.perception.board_map import BoardMap
from tvw_solver.perception.calibration import FrameCalibration
from tvw_solver.perception.cells import candidate_cells
from tvw_solver.studio.errors import StudioError, document_errors
from tvw_solver.studio.models import (
    CellPolygon,
    CornerPoint,
    FrameCamera,
    FrameCells,
    GeometryKind,
)
from tvw_solver.studio.workspace import Workspace

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Served:
    geometry: cg.Geometry
    camera: cg.FrameCamera
    kind: GeometryKind


def measured(ws: Workspace, fc: FrameCalibration) -> cg.FrameGeometry | None:
    """The frame's own geometry reading, or None when its image is not available."""
    try:
        image = ws.frame_image(fc).array
    except StudioError as exc:
        log.info("frame %s drawn flat: %s", fc.frame_id, exc.detail)
        return None
    with document_errors(fc.frame_id):
        return cg.measure_frame(image, fc)


def served(ws: Workspace, fc: FrameCalibration, board: BoardMap | None) -> Served:
    """The geometry and camera a frame is drawn with (FrameCells.geometry)."""
    fg = measured(ws, fc)
    camera = fg.camera if fg is not None else cg.flat_camera(fc)
    vertices = cg.frame_vertices(fg) if fg is not None else {}
    if board is None:
        return Served(cg.Geometry(vertices), camera, "frame" if fg is not None else "flat")
    g = board.geometry
    return Served(cg.Geometry({**vertices, **g.vertices}, g.corners, g.nudges), camera, "board-map")


def read_board_for(ws: Workspace, rel: str | None, profile: str) -> BoardMap | None:
    """The board map at ``rel`` (None: none), refusing one of another profile (422)."""
    if rel is None:
        return None
    path = ws.existing_file(rel)
    with document_errors(rel):
        board = BoardMap.from_dict(json.loads(path.read_bytes().decode("utf-8")))
    check_profile(board, profile)
    return board


def check_profile(board: BoardMap, profile: str) -> None:
    if PurePosixPath(board.profile.replace("\\", "/")) != PurePosixPath(profile):
        raise StudioError(
            "invalid-document", f"the board map is of profile {board.profile!r}, not {profile!r}"
        )


def _matrix(m: Any) -> list[list[float]]:
    return [[float(x) for x in row] for row in m]


def camera_model(cam: cg.FrameCamera, fc: FrameCalibration) -> FrameCamera:
    pin = cam.camera
    return FrameCamera(
        projection=_matrix(cam.projection),
        ground_homography=_matrix(cam.homography),
        refit_points=cam.refit_points,
        refit_shift_px=round(cam.refit_shift_px, 3),
        focal_px=None if pin is None else round(pin.focal_px, 2),
        elevation_deg=None if pin is None else round(pin.elevation_deg, 4),
        principal_point=None if pin is None else pin.principal_point,
    )


def cell_polygon(shape: cg.CellShape) -> CellPolygon:
    return CellPolygon(
        u=shape.u,
        v=shape.v,
        polygon=list(shape.polygon),
        geometry_known=shape.known,
        corners=[
            CornerPoint(point=c.point, linked=c.linked, known=c.known, nudge=c.nudge)
            for c in shape.corners
        ],
    )


def frame_cells(
    ws: Workspace,
    profile: str,
    frame_id: str,
    board: BoardMap | None,
    board_path: str | None = None,
) -> FrameCells:
    fc = ws.frame(profile, frame_id)
    s = served(ws, fc, board)
    shapes = cg.cell_shapes(s.geometry, s.camera, candidate_cells(fc))
    return FrameCells(
        profile=profile,
        frame_id=frame_id,
        cells=[cell_polygon(c) for c in shapes],
        geometry=s.kind,
        board_map=board_path,
        camera=camera_model(s.camera, fc),
    )


def cell_shape(
    ws: Workspace, fc: FrameCalibration, board: BoardMap | None, u: int, v: int
) -> cg.CellShape:
    s = served(ws, fc, board)
    return cg.cell_shapes(s.geometry, s.camera, [(u, v)])[0]


def to_edit(e: Any) -> cg.GeometryEdit:
    """An API `GeometryEdit` as the perception one."""
    return cg.GeometryEdit(
        op=e.op,
        u=e.u,
        v=e.v,
        corner=e.corner,
        du=e.du,
        dv=e.dv,
        h=e.h,
        cells=tuple((int(a), int(b)) for a, b in e.cells),
        dh=e.dh,
        frame_id=e.frame_id,
        dx=e.dx,
        dy=e.dy,
    )
