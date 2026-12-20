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

from tvw_solver.capture.backends import (
    Grabber,
    HotkeySource,
    MssGrabber,
    WindowSystem,
    default_hotkey_source,
    default_window_system,
)
from tvw_solver.capture.environment import environment_info
from tvw_solver.capture.errors import CaptureError, WindowNotFoundError
from tvw_solver.capture.hotkeys import (
    DEFAULT_CAPTURE_KEY,
    DEFAULT_QUIT_KEY,
    Hotkey,
    HotkeyParseError,
    HotkeyRecorder,
    HotkeyRegistrationError,
    LabelPlan,
    PressOutcome,
    parse_hotkey,
    parse_label_cycle,
    run_hotkey_loop,
)
from tvw_solver.capture.models import CaptureRegion
from tvw_solver.capture.recon import (
    InvalidNameError,
    SavedCapture,
    last_content_hash,
    save_capture,
    validate_name,
)
from tvw_solver.capture.window import CaptureSession, capture_frame, find_window

log = logging.getLogger("tvw_solver.recon")

DEFAULT_WINDOW_TITLE = "Train Valley World"
"""UNVERIFIED: assumed from the game's name, not observed. Override with --window-title."""

DEFAULT_PROCESS_NAME = "Train Valley World.exe"
"""UNVERIFIED as a default: the exe name of one Steam install (2026-12-20), not checked on any
other install or store. Override with --process-name."""

DEFAULT_RECON_ROOT = Path("experiments") / "recon"

MAX_GAME_VERSION_LENGTH = 100

EXIT_OK = 0
EXIT_CAPTURE_FAILED = 1
EXIT_USAGE = 2


def message_beep(ok: bool) -> None:
    """The Windows default sound for success, the error sound for a refusal."""
    if sys.platform != "win32":
        return
    import winsound

    winsound.MessageBeep(winsound.MB_OK if ok else winsound.MB_ICONHAND)


@dataclass
class Deps:
    """What the CLI talks to, replaceable in tests."""

    system_factory: Callable[[], WindowSystem] = default_window_system
    grabber_factory: Callable[[], Grabber] = MssGrabber
    hotkey_source_factory: Callable[[], HotkeySource] = default_hotkey_source
    beep: Callable[[bool], None] = message_beep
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


