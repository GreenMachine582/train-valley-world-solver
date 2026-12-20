"""``tvw-detect``: offline detection on saved frames (docs/architecture.md#perception).

    tvw-detect grid <image> [--reference <grid-off>] [--config file.json] [--out DIR]
    tvw-detect calibrate <frames...> [--reference F] [--config file.json]
                         [--calibration-config file.json] [--no-retry] [--out DIR]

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
from tvw_solver.perception.filters import load_rgb, save_rgb
from tvw_solver.perception.overlay import render_board_overlay, write_result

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
        return _run_grid(args)
    except (OSError, ValueError) as exc:
        print(f"tvw-detect: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
