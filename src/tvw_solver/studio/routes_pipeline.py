"""Pipeline inspector endpoints (docs/studio-api.md): each runs one stage and returns its
intermediate data. Overlays and patches are PNG artefacts kept in a small in-memory store."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from tvw_solver.perception import BoardCalibration, FrameCalibration, detect_grid
from tvw_solver.perception.cells import (
    FEATURES,
    candidate_cells,
    cell_patches,
    class_scores,
    decide,
    patch_features,
)
from tvw_solver.perception.filters import encode_png
from tvw_solver.perception.models import GridModel
from tvw_solver.perception.overlay import render_overlay
from tvw_solver.studio.errors import StudioError, document_errors
from tvw_solver.studio.models import (
    CalibrateStageRequest,
    CalibrateStageResponse,
    CellsStageRequest,
    CellsStageResponse,
    CellStage,
    ConfigExport,
    ConfigExportRequest,
    GridStageRequest,
    GridStageResponse,
)
from tvw_solver.studio.workspace import Workspace, rgb8

ARTIFACT_URL = "/api/pipeline/artifact/"


def _posix_paths(profile: dict[str, Any]) -> dict[str, Any]:
    """Profile frame paths with ``/`` separators (the studio's path form) on every platform."""
    for item in [*profile["frames"], *profile["failures"]]:
        if isinstance(item.get("path"), str):
            item["path"] = item["path"].replace("\\", "/")
    return profile


def build_router(ws: Workspace) -> APIRouter:
    router = APIRouter(prefix="/api/pipeline")

    @router.post("/grid", response_model=GridStageResponse)
    def grid(req: GridStageRequest) -> GridStageResponse:
        cfg = ws.grid_config(req.configs.grid)
        image = ws.image(req.image).array
        reference = None if req.reference is None else ws.image(req.reference).array
        with document_errors("grid"):
            result = detect_grid(
                image,
                reference,
                cfg,
                image_path=Path(req.image),
                reference_path=None if req.reference is None else Path(req.reference),
            )
        if not isinstance(result, GridModel):
            return GridStageResponse(found=False, refusal=result.to_dict())
        base = reference if result.grid_frame == "reference" and reference is not None else image
        url = ARTIFACT_URL + ws.put_artifact(encode_png(render_overlay(base, result)))
        return GridStageResponse(found=True, model=result.to_dict(), overlay_url=url)

    @router.post("/calibrate", response_model=CalibrateStageResponse)
    def calibrate(req: CalibrateStageRequest) -> CalibrateStageResponse:
        grid_cfg = ws.grid_config(req.configs.grid)
        cal_cfg = ws.calibration_config(req.configs.calibration)
        frames = list(req.frames)
        if req.reference is not None:
            frames = [req.reference] + [f for f in frames if f != req.reference]
        stems = [Path(f).stem for f in frames]
        dupes = sorted({s for s in stems if stems.count(s) > 1})
        if not frames or dupes:
            raise StudioError(
                "invalid-document",
                f"frame names must be unique: {', '.join(dupes)}" if dupes else "no frames given",
            )
        images = {Path(f).stem: ws.image(f).array for f in frames}
        cal = BoardCalibration(cal_cfg, grid_cfg)
        stopped = False
        for i, f in enumerate(frames):
            result = cal.add_frame(images[Path(f).stem], frame_id=Path(f).stem, path=Path(f))
            if i == 0 and req.reference is not None and not isinstance(result, FrameCalibration):
                stopped = True  # an explicit reference that cannot calibrate anchors nothing
                break
        if req.retry_failed and not stopped:
            cal.retry_failed(images)
        return CalibrateStageResponse(
            profile=_posix_paths(cal.to_dict()),
            placed=list(cal.frames),
            failed=[x.frame_id for x in cal.failures],
        )

    @router.post("/cells", response_model=CellsStageResponse)
    def cells(req: CellsStageRequest) -> CellsStageResponse:
        cfg = ws.cell_config(req.configs.cells)
        model = ws.model(req.model)
        fc = ws.frame(req.profile, req.frame_id)
        image = ws.frame_image(fc).array
        visible = candidate_cells(fc, cfg)
        if req.cells is None:
            todo = visible
        else:
            todo = [(u, v) for u, v in req.cells]
            hidden = [c for c in todo if c not in set(visible)]
            if hidden:
                raise StudioError(
                    "invalid-document", f"cells not classifiable on this frame: {hidden[:5]}"
                )
        patches = cell_patches(image, fc.board_to_screen_matrix, todo, cfg)
        feats = patch_features(patches)
        scores = class_scores(model, feats, cfg.temperature)
        decisions = decide(model, feats, cfg)
        names = model.class_names
        out = []
        for i, (u, v) in enumerate(todo):
            png = encode_png(rgb8(patches[i]))
            out.append(
                CellStage(
                    u=u,
                    v=v,
                    patch_url=ARTIFACT_URL + ws.put_artifact(png),
                    features={n: float(x) for n, x in zip(FEATURES, feats[i], strict=True)},
                    scores={n: float(x) for n, x in zip(names, scores.posterior[i], strict=True)},
                    distances={n: float(x) for n, x in zip(names, scores.distance[i], strict=True)},
                    label=decisions[i][0],
                    unknown_reason=decisions[i][4],
                )
            )
        return CellsStageResponse(features=list(FEATURES), classes=list(names), cells=out)

    @router.post("/export-config", response_model=ConfigExport)
    def export_config(req: ConfigExportRequest) -> ConfigExport:
        return ConfigExport(
            grid=ws.grid_config(req.configs.grid).to_dict(),
            calibration=ws.calibration_config(req.configs.calibration).to_dict(),
            cells=ws.cell_config(req.configs.cells).to_dict(),
        )

    @router.get("/artifact/{artifact_id}")
    def artifact(artifact_id: str) -> Response:
        data = ws.artifact(artifact_id)
        if data is None:
            raise StudioError("not-found", f"no artefact {artifact_id!r} (evicted or never made)")
        return Response(data, media_type="image/png")

    return router
