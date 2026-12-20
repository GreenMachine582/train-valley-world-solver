from __future__ import annotations

from pathlib import Path

import pytest
from capture_fakes import FakeHotkeySource

from tvw_solver.capture.errors import BlankFrameError
from tvw_solver.capture.hotkeys import (
    CAPTURE_ID,
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    QUIT_ID,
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

CAP = parse_hotkey("ctrl+alt+s")
QUIT = parse_hotkey("ctrl+alt+q")


class TestParseHotkey:
    def test_default_capture_key(self) -> None:
        key = parse_hotkey("Ctrl+Alt+S")
        assert key == Hotkey(("ctrl", "alt"), "s")
        assert key.modifier_flags == MOD_CONTROL | MOD_ALT
        assert key.virtual_key == ord("S")
        assert str(key) == "ctrl+alt+s"

    def test_modifiers_normalised_and_ordered(self) -> None:
        key = parse_hotkey(" shift + Control + F10 ")
        assert str(key) == "ctrl+shift+f10"
        assert key.modifier_flags == MOD_CONTROL | MOD_SHIFT

    @pytest.mark.parametrize(
        ("text", "vk"),
        [("f9", 0x78), ("F1", 0x70), ("f24", 0x87), ("pause", 0x13), ("ctrl+num0", 0x60)],
    )
    def test_keys_allowed_alone_or_with_modifiers(self, text: str, vk: int) -> None:
        assert parse_hotkey(text).virtual_key == vk

    def test_digit_with_modifier(self) -> None:
        assert parse_hotkey("alt+1").virtual_key == ord("1")

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "invalid hotkey"),
            ("ctrl++s", "invalid hotkey"),
            ("ctrl+alt", "needs a key"),
            ("hyper+s", "unknown modifier"),
            ("ctrl+enter", "unknown key"),
            ("ctrl+control+s", "repeated"),
            ("s", "bare"),
            ("5", "bare"),
            ("space", "bare"),
        ],
    )
    def test_invalid(self, text: str, message: str) -> None:
        with pytest.raises(HotkeyParseError, match=message):
            parse_hotkey(text)


class TestLabelPlan:
    def test_prefix_numbers_each_capture(self) -> None:
        plan = LabelPlan(prefix="level-01")
        assert plan.label(0) == ("level-01-001", {"index": 1})
        assert plan.label(41) == ("level-01-042", {"index": 42})

    def test_cycle_alternates_with_pair_index(self) -> None:
        plan = LabelPlan(cycle=("grid-off", "grid-on"))
        labels = [plan.label(n)[0] for n in range(5)]
        assert labels == [
            "grid-off-001",
            "grid-on-001",
            "grid-off-002",
            "grid-on-002",
            "grid-off-003",
        ]
        assert plan.label(3)[1] == {
            "index": 4,
            "cycle": ["grid-off", "grid-on"],
            "cycle_position": 1,
            "pair_index": 2,
        }

    def test_prefix_and_cycle(self) -> None:
        assert LabelPlan(prefix="l3", cycle=("a", "b")).label(1)[0] == "l3-b-001"

    @pytest.mark.parametrize(
        "kwargs",
        [
            {},
            {"cycle": ("only",)},
            {"cycle": ("a", "a")},
            {"prefix": "bad prefix"},
            {"prefix": "x" * 62},  # leaves no room for "-001"
        ],
    )
    def test_invalid(self, kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError):
            LabelPlan(**kwargs)  # type: ignore[arg-type]

    def test_parse_label_cycle(self) -> None:
        assert parse_label_cycle("grid-off, grid-on") == ("grid-off", "grid-on")
        with pytest.raises(ValueError):
            parse_label_cycle("ok,../bad")
        with pytest.raises(ValueError):
            parse_label_cycle("a,,b")


class TestHotkeyRecorder:
    def _recorder(
        self, results: list[Exception | None]
    ) -> tuple[HotkeyRecorder, list[PressOutcome], list[tuple[str, dict[str, object]]]]:
        outcomes: list[PressOutcome] = []
        calls: list[tuple[str, dict[str, object]]] = []

        def capture(label: str, sequence: dict[str, object]) -> Path:
            calls.append((label, sequence))
            result = results.pop(0)
            if result is not None:
                raise result
            return Path(f"{label}.png")

        plan = LabelPlan(cycle=("grid-off", "grid-on"))
        return HotkeyRecorder(plan, capture, outcomes.append), outcomes, calls

    def test_refusal_does_not_advance_the_label(self) -> None:
        recorder, outcomes, calls = self._recorder(
            [None, BlankFrameError("flat"), OSError("disk full"), None]
        )
        for _ in range(4):
            recorder.press()
        assert [c[0] for c in calls] == [
            "grid-off-001",
            "grid-on-001",
            "grid-on-001",
            "grid-on-001",
        ]
        assert [o.ok for o in outcomes] == [True, False, False, True]
        assert outcomes[1].refusal == "flat"
        assert outcomes[1].next_label == "grid-on-001"
        assert outcomes[3].saved_path == Path("grid-on-001.png")
        assert outcomes[3].next_label == "grid-off-002"
        assert recorder.saved_count == 2

    def test_unexpected_error_propagates(self) -> None:
        recorder, _, _ = self._recorder([RuntimeError("bug")])
        with pytest.raises(RuntimeError):
            recorder.press()


class TestRunHotkeyLoop:
    def test_dispatches_captures_until_quit_and_unregisters(self) -> None:
        source = FakeHotkeySource(presses=[CAPTURE_ID, 99, CAPTURE_ID, QUIT_ID, CAPTURE_ID])
        captures: list[int] = []
        ready: list[bool] = []
        reason = run_hotkey_loop(
            source, CAP, QUIT, lambda: captures.append(1), lambda: ready.append(True)
        )
        assert reason == "quit-key"
        assert len(captures) == 2  # the unknown id is ignored; nothing after quit runs
        assert ready == [True]
        assert source.registered == {}
        assert source.log == [
            "register 1 ctrl+alt+s",
            "register 2 ctrl+alt+q",
            "unregister 2",
            "unregister 1",
        ]
        assert source.closed

    def test_ctrl_c_exits_cleanly(self) -> None:
        source = FakeHotkeySource(presses=[CAPTURE_ID, KeyboardInterrupt()])
        assert run_hotkey_loop(source, CAP, QUIT, lambda: None) == "interrupted"
        assert source.registered == {}

    def test_ctrl_c_during_capture_exits_cleanly(self) -> None:
        def capture() -> None:
            raise KeyboardInterrupt

        source = FakeHotkeySource(presses=[CAPTURE_ID])
        assert run_hotkey_loop(source, CAP, QUIT, capture) == "interrupted"
        assert source.registered == {}

    def test_message_loop_end(self) -> None:
        source = FakeHotkeySource(presses=[None])
        assert run_hotkey_loop(source, CAP, QUIT, lambda: None) == "message-loop-ended"

    def test_registration_failure_names_key_and_releases_the_other(self) -> None:
        source = FakeHotkeySource(refuse={"ctrl+alt+q": "already registered"})
        with pytest.raises(HotkeyRegistrationError, match="ctrl\\+alt\\+q"):
            run_hotkey_loop(source, CAP, QUIT, lambda: None)
        assert source.registered == {}
        assert source.log == ["register 1 ctrl+alt+s", "unregister 1"]
        assert source.closed

    def test_same_key_twice_refused(self) -> None:
        with pytest.raises(ValueError, match="both"):
            run_hotkey_loop(FakeHotkeySource(), CAP, CAP, lambda: None)
