"""Board map endpoints (docs/studio-api.md): build, read, edit, write and the cell view."""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Query

from tvw_solver.perception.board_map import (
    BoardMap,
    CellRecord,
    FrameEvidence,
    build_board_map,
    conflicting_cells,
    merge_summary,
)
from tvw_solver.perception.cell_labels import Tile
from tvw_solver.perception.cells import (
    CellClassifierConfig,
    candidate_cells,
    classify_cells,
)
from tvw_solver.perception.overlay import cell_crop_box
from tvw_solver.studio import geometry
from tvw_solver.studio.errors import StudioError, document_errors
from tvw_solver.studio.models import (
    BoardMapBuildRequest,
    BoardMapDocument,
    BoardMapEditRequest,
    BoardMapRead,
    BoardMapView,
    BoardMapWrite,
    CellConflicts,
    CellFrame,
    CellView,
    CropPolygon,
    GeometryEditRequest,
    GeometryEditResponse,
    LabelTile,
    WriteResult,
)
from tvw_solver.studio.routes_data import crop_url, load_label_file
from tvw_solver.studio.workspace import Workspace, sha256_of

log = logging.getLogger(__name__)

MAP_KIND = "tvw-board-map"


def board_view(board: BoardMap) -> BoardMapView:
    return BoardMapView(
        document=BoardMapDocument.model_validate(board.to_dict()),
        summary=merge_summary(board),
        conflicts=[
            CellConflicts(u=c.u, v=c.v, kinds=list(c.conflicts())) for c in conflicting_cells(board)
        ],
    )


def board_from_document(ws: Workspace, doc: BoardMapDocument) -> BoardMap:
    """The domain map of a request body, refusing a malformed one (422) or paths that leave the
    root (400)."""
    data: dict[str, Any] = doc.model_dump(by_alias=True)
    for cell in data["cells"]:
        if cell["hill"] is None:
            del cell["hill"]
        if cell["source"]["hill"] is None:
            del cell["source"]["hill"]
        if cell["corners"] is None:
            del cell["corners"]
        else:  # a linked corner's file form is {"linked": true}
            cell["corners"] = [
                {k: x for k, x in c.items() if x is not None} for c in cell["corners"]
            ]
    with document_errors("board map"):
        board = BoardMap.from_dict(data)
    ws.resolve(board.profile)
    for frame in board.frames:
        for p in (frame.image, frame.labels):
            if p is not None:
                ws.resolve(p)
    return board


def read_board(ws: Workspace, rel: str) -> tuple[BoardMap, bytes]:
    path = ws.existing_file(rel)
    data = path.read_bytes()
    with document_errors(rel):
        board = BoardMap.from_dict(json.loads(data.decode("utf-8")))
    return board, data


