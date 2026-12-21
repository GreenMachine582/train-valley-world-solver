"""`POST /api/eval` gives the numbers of `tvw-detect cells-eval` on the EXP-007 labels."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from tvw_solver import detect_cli  # noqa: E402
from tvw_solver.studio.app import STATIC_DIR, create_app  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
EXP7 = "experiments/evidence/exp-007"
LABELS = sorted((REPO / EXP7 / "labels").glob("*.json"))

pytestmark = pytest.mark.skipif(not LABELS, reason="EXP-007 labels not present")


def _overall_rates(res: dict[str, Any]) -> tuple[float, float]:
    """Accuracy and wrong rate from the confusion matrix: the formula of js/eval/metrics.js
    ``overall`` (known detector classes only, unknown counts as a miss)."""
    known = [p for p in res["predicted_labels"] if p != "unknown"]
    n = right = wrong = 0
    for i, truth in enumerate(res["classes"]):
        if truth not in known:
            continue
        for j, p in enumerate(res["predicted_labels"]):
            c = res["confusion"][i][j]
            n += c
            right += c if p == truth else 0
            wrong += c if p not in (truth, "unknown") else 0
    return right / n, wrong / n


@pytest.mark.parametrize("split", ["test", "train", "all"])
def test_eval_matches_cells_eval(split: str, capsys: pytest.CaptureFixture[str]) -> None:
    paths = [str(p) for p in LABELS]
    code = detect_cli.main(["cells-eval", *paths, "--root", str(REPO), "--split", split])
    assert code == 0
    cli = json.loads(capsys.readouterr().out)

    rels = [p.relative_to(REPO).as_posix() for p in LABELS]
    with TestClient(create_app(REPO)) as client:
        r = client.post(
            "/api/eval", json={"label_files": rels, "split": None if split == "all" else split}
        )
    assert r.status_code == 200, r.text
    api = r.json()

    overall = cli["overall"]
    assert api["cell_count"] == overall["cells"] > 0
    assert round(api["unknown_rate"], 4) == overall["unknown_rate"]
    accuracy, wrong = _overall_rates(api)
    assert round(accuracy, 4) == overall["accuracy"]
    assert round(wrong, 4) == overall["wrong_rate"]
    assert api["per_frame"].keys() == cli["per_frame"].keys()

    scores = {s["class"]: s for s in api["per_class"]}
    for cls, expected in overall["per_class"].items():
        assert scores[cls]["support"] == expected["n"]
        for key in ("precision", "recall"):
            got = scores[cls][key]
            assert (got if got is None else round(got, 4)) == expected[key], (cls, key)
        i = api["classes"].index(cls)
        assert sum(api["confusion"][i]) == expected["n"]
        assert api["confusion"][i][-1] / expected["n"] == pytest.approx(
            expected["unknown_rate"], abs=1e-4
        )


def test_every_mistake_is_a_confusion_entry() -> None:
    rels = [p.relative_to(REPO).as_posix() for p in LABELS]
    with TestClient(create_app(REPO)) as client:
        api = client.post("/api/eval", json={"label_files": rels, "split": None}).json()
    off = 0
    for i, truth in enumerate(api["classes"]):
        for j, p in enumerate(api["predicted_labels"]):
            n = len([m for m in api["mistakes"] if m["truth"] == truth and m["predicted"] == p])
            if truth == p or (truth in ("hill", "other") and p == "unknown"):
                assert n == 0
            else:
                assert n == api["confusion"][i][j]
            off += n
    assert off == len(api["mistakes"])
    assert all((REPO / m["label_file"]).is_file() for m in api["mistakes"])


def test_eval_static_modules_are_served_and_import_each_other() -> None:
    client = TestClient(create_app(REPO))
    for name in ("eval-view", "eval-api", "metrics"):
        assert client.get(f"/js/eval/{name}.js").status_code == 200
    assert client.get("/css/eval.css").status_code == 200
    pattern = re.compile(r'from\s+"(\.{1,2}/[^"]+)"')
    for m in sorted((STATIC_DIR / "js" / "eval").glob("*.js")):
        for spec in pattern.findall(m.read_text(encoding="utf-8")):
            assert (m.parent / spec).resolve().is_file(), f"{m.name} imports missing {spec}"
