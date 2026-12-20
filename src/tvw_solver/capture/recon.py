"""Saving recon captures: a PNG plus a JSON sidecar per frame, in one folder per session."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import tvw_solver
from tvw_solver.capture.models import Frame, WindowInfo
from tvw_solver.capture.png import encode_png

log = logging.getLogger(__name__)

SIDECAR_SCHEMA = 2
"""2: ``environment.game`` names the exe's version fields as the exe's (``exe_file_version``,
``exe_product_version``, ...), adds ``engine``, ``steam`` and ``version`` (value and source), and
the sidecar gains ``sequence`` (hotkey numbering, ``null`` for one-shot captures).
1: the first layout, with ``environment.game.file_version``."""
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
"""Labels and session names: a letter or digit, then letters, digits, ``_`` or ``-``; 64 max."""


class InvalidNameError(ValueError):
    """A label or session name that isn't safe in a filename."""


@dataclass(frozen=True)
class SavedCapture:
    """Where a capture was written."""

    image_path: Path
    sidecar_path: Path


def validate_name(value: str, what: str = "label") -> str:
    """Return ``value`` if it is a safe filename part, else raise ``InvalidNameError``."""
    if not NAME_PATTERN.fullmatch(value):
        raise InvalidNameError(
            f"invalid {what} {value!r}: use 1-64 letters, digits, '_' or '-', "
            "starting with a letter or digit"
        )
    return value


def timestamp_slug(moment: datetime) -> str:
    """A filename-safe UTC timestamp with milliseconds, e.g. ``20261220T013045.123Z``."""
    if moment.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    utc = moment.astimezone(UTC)
    return utc.strftime("%Y%m%dT%H%M%S.") + f"{utc.microsecond // 1000:03d}Z"


def capture_basename(captured_at: datetime, label: str) -> str:
    """``<UTC timestamp>-<label>``, the shared stem of a capture's PNG and sidecar."""
    return f"{timestamp_slug(captured_at)}-{validate_name(label)}"


def build_sidecar(
    frame: Frame,
    window: WindowInfo,
    *,
    label: str,
    session: str,
    image_name: str,
    backend: str,
    environment: dict[str, object],
    sequence: dict[str, object] | None = None,
) -> dict[str, object]:
    """The JSON metadata saved next to a frame."""
    image = frame.image
    return {
        "schema": SIDECAR_SCHEMA,
        "label": label,
        "sequence": sequence,
        "session": session,
        "image": image_name,
        "captured_at": frame.captured_at.astimezone(UTC).isoformat(),
        "width": None if image is None else image.width,
        "height": None if image is None else image.height,
        "content_hash": frame.content_hash,
        "region": frame.region.value,
        "region_rect": frame.region_rect.to_dict(),
        "window": window.to_dict(),
        "capture_backend": backend,
        "environment": environment,
        "solver_version": tvw_solver.__version__,
    }


def save_capture(
    frame: Frame,
    window: WindowInfo,
    out_dir: Path,
    *,
    label: str,
    session: str,
    backend: str,
    environment: dict[str, object],
    sequence: dict[str, object] | None = None,
) -> SavedCapture:
    """Write ``<stem>.png`` and ``<stem>.json`` into ``out_dir``; never overwrite either."""
    if frame.image is None:
        raise ValueError("frame has no image to save")
    validate_name(session, "session")
    stem = capture_basename(frame.captured_at, label)
    out_dir.mkdir(parents=True, exist_ok=True)
    image_path = out_dir / f"{stem}.png"
    sidecar_path = out_dir / f"{stem}.json"
    saved = replace(frame, path=image_path)
    sidecar = build_sidecar(
        saved,
        window,
        label=label,
        session=session,
        image_name=image_path.name,
        backend=backend,
        environment=environment,
        sequence=sequence,
    )
    with image_path.open("xb") as f:
        f.write(encode_png(frame.image))
    try:
        with sidecar_path.open("x", encoding="utf-8") as f:
            json.dump(sidecar, f, indent=2)
            f.write("\n")
    except BaseException:
        image_path.unlink(missing_ok=True)  # never leave a frame without its metadata
        raise
    log.info(
        "capture saved: %s",
        image_path,
        extra={"event": "capture_saved", "path": str(image_path), "hash": frame.content_hash},
    )
    return SavedCapture(image_path=image_path, sidecar_path=sidecar_path)


def last_content_hash(out_dir: Path) -> str | None:
    """The content hash of the newest sidecar in ``out_dir``, for stale-frame checks."""
    sidecars = sorted(out_dir.glob("*.json")) if out_dir.is_dir() else []
    for path in reversed(sidecars):
        try:
            value = json.loads(path.read_text(encoding="utf-8")).get("content_hash")
        except (OSError, ValueError, AttributeError):
            log.warning("unreadable sidecar skipped: %s", path, extra={"event": "bad_sidecar"})
            continue
        if isinstance(value, str):
            return value
    return None
