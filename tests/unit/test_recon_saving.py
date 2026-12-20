from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from capture_fakes import FakeClock, FakeGrabber, FakeWindowSystem

from tvw_solver import __version__
from tvw_solver.capture import Frame, WindowInfo, capture_frame, find_window
from tvw_solver.capture.png import PNG_SIGNATURE
from tvw_solver.capture.recon import (
    InvalidNameError,
    capture_basename,
    last_content_hash,
    save_capture,
    timestamp_slug,
    validate_name,
)

ENV: dict[str, object] = {"os": {"platform": "FakeOS-1"}, "solver_version": __version__}


def _capture() -> tuple[Frame, WindowInfo]:
    window = find_window("Game", FakeWindowSystem(), own_pid=1)
    assert window is not None
    return capture_frame(window, grabber=FakeGrabber(), clock=FakeClock()), window


def _save(out: Path, label: str = "main-menu") -> tuple[Path, Path]:
    frame, window = _capture()
    saved = save_capture(
        frame, window, out, label=label, session="s1", backend="fake 1.0", environment=ENV
    )
    return saved.image_path, saved.sidecar_path


class TestNames:
    @pytest.mark.parametrize("name", ["a", "main-menu", "level_01", "L1-results", "x" * 64])
    def test_valid(self, name: str) -> None:
        assert validate_name(name) == name

    @pytest.mark.parametrize(
        "name",
        ["", "-lead", "_lead", "has space", "dot.png", "../up", "a/b", "a\\b", "x" * 65, "é"],
    )
    def test_invalid(self, name: str) -> None:
        with pytest.raises(InvalidNameError):
            validate_name(name)

    def test_timestamp_is_utc_with_millis(self) -> None:
        moment = datetime(2026, 12, 20, 12, 0, 1, 987654, tzinfo=timezone(timedelta(hours=11)))
        assert timestamp_slug(moment) == "20261220T010001.987Z"

    def test_naive_timestamp_rejected(self) -> None:
        with pytest.raises(ValueError, match="timezone"):
            timestamp_slug(datetime(2026, 1, 1))  # noqa: DTZ001

    def test_basename(self) -> None:
        moment = datetime(2026, 12, 20, 1, 30, 45, 123456, tzinfo=UTC)
        assert capture_basename(moment, "menu") == "20261220T013045.123Z-menu"


class TestSaveCapture:
    def test_writes_png_and_sidecar(self, tmp_path: Path) -> None:
        image, sidecar = _save(tmp_path / "recon" / "s1")
        assert image.name == "20261220T013045.123Z-main-menu.png"
        assert sidecar.name == "20261220T013045.123Z-main-menu.json"
        assert image.read_bytes().startswith(PNG_SIGNATURE)

    def test_sidecar_contents(self, tmp_path: Path) -> None:
        image, sidecar = _save(tmp_path)
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        assert data["schema"] == 2
        assert data["label"] == "main-menu"
        assert data["sequence"] is None
        assert data["session"] == "s1"
        assert data["image"] == image.name
        assert data["captured_at"] == "2026-12-20T01:30:45.123456+00:00"
        assert (data["width"], data["height"]) == (784, 561)
        assert data["content_hash"].startswith("sha256:")
        assert data["region"] == "client"
        assert data["region_rect"]["width"] == 784
        assert data["window"]["title"] == "Game Window"
        assert data["window"]["geometry"]["dpi"] == 96
        assert data["capture_backend"] == "fake 1.0"
        assert data["environment"] == ENV
        assert data["solver_version"] == __version__

    def test_never_overwrites(self, tmp_path: Path) -> None:
        _save(tmp_path)
        with pytest.raises(FileExistsError):
            _save(tmp_path)

    def test_bad_label_writes_nothing(self, tmp_path: Path) -> None:
        with pytest.raises(InvalidNameError):
            _save(tmp_path, label="../escape")
        assert list(tmp_path.iterdir()) == []

    def test_last_content_hash_reads_newest_sidecar(self, tmp_path: Path) -> None:
        assert last_content_hash(tmp_path / "missing") is None
        (tmp_path / "20260101T000000.000Z-a.json").write_text('{"content_hash": "sha256:old"}')
        (tmp_path / "20260101T000001.000Z-b.json").write_text('{"content_hash": "sha256:new"}')
        (tmp_path / "20260101T000002.000Z-c.json").write_text("not json")
        assert last_content_hash(tmp_path) == "sha256:new"
