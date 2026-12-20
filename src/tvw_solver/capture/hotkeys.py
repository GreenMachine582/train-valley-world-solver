"""Global-hotkey recon captures: key parsing, label sequences and the press loop.

The loop talks only to the ``HotkeySource`` protocol (``backends.py``); the Win32 implementation
is ``win32_hotkeys.py``. A registered hotkey is consumed system-wide: while ``tvw-recon hotkey``
runs, the game (and every other program) never sees that key combination. That is why the
defaults carry modifiers, and why a bare letter, digit or space is refused.

The key names and virtual-key codes here are Windows' own (``WinUser.h``), not game facts.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tvw_solver.capture.backends import HotkeySource
from tvw_solver.capture.errors import CaptureError
from tvw_solver.capture.recon import InvalidNameError, validate_name

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}
_MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")
_CANONICAL_MODIFIER = {"control": "ctrl"}

_NAMED_KEYS = {
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "insert": 0x2D,
    "delete": 0x2E,
    "pause": 0x13,
    "scrolllock": 0x91,
}
_NEEDS_MODIFIER = {"space"}
"""Keys that are too common in typing to register globally on their own."""


def _key_codes() -> dict[str, int]:
    codes = dict(_NAMED_KEYS)
    codes.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
    codes.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
    codes.update({f"f{n}": 0x6F + n for n in range(1, 25)})  # VK_F1 = 0x70 ... VK_F24 = 0x87
    codes.update({f"num{n}": 0x60 + n for n in range(10)})  # VK_NUMPAD0 = 0x60
    return codes


KEY_CODES = _key_codes()

DEFAULT_CAPTURE_KEY = "ctrl+alt+s"
DEFAULT_QUIT_KEY = "ctrl+alt+q"


class HotkeyParseError(ValueError):
    """A hotkey string that can't be registered."""


class HotkeyRegistrationError(RuntimeError):
    """Windows refused to register a hotkey, usually because another program holds it."""

    def __init__(self, hotkey: Hotkey, detail: str) -> None:
        super().__init__(f"could not register hotkey {hotkey}: {detail}")
        self.hotkey = hotkey


@dataclass(frozen=True)
class Hotkey:
    """A key plus modifiers, e.g. ``ctrl+alt+s``."""

    modifiers: tuple[str, ...]
    key: str

    @property
    def modifier_flags(self) -> int:
        flags = 0
        for name in self.modifiers:
            flags |= _MODIFIERS[name]
        return flags

    @property
    def virtual_key(self) -> int:
        return KEY_CODES[self.key]

    def __str__(self) -> str:
        return "+".join((*self.modifiers, self.key))


def parse_hotkey(text: str) -> Hotkey:
    """Parse ``"ctrl+alt+s"``, ``"F9"``, ``"shift+f10"``: modifiers, then exactly one key.

    Letters, digits and space need at least one modifier; F-keys and the named keys don't.
    """
    parts = [p.strip().casefold() for p in text.split("+")]
    if not text.strip() or any(not p for p in parts):
        raise HotkeyParseError(f"invalid hotkey {text!r}: use e.g. 'ctrl+alt+s' or 'f9'")
    *mods, key = parts
    unknown = [m for m in mods if m not in _MODIFIERS]
    if unknown:
        raise HotkeyParseError(
            f"invalid hotkey {text!r}: unknown modifier {unknown[0]!r} "
            f"(use {', '.join(_MODIFIER_ORDER)})"
        )
    if key in _MODIFIERS:
        raise HotkeyParseError(f"invalid hotkey {text!r}: it needs a key after the modifiers")
    if key not in KEY_CODES:
        raise HotkeyParseError(
            f"invalid hotkey {text!r}: unknown key {key!r} "
            "(use a letter, digit, f1-f24, num0-num9 or one of "
            f"{', '.join(sorted(_NAMED_KEYS))})"
        )
    canonical = {_CANONICAL_MODIFIER.get(m, m) for m in mods}
    if len(canonical) != len(mods):
        raise HotkeyParseError(f"invalid hotkey {text!r}: a modifier is repeated")
    if not canonical and (len(key) == 1 or key in _NEEDS_MODIFIER):
        raise HotkeyParseError(
            f"invalid hotkey {text!r}: a bare {key!r} would be taken from every program "
            "while recording; add a modifier such as ctrl+alt"
        )
    return Hotkey(modifiers=tuple(m for m in _MODIFIER_ORDER if m in canonical), key=key)


