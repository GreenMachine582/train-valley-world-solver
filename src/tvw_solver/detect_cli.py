"""``tvw-detect``: offline detection on saved frames (docs/architecture.md#perception).

    tvw-detect grid <image> [--reference <grid-off>] [--config file.json] [--out DIR]
    tvw-detect calibrate <frames...> [--reference F] [--config file.json]
                         [--calibration-config file.json] [--no-retry] [--out DIR]
    tvw-detect cells <image> [--calibration profile.json] [--model M] [--cell-config C] [--out DIR]
    tvw-detect cells-fit <labels...> [--split train] [--root DIR] [--out model.json]
    tvw-detect cells-eval <labels...> [--split test] [--root DIR] [--model M]
    tvw-detect board-map <profile> [labels...] [--root DIR] [--no-detect] [--frame ID ...]
                         [--existing map.json] [--model M] [--cell-config C] --out map.json

``grid`` prints the grid model, or the refusal, as JSON on stdout. Writes ``<stem>.grid.json``
(the same JSON plus the raw frame's path) and, when found, ``<stem>.grid-overlay.png`` into
``--out`` (default ``experiments/annotations/``, git-ignored). Exit codes: 0 found, 2 not found,
1 bad input, 64 usage.

``calibrate`` places the frames in one board frame anchored to the reference (default: the first
frame listed), then retries the frames whose registration failed until a pass places none
(``--no-retry`` skips that), writes the calibration profile ``calibration.json`` and a
``<stem>.board-overlay.png`` with board (u, v) labels per calibrated frame into ``--out``, and
prints a summary as JSON. Exit codes: 0 all frames calibrated, 2 some failed (listed on stderr),
1 bad input, 64 usage.

``cells`` classifies every board cell of a frame by appearance (EXP-007): the frame is placed
in a calibration profile's board frame (``--calibration``; the frame is looked up by content hash,
else registered against the profile's anchors) or, without one, calibrated on its own. Writes
``<stem>.cells.json`` (every observation with its confidence and provenance) and
``<stem>.cells-overlay.png`` into ``--out`` and prints a summary as JSON. Exit codes: 0
classified, 2 the frame did not calibrate (grid not found or registration refused), 1 bad input,
64 usage.

``cells-fit`` fits a cell model on label files (``--split``, default train) and writes it
(``--out``, default ``cell_model.json`` in the current folder). ``cells-eval`` measures a model
on label files (``--split``, default test) and prints per-class precision, recall, the unknown
rate and the confusion matrix, overall and per frame (``overall``, ``per_frame``: the cells-1
class view, as before), then the same cells on the tile axes under ``tiles`` (terrain, flags and
ignore, one against the rest; see ``cell_labels.AxisEvaluation``). Paths inside label files are
relative to ``--root`` (default: the current folder). Exit codes: 0 done, 1 bad input, 64 usage.

``board-map`` builds a board map (perception/board_map.py) of one calibration profile from label
files of that profile and, unless ``--no-detect``, the cell classifier run on every source frame
(``--frame``, repeatable; default every profile frame). ``--existing`` keeps the validated cells
and human edits of an earlier map of the profile. The profile path is relative to ``--root``,
like the paths in label files. Writes the map to ``--out`` and prints its summary (cells,
agreements, conflicts by kind) as JSON. Exit codes: 0 written, 1 bad input, 64 usage.

Never writes next to the input frames.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tvw_solver.perception import (
    BoardCalibration,
    CalibrationConfig,
    FrameCalibration,
    GridDetectionConfig,
    GridModel,
    detect_grid,
)
from tvw_solver.perception.board_map import BoardMap, build_board_map, merge_summary
from tvw_solver.perception.cell_labels import (
    evaluate,
    evaluate_axes,
    fit_from_labels,
    labelled_features,
    load_labels,
    predict_labelled,
)
from tvw_solver.perception.cells import (
    CellClassifierConfig,
    CellModel,
    classify_cells,
    default_model,
)
from tvw_solver.perception.filters import content_hash, load_rgb, save_rgb
from tvw_solver.perception.overlay import render_board_overlay, render_cell_overlay, write_result

EXIT_FOUND = 0
EXIT_ERROR = 1
EXIT_NOT_FOUND = 2
EXIT_USAGE = 64
DEFAULT_OUT = Path("experiments/annotations")

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tvw-detect", description=__doc__.split("\n\n")[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging on stderr")
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("grid", help="fit the build-mode grid lattice in a saved frame")
    g.add_argument("image", type=Path, help="frame to detect the grid in (PNG)")
    g.add_argument(
        "--reference",
        type=Path,
        help="a frame from the same camera position without the grid lines (pair difference)",
    )
    g.add_argument("--config", type=Path, help="JSON object of GridDetectionConfig overrides")
    g.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help=f"output folder (default {DEFAULT_OUT})"
    )
    c = sub.add_parser(
        "calibrate", help="place saved frames in one board coordinate frame (calibration profile)"
    )
    c.add_argument("frames", type=Path, nargs="+", help="frames showing the grid lines (PNG)")
    c.add_argument(
        "--reference",
        type=Path,
        help="frame that anchors the board coordinates (default: the first frame listed)",
    )
    c.add_argument("--config", type=Path, help="JSON object of GridDetectionConfig overrides")
    c.add_argument(
        "--calibration-config", type=Path, help="JSON object of CalibrationConfig overrides"
    )
    c.add_argument(
        "--no-retry",
        action="store_true",
        help="do not retry frames whose registration failed once later frames are placed",
    )
    c.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help=f"output folder (default {DEFAULT_OUT})"
    )
    k = sub.add_parser("cells", help="classify the board cells of a frame by appearance")
    k.add_argument("image", type=Path, help="frame showing the grid lines (PNG)")
    k.add_argument(
        "--calibration",
        type=Path,
        help="calibration profile to place the frame in (default: calibrate the frame alone)",
    )
    k.add_argument("--config", type=Path, help="JSON object of GridDetectionConfig overrides")
    k.add_argument(
        "--calibration-config", type=Path, help="JSON object of CalibrationConfig overrides"
    )
    k.add_argument("--cell-config", type=Path, help="JSON object of CellClassifierConfig overrides")
    k.add_argument("--model", type=Path, help="cell model JSON (default: the packaged model)")
    k.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help=f"output folder (default {DEFAULT_OUT})"
    )
    for name, split, what in (
        ("cells-fit", "train", "fit a cell model on label files"),
        ("cells-eval", "test", "measure a cell model on label files"),
    ):
        e = sub.add_parser(name, help=what)
        e.add_argument("labels", type=Path, nargs="+", help="label files (tvw-cell-labels JSON)")
        e.add_argument(
            "--split",
            default=split,
            help=f"use only files of this split (default {split}; 'all' for every file)",
        )
        e.add_argument(
            "--root", type=Path, default=Path(), help="folder the label paths are relative to"
        )
        e.add_argument(
            "--cell-config", type=Path, help="JSON object of CellClassifierConfig overrides"
        )
        if name == "cells-fit":
            e.add_argument(
                "--out", type=Path, default=Path("cell_model.json"), help="model file to write"
            )
        else:
            e.add_argument(
                "--model", type=Path, help="cell model JSON (default: the packaged model)"
            )
    b = sub.add_parser("board-map", help="merge labels and detections into a board map")
    b.add_argument("profile", help="calibration profile, relative to --root")
    b.add_argument("labels", type=Path, nargs="*", help="label files of that profile")
    b.add_argument(
        "--root",
        type=Path,
        default=Path(),
        help="folder the profile and label paths are relative to",
    )
    b.add_argument("--no-detect", action="store_true", help="labels only: do not run the detector")
    b.add_argument(
        "--frame", action="append", dest="frames", help="source frame id (repeatable; default all)"
    )
    b.add_argument("--existing", type=Path, help="earlier map whose human work is kept")
    b.add_argument("--model", type=Path, help="cell model JSON (default: the packaged model)")
    b.add_argument("--cell-config", type=Path, help="JSON object of CellClassifierConfig overrides")
    b.add_argument("--out", type=Path, required=True, help="board map file to write")
    return parser


def _read_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def load_config(path: Path | None) -> GridDetectionConfig:
    if path is None:
        return GridDetectionConfig()
    return GridDetectionConfig.from_dict(_read_object(path))


def load_calibration_config(path: Path | None) -> CalibrationConfig:
    if path is None:
        return CalibrationConfig()
    return CalibrationConfig.from_dict(_read_object(path))


def load_cell_config(path: Path | None) -> CellClassifierConfig:
    if path is None:
        return CellClassifierConfig()
    return CellClassifierConfig.from_dict(_read_object(path))


def _run_cells(args: argparse.Namespace) -> int:
    cell_cfg = load_cell_config(args.cell_config)
    model = default_model() if args.model is None else CellModel.load(args.model)
    image = load_rgb(args.image)
    if args.calibration is None:
        cal = BoardCalibration(
            load_calibration_config(args.calibration_config), load_config(args.config)
        )
        calibration_ref: dict[str, Any] = {"profile": None, "method": "frame-alone"}
    else:
        cal = BoardCalibration.load(args.calibration)
        calibration_ref = {"profile": str(args.calibration), "method": "profile"}
    digest = content_hash(image)
    frame = next((f for f in cal.frames.values() if f.content_hash == digest), None)
    if frame is None:
        result = cal.add_frame(image, frame_id=args.image.stem, path=args.image)
        if not isinstance(result, FrameCalibration):
            print(json.dumps({"calibrated": False, **result.to_dict()}, indent=2))
            print(f"tvw-detect: {args.image}: {result.reason}: {result.detail}", file=sys.stderr)
            return EXIT_NOT_FOUND
        frame = result
    else:
        calibration_ref["matched_by"] = "content-hash"
    out = classify_cells(
        image, frame, model, cell_cfg, calibration_ref=calibration_ref, image_path=args.image
    )
    args.out.mkdir(parents=True, exist_ok=True)
    json_path = args.out / f"{args.image.stem}.cells.json"
    overlay_path = args.out / f"{args.image.stem}.cells-overlay.png"
    payload = out.to_dict()
    payload["raw_frame"] = str(args.image)
    payload["overlay"] = overlay_path.name
    json_path.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    save_rgb(overlay_path, render_cell_overlay(image, out))
    summary = {
        "calibrated": True,
        "frame_id": frame.frame_id,
        "cells": len(out.observations),
        "counts": out.counts,
        "provenance": out.provenance.to_dict(),
        "artefacts": {"json": str(json_path), "overlay": str(overlay_path)},
    }
    print(json.dumps(summary, indent=2))
    return EXIT_FOUND


def _label_files(args: argparse.Namespace) -> list[Any]:
    files = [load_labels(p) for p in args.labels]
    chosen = [f for f in files if args.split == "all" or f.split == args.split]
    if not chosen:
        raise ValueError(f"no label files of split {args.split!r}")
    return chosen


def _run_cells_fit(args: argparse.Namespace) -> int:
    cfg = load_cell_config(args.cell_config)
    model = fit_from_labels(_label_files(args), args.root, cfg)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    model.save(args.out)
    print(
        json.dumps(
            {
                "model": str(args.out),
                "model_id": model.model_id,
                "classes": {c.name: c.count for c in model.classes},
                "trained_on": list(model.trained_on),
            },
            indent=2,
        )
    )
    return EXIT_FOUND


def _run_cells_eval(args: argparse.Namespace) -> int:
    cfg = load_cell_config(args.cell_config)
    model = default_model() if args.model is None else CellModel.load(args.model)
    data = labelled_features(_label_files(args), args.root, cfg)
    rows = predict_labelled(data, model, cfg)
    per_frame = {
        d.label_file.frame_id: evaluate(
            (c.cls, p) for lf, c, p in rows if lf.frame_id == d.label_file.frame_id
        ).to_dict()
        for d in data
    }
    report = {
        "model_id": model.model_id,
        "config": cfg.to_dict(),
        "overall": evaluate((c.cls, p) for _, c, p in rows).to_dict(),
        "per_frame": per_frame,
        "tiles": {
            "overall": evaluate_axes((c, p) for _, c, p in rows).to_dict(),
            "per_frame": {
                d.label_file.frame_id: evaluate_axes(
                    (c, p) for lf, c, p in rows if lf.frame_id == d.label_file.frame_id
                ).to_dict()
                for d in data
            },
        },
    }
    print(json.dumps(report, indent=2))
    return EXIT_FOUND


def _run_board_map(args: argparse.Namespace) -> int:
    board = build_board_map(
        args.root,
        args.profile,
        [load_labels(p) for p in args.labels],
        detect=not args.no_detect,
        frame_ids=args.frames,
        model=None if args.model is None else CellModel.load(args.model),
        config=load_cell_config(args.cell_config),
        existing=None if args.existing is None else BoardMap.load(args.existing),
    )
    board.save(args.out)
    print(json.dumps({"map": str(args.out), **merge_summary(board)}, indent=2))
    return EXIT_FOUND


def _run_grid(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    image = load_rgb(args.image)
    reference = None if args.reference is None else load_rgb(args.reference)
    result = detect_grid(
        image, reference, cfg, image_path=args.image, reference_path=args.reference
    )
    base = image
    if isinstance(result, GridModel) and result.grid_frame == "reference" and reference is not None:
        base = reference  # draw on the frame that shows the lines
    raw = args.reference if base is reference else args.image
    out = write_result(result, args.out, args.image.stem, base, raw)
    payload = result.to_dict()
    payload["artefacts"] = {
        "json": str(out.json_path),
        "overlay": None if out.overlay_path is None else str(out.overlay_path),
    }
    print(json.dumps(payload, indent=2))
    return EXIT_FOUND if result.found else EXIT_NOT_FOUND


def _run_calibrate(args: argparse.Namespace) -> int:
    grid_cfg = load_config(args.config)
    cal_cfg = load_calibration_config(args.calibration_config)
    frames: list[Path] = list(args.frames)
    if args.reference is not None:
        frames = [args.reference] + [f for f in frames if f.resolve() != args.reference.resolve()]
    stems = [f.stem for f in frames]
    duplicates = sorted({s for s in stems if stems.count(s) > 1})
    if duplicates:
        raise ValueError(f"frame names must be unique: {', '.join(duplicates)}")
    images = {f: load_rgb(f) for f in frames}  # every input must load before any work starts

    cal = BoardCalibration(cal_cfg, grid_cfg)
    args.out.mkdir(parents=True, exist_ok=True)
    overlays: dict[str, str] = {}
    by_stem = {f.stem: images[f] for f in frames}

    def write_overlay(fc: FrameCalibration) -> None:
        path = args.out / f"{fc.frame_id}.board-overlay.png"
        save_rgb(path, render_board_overlay(by_stem[fc.frame_id], fc))
        overlays[fc.frame_id] = str(path)

    stopped = False
    for i, f in enumerate(frames):
        result = cal.add_frame(images[f], frame_id=f.stem, path=f)
        if isinstance(result, FrameCalibration):
            write_overlay(result)
        elif i == 0 and args.reference is not None:
            # An explicit reference that cannot calibrate anchors nothing: stop here.
            print(
                f"tvw-detect: reference {f} did not calibrate: {result.reason}: {result.detail}",
                file=sys.stderr,
            )
            stopped = True
            break
    if not stopped and not args.no_retry:
        for fc in cal.retry_failed(by_stem):
            write_overlay(fc)
    profile = args.out / "calibration.json"
    cal.save(profile)
    attempted = {fr.frame_id for fr in cal.frames.values()} | {x.frame_id for x in cal.failures}
    not_attempted = [f.stem for f in frames if f.stem not in attempted]
    summary: dict[str, Any] = {
        "reference": cal.reference_id,
        "profile": str(profile),
        "calibrated": [
            {
                "frame_id": fr.frame_id,
                "offset": list(fr.offset),
                "registered_against": fr.registered_against,
                "region_board": list(fr.region_board),
                "overlay": overlays.get(fr.frame_id),
            }
            for fr in cal.frames.values()
        ],
        "failed": [
            {"frame_id": x.frame_id, "reason": x.reason, "detail": x.detail} for x in cal.failures
        ],
        "not_attempted": not_attempted,
    }
    print(json.dumps(summary, indent=2))
    if cal.failures or not_attempted:
        for x in cal.failures:
            print(f"tvw-detect: {x.frame_id}: {x.reason}: {x.detail}", file=sys.stderr)
        for stem in not_attempted:
            print(f"tvw-detect: {stem}: not attempted", file=sys.stderr)
        return EXIT_NOT_FOUND
    return EXIT_FOUND


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``tvw-detect``; returns the process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits on --help and on usage errors
        return EXIT_USAGE if exc.code not in (0, None) else 0
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    try:
        if args.command == "calibrate":
            return _run_calibrate(args)
        if args.command == "cells":
            return _run_cells(args)
        if args.command == "cells-fit":
            return _run_cells_fit(args)
        if args.command == "cells-eval":
            return _run_cells_eval(args)
        if args.command == "board-map":
            return _run_board_map(args)
        return _run_grid(args)
    except (OSError, ValueError) as exc:
        print(f"tvw-detect: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
