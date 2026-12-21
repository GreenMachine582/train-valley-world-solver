"""A config exported from the studio's pipeline inspector loads in `tvw-detect` and gives the same
result as the studio, on an EXP-007 frame (docs/studio-api.md, "Pipeline inspector")."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from tvw_solver import detect_cli  # noqa: E402
from tvw_solver.studio.app import STATIC_DIR, create_app  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
EXP7 = "experiments/evidence/exp-007"
PROFILE = f"{EXP7}/calibration-session.json"
FRAME = "pan-mid-003"
FRAME_PNG = f"{EXP7}/{FRAME}.png"

needs_evidence = pytest.mark.skipif(
    not (REPO / PROFILE).is_file() or not (REPO / FRAME_PNG).is_file(),
    reason="EXP-007 evidence not present",
)

# Fields set away from their defaults, so a config that were silently ignored would show.
CELL_OVERRIDES: dict[str, object] = {
    "temperature": 2.0,
    "min_confidence": 0.95,
    "max_distance": 12.0,
    "inset": 0.2,
}
GRID_OVERRIDES: dict[str, object] = {"margin_top": 120, "min_line_contrast": 0.5}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app(REPO)) as c:
        yield c


def _export(
    client: TestClient, configs: dict[str, dict[str, object]]
) -> dict[str, dict[str, object]]:
    r = client.post("/api/pipeline/export-config", json={"configs": configs})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


@needs_evidence
def test_exported_cell_config_gives_the_same_classification_in_tvw_detect(
    client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exported = _export(client, {"cells": CELL_OVERRIDES})
    for k, v in CELL_OVERRIDES.items():
        assert exported["cells"][k] == v
    cfg_file = tmp_path / "cell-config.json"
    cfg_file.write_text(json.dumps(exported["cells"], indent=2) + "\n", encoding="utf-8")

    studio = client.post(
        "/api/pipeline/cells",
        json={"profile": PROFILE, "frame_id": FRAME, "configs": {"cells": CELL_OVERRIDES}},
    )
    assert studio.status_code == 200, studio.text
    default = client.post(
        "/api/pipeline/cells", json={"profile": PROFILE, "frame_id": FRAME}
    ).json()

    out = tmp_path / "out"
    code = detect_cli.main(
        [
            "cells",
            str(REPO / FRAME_PNG),
            "--calibration",
            str(REPO / PROFILE),
            "--cell-config",
            str(cfg_file),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    capsys.readouterr()
    cli = json.loads((out / f"{FRAME}.cells.json").read_text(encoding="utf-8"))

    want = {(c["u"], c["v"]): (c["label"], c["unknown_reason"]) for c in studio.json()["cells"]}
    got = {(o["u"], o["v"]): (o["label"], o["unknown_reason"]) for o in cli["observations"]}
    assert want and got == want
    # The override changed the answer, so this is not two runs of the defaults agreeing.
    base = {(c["u"], c["v"]): c["label"] for c in default["cells"]}
    assert any(base[k] != label for k, (label, _) in want.items())


@needs_evidence
def test_exported_grid_config_gives_the_same_grid_in_tvw_detect(
    client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exported = _export(client, {"grid": GRID_OVERRIDES})
    cfg_file = tmp_path / "grid-config.json"
    cfg_file.write_text(json.dumps(exported["grid"], indent=2) + "\n", encoding="utf-8")

    studio = client.post(
        "/api/pipeline/grid",
        json={"image": FRAME_PNG, "configs": {"grid": GRID_OVERRIDES}},
    ).json()
    code = detect_cli.main(
        ["grid", str(REPO / FRAME_PNG), "--config", str(cfg_file), "--out", str(tmp_path / "g")]
    )
    cli = json.loads(capsys.readouterr().out)
    assert (code == 0) == studio["found"] == cli["found"]
    shown = studio["model"] if studio["found"] else studio["refusal"]
    assert shown["provenance"]["config"] == cli["provenance"]["config"]
    if studio["found"]:
        assert shown["homography"] == cli["homography"]
        assert shown["confidence"] == cli["confidence"]
    else:
        assert shown["reason"] == cli["reason"]


def test_export_config_refuses_an_unknown_field(client: TestClient) -> None:
    r = client.post("/api/pipeline/export-config", json={"configs": {"cells": {"nope": 1}}})
    assert r.status_code == 422


def test_pipeline_view_files_are_served_and_imports_resolve() -> None:
    import re

    pattern = re.compile(r'from\s+"(\.{1,2}/[^"]+)"')
    js_dir = STATIC_DIR / "js" / "pipeline"
    modules = sorted(js_dir.glob("*.js"))
    assert modules
    for m in modules:
        for spec in pattern.findall(m.read_text(encoding="utf-8")):
            assert (js_dir / spec).resolve().is_file(), f"{m.name} imports missing {spec}"
    assert (STATIC_DIR / "css" / "pipeline.css").is_file()
    main = (STATIC_DIR / "js" / "main.js").read_text(encoding="utf-8")
    assert "./pipeline/pipeline-view.js" in main
