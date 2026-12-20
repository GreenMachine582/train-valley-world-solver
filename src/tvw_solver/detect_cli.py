"""``tvw-detect``: offline detection on saved frames (docs/architecture.md#perception).

    tvw-detect grid <image> [--reference <grid-off>] [--config file.json] [--out DIR]

Prints the grid model, or the refusal, as JSON on stdout. Writes ``<stem>.grid.json`` (the same
JSON plus the raw frame's path) and, when found, ``<stem>.grid-overlay.png`` into ``--out``
(default ``experiments/annotations/``, git-ignored). Never writes next to the input frames.
Exit codes: 0 found, 2 not found, 1 bad input, 64 usage.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from tvw_solver.perception import GridDetectionConfig, GridModel, detect_grid
from tvw_solver.perception.filters import load_rgb
from tvw_solver.perception.overlay import write_result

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
    return parser


def load_config(path: Path | None) -> GridDetectionConfig:
    if path is None:
        return GridDetectionConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return GridDetectionConfig.from_dict(data)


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
        return _run_grid(args)
    except (OSError, ValueError) as exc:
        print(f"tvw-detect: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