def _hotkey(value: str) -> Hotkey:
    try:
        return parse_hotkey(value)
    except HotkeyParseError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _label_cycle(value: str) -> tuple[str, ...]:
    try:
        return parse_label_cycle(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _game_version(value: str) -> str:
    text = value.strip()
    if not text or len(text) > MAX_GAME_VERSION_LENGTH or not text.isprintable():
        raise argparse.ArgumentTypeError(
            f"invalid game version {value!r}: use 1-{MAX_GAME_VERSION_LENGTH} printable characters"
        )
    return text


def _add_game_options(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--window-title",
        default=DEFAULT_WINDOW_TITLE,
        help=f"window title substring (default {DEFAULT_WINDOW_TITLE!r}, unverified)",
    )
    p.add_argument(
        "--game-version",
        type=_game_version,
        help="the game's version as you read it (e.g. in its menu); recorded with source 'user'. "
        "Otherwise the Steam build id is used when found, else 'unknown'",
    )


def _add_output_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--session", type=_session, help="session name (default: UTC date)")
    p.add_argument("--out", type=Path, help="output folder (default: experiments/recon/<session>)")
    p.add_argument(
        "--region",
        choices=[r.value for r in CaptureRegion],
        default=CaptureRegion.CLIENT.value,
        help="capture the client area (default) or the whole window frame",
    )


HOTKEY_EPILOG = """\
A registered hotkey is taken from every program while this runs: the game never sees it. So
the defaults use Ctrl+Alt, and a bare letter, digit or space is refused. Pick keys the game
doesn't use. Each press captures exactly like 'tvw-recon capture' (the game window must be in
the foreground; blank and unchanged frames are refused) and prints the saved path or the reason
it was refused; a refusal doesn't stop the session and doesn't advance the label.

examples:
  tvw-recon hotkey --label level-01
      saves level-01-001, level-01-002, ...
  tvw-recon hotkey --labels grid-off,grid-on
      alternates: grid-off-001, grid-on-001, grid-off-002, grid-on-002, ...
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tvw-recon", description="Record Train Valley World recon screenshots."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log debug detail")
    sub = parser.add_subparsers(dest="command", required=True)

    cap = sub.add_parser("capture", help="save a screenshot of the game window and a sidecar")
    cap.add_argument("--label", required=True, type=_label, help="what the frame shows")
    cap.add_argument("--delay", type=_delay, default=0.0, help="seconds to wait first")
    _add_game_options(cap)
    _add_output_options(cap)
    cap.add_argument(
        "--allow-background",
        action="store_true",
        help="capture even if the window is not in the foreground (other windows may cover it)",
    )

    hot = sub.add_parser(
        "hotkey",
        help="capture on a global hotkey press, until the quit hotkey",
        description="Capture the game window each time a global hotkey is pressed.",
        epilog=HOTKEY_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    hot.add_argument("--label", type=_label, help="label prefix: <prefix>-001, <prefix>-002, ...")
    hot.add_argument(
        "--labels",
        type=_label_cycle,
        help="comma-separated labels to alternate per saved capture, e.g. grid-off,grid-on; "
        "numbered by pair (with --label as a prefix, if given)",
    )
    hot.add_argument(
        "--capture-key",
        type=_hotkey,
        default=parse_hotkey(DEFAULT_CAPTURE_KEY),
        help=f"hotkey that captures (default {DEFAULT_CAPTURE_KEY})",
    )
    hot.add_argument(
        "--quit-key",
        type=_hotkey,
        default=parse_hotkey(DEFAULT_QUIT_KEY),
        help=f"hotkey that ends the session (default {DEFAULT_QUIT_KEY}); Ctrl+C also works",
    )
    hot.add_argument("--quiet", action="store_true", help="no beep after each press")
    _add_game_options(hot)
    _add_output_options(hot)

    env = sub.add_parser("env", help="print environment info as JSON")
    _add_game_options(env)
    env.add_argument(
        "--process-name",
        default=DEFAULT_PROCESS_NAME,
        help="exe file name to look for when no window matches "
        f"(default {DEFAULT_PROCESS_NAME!r}, unverified)",
    )
    return parser


def _validate(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Checks argparse can't express; ``parser.error`` exits with a usage message."""
    if args.command != "hotkey":
        return
    if args.capture_key == args.quit_key:
        parser.error(f"--capture-key and --quit-key are both {args.capture_key}")
    try:
        LabelPlan(prefix=args.label, cycle=args.labels or ())
    except ValueError as exc:
        parser.error(f"hotkey: {exc} (use --label and/or --labels)")


def _session_and_out(args: argparse.Namespace, deps: Deps) -> tuple[str, Path]:
    session: str = args.session or deps.clock().astimezone(UTC).strftime("%Y-%m-%d")
    out_dir: Path = args.out or DEFAULT_RECON_ROOT / session
    return session, out_dir


def capture_once(
    args: argparse.Namespace,
    system: WindowSystem,
    grabber: Grabber,
    deps: Deps,
    *,
    session: str,
    out_dir: Path,
    label: str,
    sequence: dict[str, object] | None = None,
    require_foreground: bool = True,
) -> SavedCapture:
    """Find the window, grab it with every check, and save the PNG and sidecar."""
    window = find_window(args.window_title, system)
    if window is None:
        raise WindowNotFoundError(args.window_title)
    frame = capture_frame(
        window,
        grabber=grabber,
        session=CaptureSession(last_content_hash(out_dir)),
        region=CaptureRegion(args.region),
        require_foreground=require_foreground,
        clock=deps.clock,
    )
    return save_capture(
        frame,
        window,
        out_dir,
        label=label,
        session=session,
        backend=grabber.name,
        environment=environment_info(window, system, user_version=args.game_version),
        sequence=sequence,
    )


def _run_capture(args: argparse.Namespace, deps: Deps) -> int:
    session, out_dir = _session_and_out(args, deps)
    if args.delay:
        log.info("capturing in %.1f s", args.delay, extra={"event": "capture_delay"})
        deps.sleep(args.delay)
    saved = capture_once(
        args,
        deps.system_factory(),
        deps.grabber_factory(),
        deps,
        session=session,
        out_dir=out_dir,
        label=args.label,
        require_foreground=not args.allow_background,
    )
    print(saved.image_path)
    print(saved.sidecar_path)
    return EXIT_OK


def _report_press(outcome: PressOutcome, beep: Callable[[bool], None]) -> None:
    if outcome.ok:
        print(f"saved {outcome.saved_path} (next: {outcome.next_label})", flush=True)
    else:
        print(f"refused {outcome.label}: {outcome.refusal} (press again to retry)", flush=True)
    beep(outcome.ok)


def _run_hotkey(args: argparse.Namespace, deps: Deps) -> int:
    session, out_dir = _session_and_out(args, deps)
    plan = LabelPlan(prefix=args.label, cycle=args.labels or ())
    system = deps.system_factory()
    grabber = deps.grabber_factory()

    def capture(label: str, sequence: dict[str, object]) -> Path:
        saved = capture_once(
            args,
            system,
            grabber,
            deps,
            session=session,
            out_dir=out_dir,
            label=label,
            sequence=sequence,
        )
        return saved.image_path

    beep: Callable[[bool], None] = (lambda _ok: None) if args.quiet else deps.beep
    recorder = HotkeyRecorder(plan, capture, lambda outcome: _report_press(outcome, beep))

    def ready() -> None:
        print(
            f"recording into {out_dir}: press {args.capture_key} to capture "
            f"{recorder.next_label}, {args.quit_key} (or Ctrl+C) to stop. "
            "Both keys are withheld from every other program until then.",
            flush=True,
        )

    try:
        reason = run_hotkey_loop(
            deps.hotkey_source_factory(), args.capture_key, args.quit_key, recorder.press, ready
        )
    except HotkeyRegistrationError as exc:
        print(f"tvw-recon: error: {exc}", file=sys.stderr)
        return EXIT_CAPTURE_FAILED
    print(f"stopped ({reason}): {recorder.saved_count} saved in {out_dir}", flush=True)
    log.info(
        "hotkey session ended: %s",
        reason,
        extra={"event": "hotkey_session_ended", "reason": reason, "saved": recorder.saved_count},
    )
    return EXIT_OK


def _run_env(args: argparse.Namespace, deps: Deps) -> int:
    system = deps.system_factory()
    try:
        window = find_window(args.window_title, system)
    except CaptureError as exc:
        log.warning("game window not identified: %s", exc, extra={"event": "env_no_window"})
        window = None
    info = environment_info(
        window, system, process_name=args.process_name, user_version=args.game_version
    )
    print(json.dumps(info, indent=2))
    return EXIT_OK


_COMMANDS: dict[str, Callable[[argparse.Namespace, Deps], int]] = {
    "capture": _run_capture,
    "hotkey": _run_hotkey,
    "env": _run_env,
}


def main(argv: Sequence[str] | None = None, deps: Deps | None = None) -> int:
    """Run ``tvw-recon``; returns the process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        _validate(args, parser)
    except SystemExit as exc:  # argparse exits on --help and on usage errors
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    deps = deps or Deps()
    try:
        return _COMMANDS[args.command](args, deps)
    except (CaptureError, OSError) as exc:
        print(f"tvw-recon: error: {exc}", file=sys.stderr)
        return EXIT_CAPTURE_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
