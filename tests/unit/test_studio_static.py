"""The studio's static UI: the files are served and the mock fixtures match the API models."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import TypeAdapter  # noqa: E402

from tvw_solver.studio import models  # noqa: E402
from tvw_solver.studio.app import STATIC_DIR, create_app  # noqa: E402

MOCK_DIR = STATIC_DIR / "mock"
JS_DIR = STATIC_DIR / "js"

# fixture file -> the model of the endpoint response it stands in for
FIXTURES: dict[str, Any] = {
    "defaults.json": models.Defaults,
    "sessions.json": list[models.SessionSummary],
    "session.json": models.Session,
    "cells.json": models.FrameCells,
    "detect.json": models.DetectResponse,
    "labels.json": models.LabelFileList,
    "label.json": models.LabelRead,
}


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    return TestClient(create_app(tmp_path_factory.mktemp("root")))


def test_every_static_file_is_served(client: TestClient) -> None:
    files = [p for p in STATIC_DIR.rglob("*") if p.is_file()]
    assert files
    for p in files:
        rel = p.relative_to(STATIC_DIR).as_posix()
        r = client.get("/" + rel)
        assert r.status_code == 200, rel
        assert len(r.content) == p.stat().st_size


def test_index_loads_the_module_entry_point(client: TestClient) -> None:
    html = client.get("/").text
    assert 'src="js/main.js"' in html
    assert 'href="style.css"' in html


def test_js_relative_imports_resolve() -> None:
    pattern = re.compile(r'from\s+"(\.{1,2}/[^"]+)"')
    modules = sorted(JS_DIR.rglob("*.js"))  # includes the view folders such as js/board/
    assert modules
    for m in modules:
        for spec in pattern.findall(m.read_text(encoding="utf-8")):
            assert (m.parent / spec).resolve().is_file(), f"{m.name} imports missing {spec}"


def test_board_view_is_wired_in() -> None:
    main = (JS_DIR / "main.js").read_text(encoding="utf-8")
    assert 'from "./board/board-view.js"' in main
    assert "mount: mountBoardView" in main
    assert (STATIC_DIR / "css" / "board.css").is_file()
    view = (JS_DIR / "board" / "board-view.js").read_text(encoding="utf-8")
    assert "../../css/board.css" in view


@pytest.mark.parametrize("name", sorted(FIXTURES))
def test_mock_fixture_validates(name: str) -> None:
    data = json.loads((MOCK_DIR / name).read_text(encoding="utf-8"))
    TypeAdapter(FIXTURES[name]).validate_python(data)


def test_mock_fixtures_agree_with_each_other() -> None:
    def load(name: str) -> dict[str, object]:
        return json.loads((MOCK_DIR / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    cells = models.FrameCells.model_validate(load("cells.json"))
    detect = models.DetectResponse.model_validate(load("detect.json"))
    label = models.LabelRead.model_validate(load("label.json"))
    session = models.Session.model_validate(load("session.json"))
    shown = {(c.u, c.v) for c in cells.cells}
    assert {(o.u, o.v) for o in detect.observations} == shown
    assert {(c.u, c.v) for c in label.document.cells} <= shown
    assert (
        cells.frame_id == detect.frame_id == label.document.frame_id == session.frames[0].frame_id
    )
    assert session.frames[0].label_files == [label.path]
    assert (MOCK_DIR / "frame.jpg").is_file()
