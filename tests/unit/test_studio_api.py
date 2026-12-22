"""The studio API (docs/studio-api.md) on the EXP-007 evidence, through TestClient.

Every test works on a copy of the evidence under ``tmp_path`` (the writes) or reads the committed
files in place (the reads); the committed evidence is never modified.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from tvw_solver import detect_cli  # noqa: E402
from tvw_solver.perception.board_map import (  # noqa: E402
    BoardMap,
    conflicting_cells,
    label_agrees,
)
from tvw_solver.perception.cell_labels import Tile, load_labels  # noqa: E402
from tvw_solver.studio import routes_data  # noqa: E402
from tvw_solver.studio.app import create_app  # noqa: E402
from tvw_solver.studio.workspace import sha256_of  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
EXP7 = "experiments/evidence/exp-007"
PROFILE = f"{EXP7}/calibration-session.json"
LABELS = f"{EXP7}/labels"
FRAME = "pan-mid-003"
FRAME_PNG = f"{EXP7}/{FRAME}.png"
SESSION_LABELS = [f"{LABELS}/{n}.json" for n in ("pan-mid-003", "pan-mid-004", "zoom-ladder-009")]

pytestmark = pytest.mark.skipif(
    not (REPO / PROFILE).is_file() or not (REPO / FRAME_PNG).is_file(),
    reason="EXP-007 evidence not present",
)


def _copy_evidence(dest: Path) -> Path:
    for exp in ("exp-006", "exp-007"):
        shutil.copytree(
            REPO / "experiments" / "evidence" / exp, dest / "experiments" / "evidence" / exp
        )
    return dest


@pytest.fixture(scope="module")
def read_client() -> Iterator[TestClient]:
    """The repository itself, read only."""
    with TestClient(create_app(REPO)) as client:
        yield client


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return _copy_evidence(tmp_path / "root")


@pytest.fixture
def client(root: Path) -> TestClient:
    return TestClient(create_app(root))


def _err(r: Any, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    body = r.json()
    assert body["code"] == code
    assert isinstance(body["detail"], str) and body["detail"]


# -- defaults, sessions, frames -------------------------------------------------------------


def test_defaults_list_every_config_field(read_client: TestClient) -> None:
    d = read_client.get("/api/defaults").json()
    assert set(d["configs"]) == {"grid", "calibration", "cells"}
    assert d["configs"]["cells"]["patch_size"] == 16
    assert d["classes"][0] == "plain-ground"
    assert d["label_classes"] == [*d["classes"], "hill", "other"]
    assert d["map_classes"] == [*d["classes"], "hill", "other", "unknown"]
    assert d["terrains"] == ["ground", "hill", "cliff", "water", "unknown"]
    assert d["flags"] == ["locked", "blocked"]
    assert d["unknown"] == "unknown"
    assert d["slopes"] == ["unknown", "u+", "u-", "v+", "v-"]


def test_sessions_and_session_frames(read_client: TestClient) -> None:
    sessions = {s["profile"]: s for s in read_client.get("/api/sessions").json()}
    assert sessions[PROFILE]["frame_count"] == 8
    assert sessions[PROFILE]["reference"] == "zoom-ladder-005"
    session = read_client.get("/api/sessions/frames", params={"profile": PROFILE}).json()
    frames = {f["frame_id"]: f for f in session["frames"]}
    f = frames[FRAME]
    assert f["path"] == FRAME_PNG
    assert (f["width"], f["height"]) == (1440, 1080)
    assert len(f["board_to_screen"]) == 3 and len(f["board_to_screen"][0]) == 3
    assert len(f["region_board"]) == 4
    assert f["label_files"] == [f"{LABELS}/{FRAME}.json"]
    assert frames["pan-mid-002"]["label_files"] == []
    assert session["failures"] == []
    _err(
        read_client.get("/api/sessions/frames", params={"profile": f"{EXP7}/nope.json"}),
        404,
        "not-found",
    )


def test_frame_image_is_the_png_unmodified(read_client: TestClient) -> None:
    r = read_client.get("/api/frames/image", params={"path": FRAME_PNG})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == (REPO / FRAME_PNG).read_bytes()
    _err(
        read_client.get("/api/frames/image", params={"path": f"{EXP7}/nope.png"}), 404, "not-found"
    )
    _err(read_client.get("/api/frames/image", params={"path": PROFILE}), 404, "not-found")


def test_frame_cells_have_four_corner_polygons(read_client: TestClient) -> None:
    r = read_client.get("/api/frames/cells", params={"profile": PROFILE, "frame_id": FRAME})
    cells = r.json()["cells"]
    assert len(cells) > 100
    assert all(len(c["polygon"]) == 4 for c in cells)
    _err(
        read_client.get("/api/frames/cells", params={"profile": PROFILE, "frame_id": "nope"}),
        404,
        "not-found",
    )


def test_frame_crop_is_a_png_and_404s_for_a_cell_not_shown(read_client: TestClient) -> None:
    cells = read_client.get("/api/frames/cells", params={"profile": PROFILE, "frame_id": FRAME})
    c = cells.json()["cells"][len(cells.json()["cells"]) // 2]
    params: dict[str, Any] = {"profile": PROFILE, "frame_id": FRAME, "u": c["u"], "v": c["v"]}
    r = read_client.get("/api/frames/crop", params={**params, "size": 96})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    assert img is not None and max(img.shape[:2]) == 96
    _err(read_client.get("/api/frames/crop", params={**params, "u": 900}), 404, "not-found")


# -- detection ------------------------------------------------------------------------------


def test_detect_matches_the_detector_and_honours_configs(read_client: TestClient) -> None:
    started = time.perf_counter()
    r = read_client.post("/api/detect", json={"profile": PROFILE, "frame_id": FRAME})
    assert r.status_code == 200, r.text
    assert time.perf_counter() - started < 10  # a few seconds at most on one frame
    body = r.json()
    obs = body["observations"]
    assert sum(body["counts"].values()) == len(obs) > 100
    assert body["provenance"]["frame_id"] == FRAME
    assert set(obs[0]) >= {"u", "v", "label", "best_class", "confidence", "distance", "polygon"}
    assert len(obs[0]["features"]) == 7
    strict = read_client.post(
        "/api/detect",
        json={
            "profile": PROFILE,
            "frame_id": FRAME,
            "configs": {"cells": {"min_confidence": 1.01}},
        },
    ).json()
    assert strict["counts"] == {"unknown": len(obs)}


def test_detect_second_call_uses_the_caches(read_client: TestClient) -> None:
    body = {"profile": PROFILE, "frame_id": FRAME}
    read_client.post("/api/detect", json=body)
    started = time.perf_counter()
    assert read_client.post("/api/detect", json=body).status_code == 200
    assert time.perf_counter() - started < 3


def test_detect_errors(read_client: TestClient, root: Path, client: TestClient) -> None:
    body = {"profile": PROFILE, "frame_id": FRAME}
    _err(read_client.post("/api/detect", json={**body, "frame_id": "nope"}), 404, "not-found")
    _err(
        read_client.post("/api/detect", json={**body, "model": f"{EXP7}/nope.json"}),
        404,
        "not-found",
    )
    _err(
        read_client.post("/api/detect", json={**body, "configs": {"cells": {"nope": 1}}}),
        422,
        "invalid-config",
    )
    _err(
        read_client.post("/api/detect", json={**body, "configs": {"cells": {"patch_size": "x"}}}),
        422,
        "invalid-config",
    )
    _err(
        read_client.post("/api/detect", json={**body, "model": LABELS + f"/{FRAME}.json"}),
        422,
        "invalid-document",
    )
    # A frame the profile lists as failed does not calibrate.
    path = root / PROFILE
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["failures"].append(
        {
            "frame_id": "bad",
            "path": None,
            "reason": "grid-not-found",
            "detail": "no lines",
            "grid": None,
            "attempts": [],
        }
    )
    path.write_text(json.dumps(profile), encoding="utf-8")
    _err(client.post("/api/detect", json={**body, "frame_id": "bad"}), 409, "calibration-failed")
    # A frame whose image differs from the profile's hash.
    profile["frames"][0]["content_hash"] = "sha256:0"
    path.write_text(json.dumps(profile), encoding="utf-8")
    first = profile["frames"][0]["frame_id"]
    _err(client.post("/api/detect", json={**body, "frame_id": first}), 409, "calibration-failed")


# -- paths ----------------------------------------------------------------------------------

ESCAPES = [
    "../outside.png",
    f"{EXP7}/../../../../outside.png",
    "/etc/passwd",
    "C:/Windows/x.png",
    "C:x",
]


@pytest.mark.parametrize("bad", ESCAPES)
def test_paths_outside_the_root_are_rejected_everywhere(client: TestClient, bad: str) -> None:
    doc = client.get("/api/labels/file", params={"path": f"{LABELS}/{FRAME}.json"}).json()
    reads = [
        client.get("/api/frames/image", params={"path": bad}),
        client.get("/api/sessions/frames", params={"profile": bad}),
        client.get("/api/frames/cells", params={"profile": bad, "frame_id": FRAME}),
        client.get("/api/labels/file", params={"path": bad}),
        client.get("/api/board-map", params={"path": bad}),
        client.post("/api/detect", json={"profile": bad, "frame_id": FRAME}),
        client.post("/api/detect", json={"profile": PROFILE, "frame_id": FRAME, "model": bad}),
        client.post("/api/pipeline/grid", json={"image": bad}),
        client.post("/api/pipeline/grid", json={"image": FRAME_PNG, "reference": bad}),
        client.post("/api/pipeline/calibrate", json={"frames": [bad]}),
        client.post("/api/eval", json={"label_files": [bad]}),
        client.post("/api/board-map/build", json={"profile": bad, "label_files": []}),
        client.post("/api/board-map/build", json={"profile": PROFILE, "label_files": [bad]}),
        client.post("/api/board-map/build", json={"profile": PROFILE, "base": bad}),
        client.put(
            "/api/labels/file",
            json={"path": bad, "document": doc["document"], "expected_hash": None},
        ),
    ]
    for r in reads:
        _err(r, 400, "path-outside-root")


def test_symlinks_out_of_the_root_are_rejected(
    tmp_path: Path, root: Path, client: TestClient
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes((root / FRAME_PNG).read_bytes())
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted here")
    _err(
        client.get("/api/frames/image", params={"path": "link/secret.png"}),
        400,
        "path-outside-root",
    )
    doc = client.get("/api/labels/file", params={"path": f"{LABELS}/{FRAME}.json"}).json()[
        "document"
    ]
    _err(
        client.put("/api/labels/file", json={"path": "link/new.json", "document": doc}),
        400,
        "path-outside-root",
    )
    assert not (outside / "new.json").exists()


def test_a_label_file_pointing_outside_the_root_is_rejected(root: Path, client: TestClient) -> None:
    path = root / LABELS / f"{FRAME}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["image"] = "../../../../secret.png"
    path.write_text(json.dumps(doc), encoding="utf-8")
    _err(
        client.get("/api/labels/file", params={"path": f"{LABELS}/{FRAME}.json"}),
        400,
        "path-outside-root",
    )


def test_writes_only_go_to_json_files_outside_hidden_folders(client: TestClient) -> None:
    doc = client.get("/api/labels/file", params={"path": f"{LABELS}/{FRAME}.json"}).json()[
        "document"
    ]
    for target in (FRAME_PNG, f"{EXP7}/labels/.hidden.json", ".git/labels.json"):
        _err(
            client.put("/api/labels/file", json={"path": target, "document": doc}),
            422,
            "invalid-document",
        )


# -- labels ---------------------------------------------------------------------------------


def test_labels_list_and_read(read_client: TestClient) -> None:
    files = read_client.get("/api/labels").json()["files"]
    by_path = {f["path"]: f for f in files}
    info = by_path[f"{LABELS}/{FRAME}.json"]
    assert info["frame_id"] == FRAME and info["split"] == "test" and info["cell_count"] == 335
    r = read_client.get("/api/labels/file", params={"path": f"{LABELS}/{FRAME}.json"}).json()
    assert r["file_hash"].startswith("sha256:")
    # the committed file is schema 1; it is served through the mapping, as schema 2
    assert r["document"]["kind"] == "tvw-cell-labels" and r["document"]["schema"] == 2
    assert r["document"]["cells"][0].keys() == {"u", "v", "terrain", "slope", "flags", "ignore"}
    assert r["document"]["cells"][0]["slope"] is None
    on_disk = {(c.u, c.v): c for c in load_labels(REPO / LABELS / f"{FRAME}.json").cells}
    for c in r["document"]["cells"]:
        want = on_disk[(c["u"], c["v"])]
        assert (c["terrain"], tuple(c["flags"]), c["ignore"]) == (
            want.terrain, want.flags, want.ignore,
        )  # fmt: skip
    _err(read_client.get("/api/labels/file", params={"path": PROFILE}), 422, "invalid-document")
    _err(
        read_client.get("/api/labels/file", params={"path": f"{LABELS}/no.json"}), 404, "not-found"
    )


def test_saved_labels_load_and_pass_cells_eval(
    root: Path, client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    read = client.get("/api/labels/file", params={"path": rel}).json()
    doc = read["document"]
    old = next(c for c in doc["cells"] if (c["u"], c["v"]) == (3, 12))
    old.update(terrain="unknown", flags=["blocked"])
    doc["cells"].append({"u": 100, "v": 100, "terrain": "unknown", "flags": []})
    r = client.put(
        "/api/labels/file", json={"path": rel, "document": doc, "expected_hash": read["file_hash"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["file_hash"] == sha256_of((root / rel).read_bytes())

    lf = load_labels(root / rel)  # loads with cell_labels
    assert lf.review == "human-reviewed"
    assert lf.date == routes_data.today()
    assert lf.labeller == routes_data.LABELLER  # the client did not change the agent's labeller
    assert {(c.u, c.v): c.tile for c in lf.cells}[(3, 12)] == Tile("unknown", ("blocked",))
    assert json.loads((root / rel).read_text(encoding="utf-8"))["schema"] == 2  # always schema 2
    again = client.get("/api/labels/file", params={"path": rel}).json()
    assert again["file_hash"] == r.json()["file_hash"]
    assert again["document"]["review"] == "human-reviewed"
    assert {f["path"]: f for f in client.get("/api/labels").json()["files"]}[rel][
        "cell_count"
    ] == 336

    # ... and the file passes `tvw-detect cells-eval` (cell (100, 100) is off the frame, so
    # drop it from the saved file first).
    doc["cells"].pop()
    again = client.get("/api/labels/file", params={"path": rel}).json()
    client.put(
        "/api/labels/file",
        json={"path": rel, "document": doc, "expected_hash": again["file_hash"]},
    )
    code = detect_cli.main(["cells-eval", str(root / rel), "--root", str(root), "--split", "all"])
    assert code == 0
    cli = json.loads(capsys.readouterr().out)
    api = client.post("/api/eval", json={"label_files": [rel], "split": None}).json()
    assert api["cell_count"] == cli["overall"]["cells"] == len(doc["cells"])
    assert api["per_frame"].keys() == cli["per_frame"].keys()


def test_label_put_keeps_a_labeller_the_client_changed(client: TestClient) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    read = client.get("/api/labels/file", params={"path": rel}).json()
    doc = {**read["document"], "labeller": "Chad"}
    r = client.put(
        "/api/labels/file", json={"path": rel, "document": doc, "expected_hash": read["file_hash"]}
    )
    assert r.status_code == 200
    assert (
        client.get("/api/labels/file", params={"path": rel}).json()["document"]["labeller"]
        == "Chad"
    )


def test_label_put_keeps_a_name_set_on_an_earlier_save(client: TestClient) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    for _ in range(2):  # the second save resends the unchanged name of a human-reviewed file
        read = client.get("/api/labels/file", params={"path": rel}).json()
        doc = {**read["document"], "labeller": "Chad"}
        r = client.put(
            "/api/labels/file",
            json={"path": rel, "document": doc, "expected_hash": read["file_hash"]},
        )
        assert r.status_code == 200
    assert (
        client.get("/api/labels/file", params={"path": rel}).json()["document"]["labeller"]
        == "Chad"
    )


def test_label_put_conflicts_and_new_files(client: TestClient) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    read = client.get("/api/labels/file", params={"path": rel}).json()
    doc = read["document"]
    # stale hash, and no hash for an existing file
    _err(
        client.put(
            "/api/labels/file", json={"path": rel, "document": doc, "expected_hash": "sha256:0"}
        ),
        409,
        "conflict",
    )
    _err(client.put("/api/labels/file", json={"path": rel, "document": doc}), 409, "conflict")
    # a hash for a file that does not exist
    new = f"{LABELS}/new.json"
    _err(
        client.put(
            "/api/labels/file",
            json={"path": new, "document": doc, "expected_hash": read["file_hash"]},
        ),
        409,
        "conflict",
    )
    # a new file needs no hash, and a second write of it then needs the first write's hash
    first = client.put("/api/labels/file", json={"path": new, "document": doc})
    assert first.status_code == 200
    _err(client.put("/api/labels/file", json={"path": new, "document": doc}), 409, "conflict")
    changed = {**doc, "cells": [{**doc["cells"][0], "terrain": "water"}, *doc["cells"][1:]]}
    second = client.put(
        "/api/labels/file",
        json={"path": new, "document": changed, "expected_hash": first.json()["file_hash"]},
    )
    assert second.status_code == 200
    assert second.json()["file_hash"] != first.json()["file_hash"]
    # a write made against the first version is stale now
    _err(
        client.put(
            "/api/labels/file",
            json={"path": new, "document": doc, "expected_hash": first.json()["file_hash"]},
        ),
        409,
        "conflict",
    )


def test_label_put_refuses_bad_documents(root: Path, client: TestClient) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    read = client.get("/api/labels/file", params={"path": rel}).json()

    def put(doc: dict[str, Any]) -> Any:
        return client.put(
            "/api/labels/file",
            json={"path": rel, "document": doc, "expected_hash": read["file_hash"]},
        )

    base = read["document"]
    _err(
        put({**base, "cells": [*base["cells"], {"u": 1, "v": 1, "terrain": "swamp"}]}),
        422,
        "invalid-document",
    )
    _err(
        put({**base, "cells": [*base["cells"], {"u": 1, "v": 1, "terrain": "ground",
                                                "flags": ["haunted"]}]}),
        422,
        "invalid-document",
    )  # fmt: skip
    assert put({**base, "schema": 1}).status_code == 422  # writes are schema 2 only
    _err(put({**base, "cells": [*base["cells"], base["cells"][0]]}), 422, "invalid-document")
    _err(put({**base, "content_hash": "sha256:0"}), 422, "invalid-document")
    _err(
        put({**base, "calibration": {"profile": PROFILE, "frame_id": "nope"}}),
        422,
        "invalid-document",
    )
    assert put({**base, "kind": "tvw-board-map"}).status_code == 422  # pydantic body validation
    # nothing was written
    assert (
        client.get("/api/labels/file", params={"path": rel}).json()["file_hash"]
        == read["file_hash"]
    )
    # overwriting a file that is not a label file is refused
    other = client.put(
        "/api/labels/file",
        json={
            "path": PROFILE,
            "document": base,
            "expected_hash": sha256_of((root / PROFILE).read_bytes()),
        },
    )
    _err(other, 422, "invalid-document")


def test_hill_labels_save_load_and_reach_the_board_map(root: Path, client: TestClient) -> None:
    rel = f"{LABELS}/{FRAME}.json"
    read = client.get("/api/labels/file", params={"path": rel}).json()
    doc = read["document"]
    doc["cells"][0].update({"terrain": "hill", "slope": "u+", "flags": ["blocked"]})
    doc["cells"][1].update({"terrain": "hill", "flags": [], "ignore": False})
    u, v = doc["cells"][0]["u"], doc["cells"][0]["v"]
    put = client.put(
        "/api/labels/file", json={"path": rel, "document": doc, "expected_hash": read["file_hash"]}
    )
    assert put.status_code == 200, put.text
    lf = load_labels(root / rel)
    assert (lf.cells[0].terrain, lf.cells[0].slope, lf.cells[0].flags) == (
        "hill",
        "u+",
        ("blocked",),
    )
    assert lf.cells[1].terrain == "hill" and lf.cells[1].slope is None
    back = client.get("/api/labels/file", params={"path": rel}).json()["document"]["cells"]
    assert back[0]["slope"] == "u+" and back[2].get("slope") is None
    # a slope on a cell that is not a hill is refused
    again = client.get("/api/labels/file", params={"path": rel}).json()
    bad = again["document"]
    bad["cells"][2]["slope"] = "u+"
    _err(
        client.put(
            "/api/labels/file",
            json={"path": rel, "document": bad, "expected_hash": again["file_hash"]},
        ),
        422,
        "invalid-document",
    )
    built = _build(client, detect=False, label_files=[rel])
    cell = next(c for c in built["document"]["cells"] if (c["u"], c["v"]) == (u, v))
    assert (cell["terrain"], cell["flags"], cell["hill"]) == ("hill", ["blocked"], {"slope": "u+"})
    assert cell["source"] == {
        "terrain": "human", "flags": "human", "ignore": "human", "hill": "human",
    }  # fmt: skip
    other = next(c for c in built["document"]["cells"] if c["hill"] and (c["u"], c["v"]) != (u, v))
    assert other["hill"] == {"slope": "unknown"}
    # evaluation counts hill cells as labelled cells of their own row
    ev = client.post("/api/eval", json={"label_files": [rel], "split": None}).json()
    assert ev["classes"][-2:] == ["hill", "other"]
    row = ev["confusion"][ev["classes"].index("hill")]
    assert sum(row) == 1 and "recall" in next(s for s in ev["per_class"] if s["class"] == "hill")


# -- evaluation -----------------------------------------------------------------------------


def test_eval_matches_cells_eval(
    read_client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    files = [f"{LABELS}/{n}.json" for n in ("pan-mid-003", "pan-mid-004", "zoom-ladder-013")]
    r = read_client.post("/api/eval", json={"label_files": files, "split": "test"})
    assert r.status_code == 200, r.text
    api = r.json()
    code = detect_cli.main(["cells-eval", *files, "--root", str(REPO), "--split", "test"])
    assert code == 0
    cli = json.loads(capsys.readouterr().out)

    assert api["classes"] == [
        "plain-ground",
        "padlock-tile",
        "red-tile",
        "dark-terrain",
        "object",
        "hill",
        "other",
    ]
    assert api["predicted_labels"] == [*api["classes"][:-2], "unknown"]
    assert api["cell_count"] == cli["overall"]["cells"]
    assert sum(map(sum, api["confusion"])) == api["cell_count"]
    assert round(api["unknown_rate"], 4) == cli["overall"]["unknown_rate"]
    for row, truth in zip(api["confusion"], api["classes"], strict=True):
        expected = cli["overall"]["confusion"].get(truth, {})
        assert dict(zip(api["predicted_labels"], row, strict=True)) == {
            p: expected.get(p, 0) for p in api["predicted_labels"]
        }
    for score in api["per_class"]:
        want = cli["overall"]["per_class"].get(score["class"])
        if want is not None and score["class"] != "other":
            assert round(score["precision"], 4) == want["precision"]
            assert round(score["recall"], 4) == want["recall"]
    assert set(api["per_frame"]) == set(cli["per_frame"])
    # the tile view is the CLI's `tiles`
    assert [a["axis"] for a in api["axes"]] == list(cli["tiles"]["overall"]["axes"])
    for a in api["axes"]:
        want = cli["tiles"]["overall"]["axes"][a["axis"]]
        assert (a["support"], a["predicted"], a["tp"]) == (
            want["support"], want["predicted"], want["tp"],
        )  # fmt: skip
        assert (a["precision"] is None) == (want["precision"] is None)
        if want["precision"] is not None:
            assert round(a["precision"], 4) == want["precision"]
    assert set(api["per_frame_axes"]) == set(cli["tiles"]["per_frame"])
    wrong = [(m["truth"], m["predicted"]) for m in api["mistakes"]]
    assert all(t != p for t, p in wrong)
    m = api["mistakes"][0] if api["mistakes"] else None
    if m is not None:
        assert set(m) == {"label_file", "frame_id", "u", "v", "truth", "predicted", "confidence"}
        assert m["label_file"] in files


def test_eval_split_filter_and_errors(read_client: TestClient) -> None:
    train = f"{LABELS}/zoom-ladder-005.json"
    ok = read_client.post("/api/eval", json={"label_files": [train], "split": "train"})
    assert ok.status_code == 200
    _err(
        read_client.post("/api/eval", json={"label_files": [train], "split": "test"}),
        422,
        "invalid-document",
    )
    _err(read_client.post("/api/eval", json={"label_files": [PROFILE]}), 422, "invalid-document")
    _err(
        read_client.post("/api/eval", json={"label_files": [f"{LABELS}/no.json"]}), 404, "not-found"
    )
    _err(
        read_client.post(
            "/api/eval",
            json={"label_files": [train], "split": "train", "configs": {"cells": {"x": 1}}},
        ),
        422,
        "invalid-config",
    )


# -- board map ------------------------------------------------------------------------------


def _build(client: TestClient, **extra: Any) -> dict[str, Any]:
    r = client.post(
        "/api/board-map/build", json={"profile": PROFILE, "label_files": SESSION_LABELS, **extra}
    )
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def test_board_map_build_put_get_round_trip(root: Path, client: TestClient) -> None:
    built = _build(client)
    doc = built["document"]
    assert doc["kind"] == "tvw-board-map" and doc["schema"] == 3 and doc["profile"] == PROFILE
    assert doc["detector"]["detector_version"] == "cells-1"
    assert len(doc["frames"]) == 8 and sum(f["detected"] for f in doc["frames"]) == 8
    assert sum(1 for f in doc["frames"] if f["labels"]) == 3
    # the view's summary and conflicts are the module's
    from_doc = BoardMap.from_dict(json.loads(json.dumps(_file_form(doc))))
    assert built["summary"]["cells"] == len(doc["cells"]) == len(from_doc.cells)
    assert [(c["u"], c["v"]) for c in built["conflicts"]] == [
        (c.u, c.v) for c in conflicting_cells(from_doc)
    ]
    assert built["conflicts"] and set(built["conflicts"][0]["kinds"]) <= {
        "labels",
        "detector",
        "label-detector",
    }
    # nothing was written by the build
    assert not list((root / EXP7).glob("*map*.json"))

    rel = f"{EXP7}/board-map.json"
    put = client.put("/api/board-map", json={"path": rel, "document": doc})
    assert put.status_code == 200, put.text
    on_disk = BoardMap.load(root / rel)  # a valid tvw-board-map file
    assert on_disk == from_doc
    got = client.get("/api/board-map", params={"path": rel}).json()
    assert got["file_hash"] == put.json()["file_hash"]
    assert got["document"] == doc
    assert got["summary"] == built["summary"] and got["conflicts"] == built["conflicts"]
    # the same bytes as `tvw-detect board-map`'s writer
    assert (root / rel).read_text(encoding="utf-8") == from_doc.to_json()


def _file_form(doc: dict[str, Any]) -> dict[str, Any]:
    """An API document as the file holds it: no ``hill`` key unless the cell is a hill, no
    ``corners`` unless one is unlinked, and only ``linked`` in a linked corner."""
    out: dict[str, Any] = json.loads(json.dumps(doc))
    for c in out["cells"]:
        if c["hill"] is None:
            del c["hill"]
        if c["source"]["hill"] is None:
            del c["source"]["hill"]
        if c["corners"] is None:
            del c["corners"]
        else:
            c["corners"] = [{k: x for k, x in k4.items() if x is not None} for k4 in c["corners"]]
    return out


def test_board_map_edit_validate_and_keep_through_a_rebuild(root: Path, client: TestClient) -> None:
    built = _build(client, detect=False)
    cell = built["document"]["cells"][0]
    u, v = cell["u"], cell["v"]
    edited = client.post(
        "/api/board-map/edit",
        json={
            "document": built["document"],
            "edits": [
                {"u": u, "v": v, "terrain": "hill"},
                {"u": u, "v": v, "slope": "u+", "notes": "rises to +u", "validated": True},
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    e = next(c for c in edited.json()["document"]["cells"] if (c["u"], c["v"]) == (u, v))
    assert e["terrain"] == "hill" and e["hill"] == {"slope": "u+"}
    assert e["source"]["terrain"] == "human" and e["source"]["hill"] == "human"
    assert e["source"]["flags"] == cell["source"]["flags"]  # untouched axes keep their source
    assert e["validated"] and e["notes"] == "rises to +u"
    assert edited.json()["summary"]["validated"] == 1

    rel = f"{EXP7}/map-edit.json"
    put = client.put("/api/board-map", json={"path": rel, "document": edited.json()["document"]})
    assert put.status_code == 200
    rebuilt = _build(client, detect=False, base=rel)
    kept = next(c for c in rebuilt["document"]["cells"] if (c["u"], c["v"]) == (u, v))
    assert kept["terrain"] == "hill" and kept["validated"] and kept["hill"] == {"slope": "u+"}
    # flags and ignore are edited on their own
    flagged = client.post(
        "/api/board-map/edit",
        json={"document": built["document"], "edits": [
            {"u": u, "v": v, "flags": ["locked", "blocked"], "ignore": True}]},
    ).json()["document"]["cells"][0]  # fmt: skip
    assert (flagged["terrain"], flagged["flags"], flagged["ignore"]) == (
        cell["terrain"], ["locked", "blocked"], True,
    )  # fmt: skip
    assert flagged["source"]["flags"] == flagged["source"]["ignore"] == "human"


def test_board_map_errors(root: Path, client: TestClient) -> None:
    built = _build(client, detect=False)
    doc = built["document"]
    rel = f"{EXP7}/board-map.json"
    _err(client.get("/api/board-map", params={"path": rel}), 404, "not-found")
    _err(client.get("/api/board-map", params={"path": PROFILE}), 422, "invalid-document")
    bad_class = json.loads(json.dumps(doc))
    bad_class["cells"][0]["terrain"] = "swamp"
    _err(
        client.put("/api/board-map", json={"path": rel, "document": bad_class}),
        422,
        "invalid-document",
    )
    hill_without_attribute = json.loads(json.dumps(doc))
    hill_without_attribute["cells"][0]["terrain"] = "hill"
    _err(
        client.put("/api/board-map", json={"path": rel, "document": hill_without_attribute}),
        422,
        "invalid-document",
    )
    escaping = {**doc, "profile": "../x.json"}
    _err(
        client.put("/api/board-map", json={"path": rel, "document": escaping}),
        400,
        "path-outside-root",
    )
    _err(
        client.post(
            "/api/board-map/edit",
            json={"document": doc, "edits": [{"u": 0, "v": 0, "slope": "u+"}]},
        ),
        422,
        "invalid-document",
    )
    assert not (root / rel).exists()

    first = client.put("/api/board-map", json={"path": rel, "document": doc})
    assert first.status_code == 200
    _err(client.put("/api/board-map", json={"path": rel, "document": doc}), 409, "conflict")
    _err(
        client.put(
            "/api/board-map", json={"path": rel, "document": doc, "expected_hash": "sha256:0"}
        ),
        409,
        "conflict",
    )
    _err(
        client.put(
            "/api/board-map",
            json={"path": f"{EXP7}/other.json", "document": doc, "expected_hash": "sha256:0"},
        ),
        409,
        "conflict",
    )
    assert (
        client.put(
            "/api/board-map",
            json={"path": rel, "document": doc, "expected_hash": first.json()["file_hash"]},
        ).status_code
        == 200
    )
    # a label file of another frame's profile, or a missing label file
    _err(
        client.post(
            "/api/board-map/build",
            json={"profile": PROFILE, "label_files": [f"{LABELS}/pan-mid-009.json"]},
        ),
        422,
        "invalid-document",
    )
    _err(client.post("/api/board-map/build", json={"profile": f"{EXP7}/no.json"}), 404, "not-found")
    _err(
        client.post("/api/board-map/build", json={"profile": PROFILE, "frame_ids": ["nope"]}),
        422,
        "invalid-document",
    )


def test_board_map_cell_view_across_frames(read_client: TestClient) -> None:
    cells = read_client.get(
        "/api/frames/cells", params={"profile": PROFILE, "frame_id": FRAME}
    ).json()
    c = (
        next(c for c in cells["cells"] if (c["u"], c["v"]) == (3, 12))
        if any((c["u"], c["v"]) == (3, 12) for c in cells["cells"])
        else cells["cells"][0]
    )
    r = read_client.get(
        "/api/board-map/cell",
        params={"profile": PROFILE, "u": c["u"], "v": c["v"], "label_files": SESSION_LABELS},
    )
    assert r.status_code == 200, r.text
    view = r.json()
    ids = [f["frame_id"] for f in view["frames"]]
    assert FRAME in ids and len(ids) == len(set(ids))
    mine = next(f for f in view["frames"] if f["frame_id"] == FRAME)
    assert mine["label"] is not None and mine["detector"] is not None
    assert set(mine["label"]) == {"terrain", "flags", "ignore"}
    assert mine["agrees"] == label_agrees(Tile.from_dict(mine["label"]), mine["detector"])
    for fid, url in view["crop_urls"].items():
        assert fid in ids
        crop = read_client.get(url)
        assert crop.status_code == 200 and crop.headers["content-type"] == "image/png"
    assert set(view["conflicts"]) <= {"labels", "detector", "label-detector"}
    # a cell no frame shows
    far = read_client.get(
        "/api/board-map/cell", params={"profile": PROFILE, "u": 900, "v": 900}
    ).json()
    assert far["frames"] == [] and far["crop_urls"] == {}


# -- overlay geometry -----------------------------------------------------------------------

TERRACE = "pan-mid-004"


def _cells(client: TestClient, frame: str, board_map: str | None = None) -> dict[str, Any]:
    params = {"profile": PROFILE, "frame_id": frame}
    if board_map is not None:
        params["board_map"] = board_map
    r = client.get("/api/frames/cells", params=params)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def _by_key(cells: dict[str, Any]) -> dict[tuple[int, int], dict[str, Any]]:
    return {(c["u"], c["v"]): c for c in cells["cells"]}


def test_frame_cells_are_drawn_with_the_frames_own_geometry(read_client: TestClient) -> None:
    body = _cells(read_client, TERRACE)
    assert body["geometry"] == "frame" and body["board_map"] is None
    cam = body["camera"]
    assert len(cam["projection"]) == 3 and len(cam["projection"][0]) == 4
    assert cam["refit_points"] > 300 and 54.5 < cam["elevation_deg"] < 55.0
    session = read_client.get("/api/sessions/frames", params={"profile": PROFILE}).json()
    h = np.array(next(f for f in session["frames"] if f["frame_id"] == TERRACE)["board_to_screen"])
    moved = 0
    for c in body["cells"]:
        assert len(c["polygon"]) == 4 and len(c["corners"]) == 4
        flat = np.array(
            [h @ [c["u"] + a, c["v"] + b, 1.0] for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
        )
        flat = flat[:, :2] / flat[:, 2:]
        if np.abs(np.array(c["polygon"]) - flat).max() > 5.0:
            moved += 1
            assert any(k["point"][2] != 0.0 for k in c["corners"])
    assert moved > 100  # the +0.5 terrace
    assert sum(c["geometry_known"] for c in body["cells"]) > 0.7 * len(body["cells"])


def test_geometry_edits_preview_save_and_reach_every_frame(root: Path, client: TestClient) -> None:
    rel = f"{EXP7}/board-map-geometry.json"
    doc = _build(client, detect=False)["document"]
    put = client.put("/api/board-map", json={"path": rel, "document": doc})
    assert put.status_code == 200, put.text
    base = _by_key(_cells(client, FRAME, rel))
    assert _cells(client, FRAME, rel)["geometry"] == "board-map"
    # a vertex whose four cells are all on the frame
    u, v = next(
        (u + 1, v + 1) for (u, v) in base
        if all((u + a, v + b) in base for a in (0, 1) for b in (0, 1))
    )  # fmt: skip
    touching = [(u - 1, v - 1), (u, v - 1), (u - 1, v), (u, v)]
    edits = [{"op": "move-vertex", "u": u, "v": v, "h": 1.5}]
    r = client.post(
        "/api/board-map/geometry", json={"document": doc, "edits": edits, "frame_id": FRAME}
    )
    assert r.status_code == 200, r.text
    preview = r.json()
    assert {
        "u": u, "v": v, "du": 0.0, "dv": 0.0, "h": 1.5, "source": "human", "known": True,
    } in preview["document"]["vertices"]  # fmt: skip
    after = _by_key(preview["frame"])
    changed = {k for k in base if after[k]["polygon"] != base[k]["polygon"]}
    assert changed >= set(touching)
    for key in changed - set(touching):  # unknown vertices interpolated from the new one
        moved = [i for i in range(4) if after[key]["polygon"][i] != base[key]["polygon"][i]]
        assert moved and not any(after[key]["corners"][i]["known"] for i in moved)
    # nothing was written by the preview
    assert sha256_of((root / rel).read_bytes()) == put.json()["file_hash"]

    # an unlinked corner moves only its own cell
    one = client.post(
        "/api/board-map/geometry",
        json={
            "document": preview["document"],
            "edits": [{"op": "move-corner", "u": u, "v": v, "corner": 0, "h": -0.5}],
            "frame_id": FRAME,
        },
    ).json()
    again = _by_key(one["frame"])
    assert {k for k in after if again[k]["polygon"] != after[k]["polygon"]} == {(u, v)}
    assert again[(u, v)]["corners"][0]["linked"] is False
    cell = next(c for c in one["document"]["cells"] if (c["u"], c["v"]) == (u, v))
    assert cell["corners"][0]["h"] == -0.5 and cell["corners"][1]["linked"] is True

    # saved with the hash it was read with; a stale hash is refused
    saved = client.put(
        "/api/board-map",
        json={"path": rel, "document": one["document"], "expected_hash": put.json()["file_hash"]},
    )
    assert saved.status_code == 200, saved.text
    _err(
        client.put(
            "/api/board-map",
            json={"path": rel, "document": doc, "expected_hash": put.json()["file_hash"]},
        ),
        409,
        "conflict",
    )
    # every frame of the session draws the saved vertex through its own camera
    for fid in (FRAME, TERRACE):
        body = _cells(client, fid, rel)
        cells = _by_key(body)
        p = np.array(body["camera"]["projection"])
        for key, k in zip(touching[:3], (2, 3, 1), strict=True):
            if key in cells:
                q = p @ np.array([u, v, 1.5, 1.0])
                assert cells[key]["polygon"][k] == pytest.approx(list(q[:2] / q[2]), abs=1e-3)
    # a rebuild on the saved map keeps the human geometry
    rebuilt = _build(client, detect=False, base=rel)["document"]
    assert any(x["u"] == u and x["v"] == v and x["h"] == 1.5 for x in rebuilt["vertices"])
    kept = next(c for c in rebuilt["cells"] if (c["u"], c["v"]) == (u, v))
    assert kept["corners"][0]["h"] == -0.5

    # the cell view draws the cell on each crop
    view = client.get(
        "/api/board-map/cell", params={"profile": PROFILE, "u": u, "v": v, "board_map": rel}
    ).json()
    poly = view["crop_polygons"][FRAME]
    assert len(poly["polygon"]) == 4 and max(poly["width"], poly["height"]) == 128
    assert all(
        -1 <= x <= poly["width"] + 1 and -1 <= y <= poly["height"] + 1 for x, y in poly["polygon"]
    )
    assert "board_map=" in view["crop_urls"][FRAME]
    crop = client.get(view["crop_urls"][FRAME])
    img = cv2.imdecode(np.frombuffer(crop.content, np.uint8), cv2.IMREAD_COLOR)
    assert img is not None and img.shape[:2] == (poly["height"], poly["width"])


def test_geometry_edit_errors(root: Path, client: TestClient) -> None:
    doc = _build(client, detect=False)["document"]

    def post(edits: list[dict[str, Any]], **extra: Any) -> Any:
        return client.post(
            "/api/board-map/geometry", json={"document": doc, "edits": edits, **extra}
        )

    _err(post([{"op": "unlink", "u": 0, "v": 0, "corner": 9}]), 422, "invalid-document")
    _err(post([{"op": "raise", "cells": [[0, 0]]}]), 422, "invalid-document")
    assert post([{"op": "fly", "u": 0, "v": 0}]).status_code == 422  # pydantic
    _err(post([], frame_id="nope"), 404, "not-found")
    assert post([]).json()["frame"] is None
    other = {**doc, "profile": f"{EXP7}/calibration-pan-mid-009.json"}
    rel = f"{EXP7}/other-map.json"
    assert client.put("/api/board-map", json={"path": rel, "document": other}).status_code == 200
    _err(
        client.get(
            "/api/frames/cells", params={"profile": PROFILE, "frame_id": FRAME, "board_map": rel}
        ),
        422,
        "invalid-document",
    )


# -- pipeline -------------------------------------------------------------------------------


def test_pipeline_grid_calibrate_cells_and_export(read_client: TestClient) -> None:
    g = read_client.post("/api/pipeline/grid", json={"image": FRAME_PNG})
    assert g.status_code == 200, g.text
    grid = g.json()
    assert grid["found"] and grid["model"]["found"] and len(grid["model"]["homography"]) == 3
    overlay = read_client.get(grid["overlay_url"])
    assert overlay.status_code == 200 and overlay.headers["content-type"] == "image/png"

    refused = read_client.post(
        "/api/pipeline/grid",
        json={"image": FRAME_PNG, "configs": {"grid": {"min_line_contrast": 1e6}}},
    ).json()
    assert not refused["found"] and refused["refusal"]["found"] is False
    assert refused["overlay_url"] is None

    c = read_client.post(
        "/api/pipeline/calibrate",
        json={"frames": [FRAME_PNG, f"{EXP7}/pan-mid-004.png"], "reference": FRAME_PNG},
    )
    assert c.status_code == 200, c.text
    cal = c.json()
    assert cal["placed"] == ["pan-mid-003", "pan-mid-004"] and cal["failed"] == []
    assert cal["profile"]["kind"] == "tvw-board-calibration"
    assert cal["profile"]["frames"][0]["path"] == FRAME_PNG  # "/" separated on every platform
    assert "grid_rms_px" in cal["profile"]["frames"][0]

    cells = read_client.get(
        "/api/frames/cells", params={"profile": PROFILE, "frame_id": FRAME}
    ).json()
    pick = [[c["u"], c["v"]] for c in cells["cells"][:3]]
    s = read_client.post(
        "/api/pipeline/cells", json={"profile": PROFILE, "frame_id": FRAME, "cells": pick}
    )
    assert s.status_code == 200, s.text
    stage = s.json()
    assert len(stage["cells"]) == 3 and len(stage["features"]) == 7
    first = stage["cells"][0]
    assert set(first["scores"]) == set(first["distances"]) == set(stage["classes"])
    assert abs(sum(first["scores"].values()) - 1.0) < 1e-6
    patch = read_client.get(first["patch_url"])
    assert patch.status_code == 200 and patch.headers["content-type"] == "image/png"
    detected = read_client.post("/api/detect", json={"profile": PROFILE, "frame_id": FRAME}).json()
    by_cell = {(o["u"], o["v"]): o for o in detected["observations"]}
    for cell in stage["cells"]:
        assert cell["label"] == by_cell[(cell["u"], cell["v"])]["label"]
    _err(
        read_client.post(
            "/api/pipeline/cells",
            json={"profile": PROFILE, "frame_id": FRAME, "cells": [[900, 900]]},
        ),
        422,
        "invalid-document",
    )

    exp = read_client.post(
        "/api/pipeline/export-config", json={"configs": {"cells": {"min_confidence": 0.7}}}
    ).json()
    assert exp["cells"]["min_confidence"] == 0.7 and exp["cells"]["patch_size"] == 16
    assert "min_line_contrast" in exp["grid"] and exp["calibration"]
    _err(
        read_client.post("/api/pipeline/export-config", json={"configs": {"grid": {"nope": 1}}}),
        422,
        "invalid-config",
    )
    _err(read_client.get("/api/pipeline/artifact/nope"), 404, "not-found")


def test_pipeline_calibrate_refuses_duplicate_names_and_no_frames(read_client: TestClient) -> None:
    _err(
        read_client.post("/api/pipeline/calibrate", json={"frames": [FRAME_PNG, FRAME_PNG]}),
        422,
        "invalid-document",
    )
    _err(read_client.post("/api/pipeline/calibrate", json={"frames": []}), 422, "invalid-document")


# -- app ------------------------------------------------------------------------------------


def test_static_index_and_health_still_work(read_client: TestClient) -> None:
    assert read_client.get("/api/health").json()["status"] == "ok"
    assert read_client.get("/").status_code == 200