@dataclass(frozen=True)
class LabelPlan:
    """How each saved capture of a hotkey session is labelled.

    With only ``prefix``: ``<prefix>-001``, ``<prefix>-002``, ... With a ``cycle`` such as
    ``("grid-off", "grid-on")`` the labels alternate, numbered by round (the pair index):
    ``grid-off-001``, ``grid-on-001``, ``grid-off-002``, ... and ``prefix``, if given, goes in
    front. Only saved captures advance the sequence, so a refused press is simply retried.
    """

    prefix: str | None = None
    cycle: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.prefix is None and not self.cycle:
            raise ValueError("a label prefix or a label cycle is required")
        if self.cycle and len(self.cycle) < 2:
            raise ValueError("a label cycle needs at least two labels")
        if len(set(self.cycle)) != len(self.cycle):
            raise ValueError("labels in a cycle must differ")
        if self.prefix is not None:
            validate_name(self.prefix, "label prefix")
        for name in self.cycle:
            validate_name(name, "label")
        validate_name(self.label(999)[0], "label")  # the longest label of the first 999

    def label(self, saved_count: int) -> tuple[str, dict[str, object]]:
        """The label for the capture after ``saved_count`` saved ones, and its sequence info."""
        number = saved_count + 1
        if not self.cycle:
            assert self.prefix is not None
            return f"{self.prefix}-{number:03d}", {"index": number}
        position = saved_count % len(self.cycle)
        pair = saved_count // len(self.cycle) + 1
        parts = [p for p in (self.prefix, self.cycle[position]) if p]
        label = "-".join([*parts, f"{pair:03d}"])
        return label, {
            "index": number,
            "cycle": list(self.cycle),
            "cycle_position": position,
            "pair_index": pair,
        }


def parse_label_cycle(text: str) -> tuple[str, ...]:
    """``"grid-off,grid-on"`` -> ``("grid-off", "grid-on")``; raises ``ValueError``."""
    names = tuple(p.strip() for p in text.split(","))
    try:
        for name in names:
            validate_name(name, "label")
    except InvalidNameError as exc:
        raise ValueError(str(exc)) from exc
    return names


@dataclass(frozen=True)
class PressOutcome:
    """What one capture press did."""

    label: str
    saved_path: Path | None
    refusal: str | None
    next_label: str

    @property
    def ok(self) -> bool:
        return self.saved_path is not None


CaptureFn = Callable[[str, dict[str, object]], Path]
"""Capture and save one frame with this label and sequence info; returns the PNG path.

Raises an exception (a ``CaptureError``, ``OSError`` or ``ValueError``) to refuse."""


REFUSALS: tuple[type[Exception], ...] = (CaptureError, OSError, ValueError)
"""Failures of one press that are reported and then the session goes on."""


class HotkeyRecorder:
    """Turns capture presses into labelled captures; a refusal never stops the session."""

    def __init__(
        self,
        plan: LabelPlan,
        capture: CaptureFn,
        report: Callable[[PressOutcome], None],
    ) -> None:
        self.plan = plan
        self.saved_count = 0
        self._capture = capture
        self._report = report

    @property
    def next_label(self) -> str:
        return self.plan.label(self.saved_count)[0]

    def press(self) -> PressOutcome:
        label, sequence = self.plan.label(self.saved_count)
        try:
            path = self._capture(label, sequence)
        except REFUSALS as exc:
            outcome = PressOutcome(label, None, str(exc), next_label=label)
            log.warning(
                "capture %s refused: %s",
                label,
                exc,
                extra={"event": "hotkey_capture_refused", "label": label},
            )
        else:
            self.saved_count += 1
            outcome = PressOutcome(label, path, None, next_label=self.next_label)
        self._report(outcome)
        return outcome


CAPTURE_ID = 1
QUIT_ID = 2


def run_hotkey_loop(
    source: HotkeySource,
    capture_key: Hotkey,
    quit_key: Hotkey,
    on_capture: Callable[[], object],
    on_ready: Callable[[], None] = lambda: None,
) -> str:
    """Register both hotkeys, call ``on_capture`` per capture press, and return why it stopped.

    Returns ``"quit-key"``, ``"interrupted"`` (Ctrl+C) or ``"message-loop-ended"``. Hotkeys
    that were registered are always unregistered. ``HotkeyRegistrationError`` propagates.
    """
    if capture_key == quit_key:
        raise ValueError(f"the capture and quit hotkeys are both {capture_key}")
    registered: list[int] = []
    try:
        source.register(CAPTURE_ID, capture_key)
        registered.append(CAPTURE_ID)
        source.register(QUIT_ID, quit_key)
        registered.append(QUIT_ID)
        log.info(
            "hotkeys registered: capture=%s quit=%s",
            capture_key,
            quit_key,
            extra={"event": "hotkeys_registered"},
        )
        on_ready()
        while True:
            pressed = source.wait()
            if pressed is None:
                return "message-loop-ended"
            if pressed == QUIT_ID:
                return "quit-key"
            if pressed == CAPTURE_ID:
                on_capture()
            else:
                log.debug("ignored hotkey id %s", pressed, extra={"event": "hotkey_ignored"})
    except KeyboardInterrupt:
        return "interrupted"
    finally:
        for hotkey_id in reversed(registered):
            try:
                source.unregister(hotkey_id)
            except OSError as exc:
                log.warning(
                    "could not unregister hotkey %s: %s",
                    hotkey_id,
                    exc,
                    extra={"event": "hotkey_unregister_failed"},
                )
        source.close()
