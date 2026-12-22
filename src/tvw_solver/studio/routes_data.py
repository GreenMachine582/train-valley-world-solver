"""Health, defaults, sessions, frames, detection, label files and evaluation endpoints
(docs/studio-api.md). Thin routes over `tvw_solver.perception`."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, Response

from tvw_solver import __version__
from tvw_solver.perception.board_map import MAP_CLASSES, SLOPES
from tvw_solver.perception.calibration import CalibrationConfig, FrameCalibration
from tvw_solver.perception.cell_labels import (
    FLAGS,
    LABEL_CLASSES,
    NOT_DETECTED,
    TERRAINS,
    AxisEvaluation,
    Evaluation,
    LabelFile,
    decide_labelled,
    evaluate,
    evaluate_axes,
    labelled_features,
    load_labels,
    parse_labels,
)
from tvw_solver.perception.cells import (
    CLASSES,
    UNKNOWN,
    CellClassifierConfig,
    classify_cells,
)
from tvw_solver.perception.filters import encode_png
from tvw_solver.perception.models import GridDetectionConfig
from tvw_solver.perception.overlay import render_cell_crop
from tvw_solver.studio import geometry
from tvw_solver.studio.errors import StudioError, document_errors
from tvw_solver.studio.models import (
    AxisScore,
    ClassScore,
    ConfigSet,
    Defaults,
    DetectRequest,
    DetectResponse,
    EvalRequest,
    EvalResult,
    FrameCells,
    Health,
    LabelDocument,
    LabelFileInfo,
    LabelFileList,
    LabelRead,
    LabelWrite,
    Mistake,
    Observation,
    Session,
    SessionFrame,
    SessionSummary,
    WriteResult,
)
from tvw_solver.studio.workspace import Workspace, sha256_of

log = logging.getLogger(__name__)

LABELLER = "human (tvw-studio)"
HUMAN_REVIEWED = "human-reviewed"
PROFILE_KIND = "tvw-board-calibration"
LABELS_KIND = "tvw-cell-labels"


def today() -> str:
    return date.today().isoformat()


def load_label_file(ws: Workspace, rel: str) -> tuple[LabelFile, bytes]:
    """A label file under the root and its raw bytes. Refuses one whose image or profile path
    leaves the root (400), since the evaluators read them relative to the root."""
    path = ws.existing_file(rel)
    data = path.read_bytes()
    with document_errors(rel):
        lf = parse_labels(json.loads(data.decode("utf-8")), path)
    ws.resolve(lf.image)
    ws.resolve(lf.profile)
    return lf, data


def frame_label_files(ws: Workspace, profile: str) -> dict[str, list[str]]:
    """Label files of ``profile`` by the calibration frame they name."""
    out: dict[str, list[str]] = {}
    for path in ws.scan(LABELS_KIND):
        try:
            lf = load_labels(path)
        except (ValueError, KeyError, OSError):
            continue
        if Path(lf.profile).as_posix() == Path(profile).as_posix():
            out.setdefault(lf.calibration_frame_id, []).append(ws.rel(path))
    return out


def config_defaults() -> ConfigSet:
    return ConfigSet(
        grid=GridDetectionConfig().to_dict(),
        calibration=CalibrationConfig().to_dict(),
        cells=CellClassifierConfig().to_dict(),
    )


def _score(cls: str, ev: Evaluation) -> ClassScore:
    n = sum(ev.confusion.get(cls, {}).values())
    other = cls in NOT_DETECTED
    return ClassScore.model_validate(
        {
            "class": cls,
            "precision": None if other else ev.precision(cls),
            "recall": None if other else ev.recall(cls),
            "support": n,
        }
    )


def _axis_scores(ev: AxisEvaluation) -> list[AxisScore]:
    return [AxisScore(axis=a, **v) for a, v in ev.to_dict()["axes"].items()]


def build_router(ws: Workspace) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", version=__version__, root=str(ws.root))

    @router.get("/defaults", response_model=Defaults, response_model_by_alias=True)
    def defaults() -> Defaults:
        return Defaults(
            configs=config_defaults(),
            classes=list(CLASSES),
            terrains=list(TERRAINS),
            flags=list(FLAGS),
            label_classes=list(LABEL_CLASSES),
            map_classes=list(MAP_CLASSES),
            unknown=UNKNOWN,
            slopes=list(SLOPES),  # type: ignore[arg-type]
        )

    # -- sessions and frames ---------------------------------------------------------------

    @router.get("/sessions", response_model=list[SessionSummary])
    def sessions() -> list[SessionSummary]:
        out = []
        for path in ws.scan(PROFILE_KIND):
            rel = ws.rel(path)
            try:
                cal = ws.calibration(rel)
            except StudioError:
                continue
            out.append(
                SessionSummary(
                    profile=rel,
                    reference=cal.reference_id or "",
                    frame_count=len(cal.frames),
                    failure_count=len(cal.failures),
                )
            )
        return out

    @router.get("/sessions/frames", response_model=Session, response_model_by_alias=True)
    def session_frames(profile: str) -> Session:
        cal = ws.calibration(profile)
        labels = frame_label_files(ws, profile)
        frames = [
            SessionFrame(
                frame_id=fc.frame_id,
                path=ws.frame_image_path(fc),
                content_hash=fc.content_hash,
                width=fc.width,
                height=fc.height,
                board_to_screen=[list(map(float, r)) for r in fc.board_to_screen_matrix],
                region_board=list(fc.region_board),
                grid_rms_px=fc.grid_rms_px,
                label_files=labels.get(fc.frame_id, []),
            )
            for fc in cal.frames.values()
        ]
        return Session(
            profile=profile,
            reference=cal.reference_id or "",
            frames=frames,
            failures=[f.to_dict() for f in cal.failures],
        )

    @router.get("/frames/image")
    def frame_image(path: str) -> FileResponse:
        file = ws.existing_file(path)
        if file.suffix.lower() != ".png":
            raise StudioError("not-found", f"{path!r} is not a PNG frame")
        return FileResponse(file, media_type="image/png")

    @router.get("/frames/cells", response_model=FrameCells)
    def frame_cells(profile: str, frame_id: str, board_map: str | None = None) -> FrameCells:
        ws.frame(profile, frame_id)  # 404 / 409 before the map is read
        board = geometry.read_board_for(ws, board_map, profile)
        return geometry.frame_cells(ws, profile, frame_id, board, board_map)

    @router.get("/frames/crop")
    def frame_crop(
        profile: str,
        frame_id: str,
        u: int,
        v: int,
        pad: float = Query(0.5, ge=0.0, le=4.0),
        size: int = Query(128, ge=8, le=1024),
        board_map: str | None = None,
        geometry_box: bool = False,
    ) -> Response:
        """``geometry_box``: the box around the cell as drawn (`cell_geometry`), not flat."""
        fc = ws.frame(profile, frame_id)
        image = ws.frame_image(fc).array
        polygon = None
        if geometry_box or board_map is not None:
            board = geometry.read_board_for(ws, board_map, profile)
            polygon = geometry.cell_shape(ws, fc, board, u, v).polygon
        try:
            crop = render_cell_crop(image, fc, u, v, pad, size, polygon)
        except ValueError as exc:
            raise StudioError("not-found", str(exc)) from exc
        return Response(encode_png(crop), media_type="image/png")

    # -- detection -------------------------------------------------------------------------

    @router.post("/detect", response_model=DetectResponse)
    def detect(req: DetectRequest) -> DetectResponse:
        cfg = ws.cell_config(req.configs.cells)
        model = ws.model(req.model)
        fc = ws.frame(req.profile, req.frame_id)
        image = ws.frame_image(fc).array
        with document_errors(req.profile):
            result = classify_cells(
                image,
                fc,
                model,
                cfg,
                calibration_ref={"profile": req.profile},
                image_path=Path(fc.path) if fc.path else None,
            )
        return DetectResponse(
            profile=req.profile,
            frame_id=req.frame_id,
            observations=[Observation(**o.to_dict()) for o in result.observations],
            counts=result.counts,
            provenance=result.provenance.to_dict(),
        )

    # -- labels ----------------------------------------------------------------------------

    @router.get("/labels", response_model=LabelFileList)
    def labels() -> LabelFileList:
        files = []
        for path in ws.scan(LABELS_KIND):
            try:
                lf = load_labels(path)
            except (ValueError, KeyError, OSError) as exc:
                log.warning("skipping label file %s: %s", path, exc)
                continue
            files.append(
                LabelFileInfo(
                    path=ws.rel(path),
                    frame_id=lf.frame_id,
                    split=lf.split,
                    review=lf.review,
                    cell_count=len(lf.cells),
                )
            )
        return LabelFileList(files=files)

    @router.get("/labels/file", response_model=LabelRead, response_model_by_alias=True)
    def read_labels(path: str) -> LabelRead:
        lf, data = load_label_file(ws, path)
        return LabelRead(
            path=path,
            file_hash=sha256_of(data),
            document=LabelDocument.model_validate(lf.to_dict()),
        )

    @router.put("/labels/file", response_model=WriteResult)
    def write_labels(req: LabelWrite) -> WriteResult:
        target = ws.writable_target(req.path)
        old_labeller: str | None = None
        old_review: str | None = None
        if target.exists():
            current = target.read_bytes()
            if req.expected_hash != sha256_of(current):
                raise StudioError("conflict", f"{req.path} changed since it was read")
            try:
                old = parse_labels(json.loads(current.decode("utf-8")), target)
            except ValueError as exc:
                raise StudioError(
                    "invalid-document", f"{req.path} exists and is not a label file"
                ) from exc
            old_labeller = old.labeller
            old_review = old.review
        elif req.expected_hash is not None:
            raise StudioError("conflict", f"{req.path} does not exist, but a hash was expected")
        with document_errors(req.path):
            lf = parse_labels(req.document.model_dump(by_alias=True), target)
        _check_label_references(ws, lf)
        labeller = lf.labeller
        # An unchanged labeller is the agent's, unless a person already reviewed the file:
        # then it is the name they set on an earlier save, which they keep.
        unchanged = labeller == old_labeller and old_review != HUMAN_REVIEWED
        if not labeller.strip() or unchanged:
            labeller = LABELLER
        lf = replace(lf, labeller=labeller, review=HUMAN_REVIEWED, date=today())
        data = lf.to_json().encode("utf-8")
        Workspace.write_atomic(target, data)
        log.info("labels saved", extra={"event": "labels_saved", "path": req.path})
        return WriteResult(path=req.path, file_hash=sha256_of(data))

    # -- evaluation ------------------------------------------------------------------------

    @router.post("/eval", response_model=EvalResult, response_model_by_alias=True)
    def evaluate_labels(req: EvalRequest) -> EvalResult:
        cfg = ws.cell_config(req.configs.cells)
        model = ws.model(req.model)
        files = [load_label_file(ws, p)[0] for p in req.label_files]
        rels = {f.path: p for f, p in zip(files, req.label_files, strict=True)}
        if req.split is not None:
            files = [f for f in files if f.split == req.split]
        if not files:
            raise StudioError("invalid-document", "no label files of the requested split")
        with document_errors("eval"):
            data = labelled_features(files, ws.root, cfg)
        rows = decide_labelled(data, model, cfg)
        overall = evaluate((r.cell.cls, r.label) for r in rows)
        per_frame = {
            d.label_file.frame_id: evaluate(
                (r.cell.cls, r.label) for r in rows if r.label_file is d.label_file
            )
            for d in data
        }
        axes = evaluate_axes((r.cell, r.label) for r in rows)
        axes_by_frame = {
            d.label_file.frame_id: evaluate_axes(
                (r.cell, r.label) for r in rows if r.label_file is d.label_file
            )
            for d in data
        }
        predicted = [*CLASSES, UNKNOWN]
        return EvalResult(
            classes=list(LABEL_CLASSES),
            predicted_labels=predicted,
            per_class=[_score(c, overall) for c in LABEL_CLASSES],
            confusion=[[overall.count(t, p) for p in predicted] for t in LABEL_CLASSES],
            unknown_rate=overall.unknown_rate() or 0.0,
            cell_count=overall.total,
            per_frame={
                fid: [_score(c, ev) for c in LABEL_CLASSES] for fid, ev in per_frame.items()
            },
            axes=_axis_scores(axes),
            per_frame_axes={fid: _axis_scores(ev) for fid, ev in axes_by_frame.items()},
            mistakes=[
                Mistake(
                    label_file=rels[r.label_file.path],
                    frame_id=r.label_file.frame_id,
                    u=r.cell.u,
                    v=r.cell.v,
                    truth=r.cell.cls,
                    predicted=r.label,
                    confidence=round(r.confidence, 4),
                )
                for r in rows
                if not _correct(r.cell.cls, r.label)
            ],
        )

    return router


def _correct(truth: str, predicted: str) -> bool:
    """A true ``other`` or ``hill`` cell is right when predicted unknown (the classifier has no
    such class)."""
    return truth == predicted or (truth in NOT_DETECTED and predicted == UNKNOWN)


def _check_label_references(ws: Workspace, lf: LabelFile) -> None:
    """The saved file must name an image and profile under the root and the profile's frame
    with the same content hash, or it could not be loaded back (``cell_labels.load_frame``)."""
    ws.resolve(lf.image)
    cal = ws.calibration(lf.profile)
    fc: FrameCalibration | None = cal.frames.get(lf.calibration_frame_id)
    if fc is None:
        raise StudioError(
            "invalid-document", f"{lf.profile} has no frame {lf.calibration_frame_id!r}"
        )
    if fc.content_hash != lf.content_hash:
        raise StudioError(
            "invalid-document",
            f"content_hash is not frame {fc.frame_id!r}'s in {lf.profile} ({fc.content_hash})",
        )


def crop_url(
    profile: str, frame_id: str, u: int, v: int, board_map: str | None = None, box: bool = False
) -> str:
    """The crop URL; with ``board_map`` or ``box`` the crop is boxed around the drawn cell."""
    params: dict[str, Any] = {"profile": profile, "frame_id": frame_id, "u": u, "v": v}
    if board_map is not None:
        params["board_map"] = board_map
    elif box:
        params["geometry_box"] = "true"
    return f"/api/frames/crop?{urlencode(params)}"
