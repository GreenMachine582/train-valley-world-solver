"""``tvw-recon``: record screenshots and environment facts for Phase 0 reconnaissance."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from tvw_solver.capture.backends import Grabber, MssGrabber, WindowSystem, default_window_system
from tvw_solver.capture.environment import environment_info
from tvw_solver.capture.errors import CaptureError, WindowNotFoundError
from tvw_solver.capture.models import CaptureRegion
from tvw_solver.capture.recon import (
    InvalidNameError,
    last_content_hash,
    save_capture,
    validate_name,
)
from tvw_solver.capture.window import CaptureSession, capture_frame, find_window

log = logging.getLogger("tvw_solver.recon")

DEFAULT_WINDOW_TITLE = "Train Valley World"
"""UNVERIFIED: assumed from the game's name, not observed. Override with --window-title."""

DEFAULT_RECON_ROOT = Path("experiments") / "recon"

EXIT_OK = 0
EXIT_CAPTURE_FAILED = 1
EXIT_USAGE = 2


@dataclass
class Deps:
    """What the CLI talks to, replaceable in tests."""

    system_factory: Callable[[], WindowSystem] = default_window_system
    grabber_factory: Callable[[], Grabber] = MssGrabber
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


def _label(value: str) -> str:
    try:
        return validate_name(value, "label")
    except InvalidNameError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _session(value: str) -> str:
    try:
        return validate_name(value, "session")
    except InvalidNameError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _delay(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid delay {value!r}") from exc
    if not 0 <= seconds <= 600:
        raise argparse.ArgumentTypeError("delay must be between 0 and 600 seconds")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tvw-recon", description="Record Train Valley World recon screenshots."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log debug detail")
    sub = parser.add_subparsers(dest="command", required=True)

    cap = sub.add_parser("capture", help="save a screenshot of the game window and a sidecar")
    cap.add_argument("--label", required=True, type=_label, help="what the frame shows")
    cap.add_argument("--delay", type=_delay, default=0.0, help="seconds to wait first")
    cap.add_argument(
        "--window-title",
        default=DEFAULT_WINDOW_TITLE,
        help=f"window title substring (default {DEFAULT_WINDOW_TITLE!r}, unverified)",
    )
    cap.add_argument("--session", type=_session, help="session name (default: UTC date)")
    cap.add_argument(
        "--out", type=Path, help="output folder (default: experiments/recon/<session>)"
    )
    cap.add_argument(
        "--region",
        choices=[r.value for r in CaptureRegion],
        default=CaptureRegion.CLIENT.value,
        help="capture the client area (default) or the whole window frame",
    )
    cap.add_argument(
        "--allow-background",
        action="store_true",
        help="capture even if the window is not in the foreground (other windows may cover it)",
    )

    env = sub.add_parser("env", help="print environment info as JSON")
    env.add_argument(
        "--window-title",
        default=DEFAULT_WINDOW_TITLE,
        help="window whose executable version to read (unverified default)",
    )
    return parser


def _run_capture(args: argparse.Namespace, deps: Deps) -> int:
    session = args.session or deps.clock().astimezone(UTC).strftime("%Y-%m-%d")
    out_dir: Path = args.out or DEFAULT_RECON_ROOT / session
    if args.delay:
        log.info("capturing in %.1f s", args.delay, extra={"event": "capture_delay"})
        deps.sleep(args.delay)
    system = deps.system_factory()
    window = find_window(args.window_title, system)
    if window is None:
        raise WindowNotFoundError(args.window_title)
    grabber = deps.grabber_factory()
    frame = capture_frame(
        window,
        grabber=grabber,
        session=CaptureSession(last_content_hash(out_dir)),
        region=CaptureRegion(args.region),
        require_foreground=not args.allow_background,
        clock=deps.clock,
    )
    saved = save_capture(
        frame,
        window,
        out_dir,
        label=args.label,
        session=session,
        backend=grabber.name,
        environment=environment_info(window, system),
    )
    print(saved.image_path)
    print(saved.sidecar_path)
    return EXIT_OK


def _run_env(args: argparse.Namespace, deps: Deps) -> int:
    system = deps.system_factory()
    try:
        window = find_window(args.window_title, system)
    except CaptureError as exc:
        log.warning("game window not identified: %s", exc, extra={"event": "env_no_window"})
        window = None
    print(json.dumps(environment_info(window, system), indent=2))
    return EXIT_OK


def main(argv: Sequence[str] | None = None, deps: Deps | None = None) -> int:
    """Run ``tvw-recon``; returns the process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits on --help and on usage errors
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    deps = deps or Deps()
    run = _run_capture if args.command == "capture" else _run_env
    try:
        return run(args, deps)
    except (CaptureError, OSError) as exc:
        print(f"tvw-recon: error: {exc}", file=sys.stderr)
        return EXIT_CAPTURE_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