def build_router(ws: Workspace) -> APIRouter:
    router = APIRouter(prefix="/api/board-map")

    @router.get("", response_model=BoardMapRead, response_model_by_alias=True)
    def get_map(path: str) -> BoardMapRead:
        board, data = read_board(ws, path)
        return BoardMapRead(path=path, file_hash=sha256_of(data), **board_view(board).model_dump())

    @router.post("/build", response_model=BoardMapView, response_model_by_alias=True)
    def build(req: BoardMapBuildRequest) -> BoardMapView:
        cfg = ws.cell_config(req.configs.cells)
        cal = ws.calibration(req.profile)
        for fc in cal.frames.values():
            if fc.path is not None:
                ws.resolve(fc.path)  # the builder reads the frames relative to the root
        labels = [load_label_file(ws, p)[0] for p in req.label_files]
        model = ws.model(req.model) if req.model is not None else None
        existing = read_board(ws, req.base)[0] if req.base is not None else None
        with document_errors("board map"):
            board = build_board_map(
                ws.root,
                req.profile,
                labels,
                detect=req.detect,
                frame_ids=req.frame_ids,
                model=model,
                config=cfg,
                existing=existing,
            )
        return board_view(board)

    @router.post("/edit", response_model=BoardMapView, response_model_by_alias=True)
    def edit(req: BoardMapEditRequest) -> BoardMapView:
        board = board_from_document(ws, req.document)
        with document_errors("edit"):
            for e in req.edits:
                board = board.edit(
                    e.u,
                    e.v,
                    terrain=e.terrain,
                    flags=e.flags,
                    ignore=e.ignore,
                    slope=e.slope,
                    notes=e.notes,
                    validated=e.validated,
                )
        return board_view(board)

    @router.post("/geometry", response_model=GeometryEditResponse, response_model_by_alias=True)
    def edit_geometry(req: GeometryEditRequest) -> GeometryEditResponse:
        board = board_from_document(ws, req.document)
        if req.frame_id is not None:
            ws.frame(board.profile, req.frame_id)  # 404 / 409 before editing
        with document_errors("geometry edit"):
            board = board.edit_geometry([geometry.to_edit(e) for e in req.edits])
        frame = (
            None
            if req.frame_id is None
            else geometry.frame_cells(ws, board.profile, req.frame_id, board)
        )
        return GeometryEditResponse(**board_view(board).model_dump(by_alias=True), frame=frame)

    @router.put("", response_model=WriteResult)
    def put_map(req: BoardMapWrite) -> WriteResult:
        target = ws.writable_target(req.path)
        board = board_from_document(ws, req.document)
        if target.exists():
            current = target.read_bytes()
            if req.expected_hash != sha256_of(current):
                raise StudioError("conflict", f"{req.path} changed since it was read")
            try:
                BoardMap.from_dict(json.loads(current.decode("utf-8")))
            except ValueError as exc:
                raise StudioError(
                    "invalid-document", f"{req.path} exists and is not a board map"
                ) from exc
        elif req.expected_hash is not None:
            raise StudioError("conflict", f"{req.path} does not exist, but a hash was expected")
        data = board.to_json().encode("utf-8")
        Workspace.write_atomic(target, data)
        log.info("board map saved", extra={"event": "board_map_saved", "path": req.path})
        return WriteResult(path=req.path, file_hash=sha256_of(data))

    @router.get("/cell", response_model=CellView, response_model_by_alias=True)
    def cell(
        profile: str,
        u: int,
        v: int,
        label_files: Annotated[list[str] | None, Query()] = None,
        board_map: str | None = None,
    ) -> CellView:
        cal = ws.calibration(profile)
        board = geometry.read_board_for(ws, board_map, profile)
        polygons: dict[str, CropPolygon] = {}
        labels: dict[str, Tile] = {}
        for rel in label_files or []:
            lf, _ = load_label_file(ws, rel)
            if lf.profile != profile:
                raise StudioError("invalid-document", f"{rel} is a label file of {lf.profile}")
            for c in lf.cells:
                if (c.u, c.v) == (u, v):
                    labels[lf.calibration_frame_id] = c.tile
        model = ws.model(None)
        cfg = CellClassifierConfig()
        evidence: list[FrameEvidence] = []
        urls: dict[str, str] = {}
        for fid, fc in cal.frames.items():
            shown = (u, v) in set(candidate_cells(fc, cfg))
            label = labels.get(fid)
            detector, confidence = None, None
            if shown:
                try:
                    image = ws.frame_image(fc).array
                except StudioError as exc:
                    log.warning("frame %s skipped in the cell view: %s", fid, exc.detail)
                    shown = False
                else:
                    obs = classify_cells(image, fc, model, cfg, cells=[(u, v)]).observations[0]
                    detector, confidence = obs.label, round(obs.confidence, 4)
                    shape = geometry.cell_shape(ws, fc, board, u, v)
                    try:
                        box = cell_crop_box(fc, u, v, polygon=shape.polygon)
                    except ValueError:  # the drawn cell's box leaves the frame: flat crop
                        urls[fid] = crop_url(profile, fid, u, v)
                    else:
                        urls[fid] = crop_url(profile, fid, u, v, board_map, box=True)
                        polygons[fid] = CropPolygon(
                            width=box.width,
                            height=box.height,
                            polygon=box.to_crop(shape.polygon),
                            geometry_known=shape.known,
                        )
            if shown or label is not None:
                evidence.append(FrameEvidence(fid, label, detector, confidence))
        return CellView(
            u=u,
            v=v,
            frames=[
                CellFrame(
                    frame_id=e.frame_id,
                    label=None if e.label is None else LabelTile(**e.label.to_dict()),
                    detector=e.detector,
                    confidence=e.confidence,
                    agrees=None if e.label is None or e.detector is None else e.agrees,
                )
                for e in evidence
            ],
            conflicts=list(CellRecord(u, v, evidence=tuple(evidence)).conflicts()),
            crop_urls=urls,
            crop_polygons=polygons,
        )

    return router
