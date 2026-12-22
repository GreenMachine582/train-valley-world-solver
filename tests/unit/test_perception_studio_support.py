"""Small perception functions the studio API builds on: label file I/O, per-class scores, the
labelled-cell decisions, cell crops and PNG encoding. All on synthetic data."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from cell_synth import SYNTH_CELLS, layout, render

from tvw_solver.perception import filters
from tvw_solver.perception.board_map import BoardMap, FrameEvidence, SourceFrame, merge_board_map
from tvw_solver.perception.cell_labels import (
    LABEL_CLASSES,
    SLOPES,
    LabelFile,
    LabelledFeatures,
    Tile,
    decide_labelled,
    evaluate,
    parse_labels,
    predict_labelled,
    tile_of_class,
)
from tvw_solver.perception.cells import (
    CLASSES,
    CellModel,
    FloatArray,
    candidate_cells,
    cell_features,
    class_scores,
    decide,
    fit_cell_model,
    score,
)
from tvw_solver.perception.overlay import render_cell_crop

LABEL_DOC = {
    "kind": "tvw-cell-labels",
    "schema": 2,
    "frame_id": "f1",
    "image": "a/f1.png",
    "content_hash": "sha256:abc",
    "calibration": {"profile": "a/p.json", "frame_id": "f1"},
    "split": "test",
    "labeller": "me",
    "review": "r",
    "date": "2026-01-02",
    "cells": [
        {"u": 1, "v": 2, "terrain": "ground", "flags": []},
        {"u": 3, "v": 4, "terrain": "unknown", "flags": ["locked", "blocked"]},
        {"u": 5, "v": 6, "terrain": "unknown", "flags": [], "ignore": True},
    ],
}


def test_label_file_round_trips_through_json() -> None:
    lf = parse_labels(LABEL_DOC, Path("x.json"))
    assert lf.to_dict() == LABEL_DOC
    again = parse_labels(json.loads(lf.to_json()), Path("x.json"))
    assert again == lf
    assert lf.to_json().endswith("}\n")


def test_schema_1_labels_load_through_the_mapping_and_are_written_as_schema_2() -> None:
    classes = ["plain-ground", "padlock-tile", "red-tile", "dark-terrain", "object", "other"]
    doc = {**LABEL_DOC, "schema": 1, "cells": [
        {"u": i, "v": 0, "class": c} for i, c in enumerate(classes)
    ]}  # fmt: skip
    lf = parse_labels(doc, Path("x.json"))
    assert [(c.terrain, c.flags, c.ignore) for c in lf.cells] == [
        ("ground", (), False), ("unknown", ("locked",), False), ("unknown", ("blocked",), False),
        ("unknown", (), False), ("unknown", (), True), ("unknown", (), False),
    ]  # fmt: skip
    assert [c.cls for c in lf.cells] == classes  # the cells-1 view is kept for evaluation
    out = lf.to_dict()
    assert out["schema"] == 2 and out["cells"][1] == {
        "u": 1, "v": 0, "terrain": "unknown", "flags": ["locked"],
    }  # fmt: skip
    assert out["cells"][4]["ignore"] is True and "ignore" not in out["cells"][0]
    again = parse_labels(json.loads(lf.to_json()), Path("x.json"))
    assert [c.tile for c in again.cells] == [c.tile for c in lf.cells]
    assert [c.cls for c in again.cells] == [*classes[:3], "other", "object", "other"]
    with pytest.raises(ValueError, match="unknown class"):
        parse_labels({**doc, "cells": [{"u": 0, "v": 0, "class": "swamp"}]}, Path("x.json"))


@pytest.mark.parametrize(
    "cell, message",
    [
        ({"u": 0, "v": 0, "terrain": "swamp", "flags": []}, "unknown terrain"),
        ({"u": 0, "v": 0, "terrain": "ground", "flags": ["haunted"]}, "unknown flag"),
        ({"u": 0, "v": 0, "terrain": "ground", "flags": ["locked", "locked"]}, "twice"),
        ({"u": 0, "v": 0, "terrain": "ground", "flags": [], "ignore": 1}, "ignore must be"),
        ({"u": 0, "v": 0, "terrain": "ground"}, "terrain and flags"),
        ({"u": 0, "v": 0, "terrain": "ground", "flags": [], "class": "object"}, "unknown keys"),
    ],
)
def test_schema_2_labels_refuse_bad_cells(cell: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_labels({**LABEL_DOC, "cells": [cell]}, Path("x.json"))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(kind="nope"),
        lambda d: d["cells"].append({"u": 1, "v": 2, "terrain": "water", "flags": []}),  # twice
        lambda d: d["cells"].append({"u": 9, "v": 9, "terrain": "swamp", "flags": []}),
        lambda d: d.pop("frame_id"),
        lambda d: d.update(cells=[{"u": 1}]),
    ],
)
def test_parse_labels_refuses_bad_documents(mutate: object) -> None:
    doc = json.loads(json.dumps(LABEL_DOC))
    mutate(doc)  # type: ignore[operator]
    with pytest.raises(ValueError):
        parse_labels(doc, Path("x.json"))


def _fitted() -> tuple[CellModel, FloatArray, list[str]]:
    img, frame = render(layout(1), 1)
    cells = candidate_cells(frame, SYNTH_CELLS)
    feats = cell_features(img, frame, cells, SYNTH_CELLS)
    model = fit_cell_model(feats, [layout(1)[c] for c in cells], SYNTH_CELLS)
    return model, feats, [layout(1)[c] for c in cells]


def test_class_scores_agree_with_score_and_decide() -> None:
    model, feats, _ = _fitted()
    cfg = SYNTH_CELLS
    full = class_scores(model, feats, cfg.temperature)
    best = score(model, feats, cfg.temperature)
    assert full.posterior.shape == full.distance.shape == (len(feats), len(CLASSES))
    assert np.allclose(full.posterior.sum(axis=1), 1.0)
    idx = np.arange(len(feats))
    assert np.allclose(full.posterior[idx, best.best], best.confidence)
    assert np.allclose(full.distance[idx, best.best], best.distance)
    decisions = decide(model, feats, cfg)
    assert [d[1] for d in decisions] == [model.class_names[k] for k in best.best]


def test_decide_labelled_matches_predict_labelled(tmp_path: Path) -> None:
    model, feats, labels = _fitted()
    cells = candidate_cells(render(layout(1), 1)[1], SYNTH_CELLS)
    lf = LabelFile(
        path=tmp_path / "l.json",
        frame_id="s",
        image="i.png",
        content_hash="h",
        profile="p.json",
        calibration_frame_id="s",
        split="test",
        labeller="",
        review="",
        date="",
        cells=tuple(
            parse_labels(
                {
                    **LABEL_DOC,
                    "schema": 1,
                    "cells": [
                        {"u": u, "v": v, "class": c}
                        for (u, v), c in zip(cells, labels, strict=True)
                    ],
                },
                tmp_path / "l.json",
            ).cells
        ),
    )
    data = [LabelledFeatures(lf, feats)]
    rich = decide_labelled(data, model, SYNTH_CELLS)
    plain = predict_labelled(data, model, SYNTH_CELLS)
    assert [(r.label_file, r.cell, r.label) for r in rich] == plain
    assert all(0.0 <= r.confidence <= 1.0 and r.distance >= 0.0 for r in rich)


def test_render_cell_crop_is_upright_and_sized() -> None:
    img, frame = render(layout(2), 2)
    u, v = candidate_cells(frame, SYNTH_CELLS)[40]
    crop = render_cell_crop(img, frame, u, v, pad=0.5, size=64)
    assert crop.dtype == np.uint8 and crop.ndim == 3
    assert max(crop.shape[:2]) == 64
    wide = render_cell_crop(img, frame, u, v, pad=2.0, size=64)
    assert max(wide.shape[:2]) == 64


def test_render_cell_crop_refuses_a_cell_outside_the_frame() -> None:
    img, frame = render(layout(2), 2)
    with pytest.raises(ValueError, match="not inside"):
        render_cell_crop(img, frame, 500, 500)


def test_encode_png_round_trips_and_resize() -> None:
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (20, 30, 3), dtype=np.uint8)
    decoded = cv2.imdecode(np.frombuffer(filters.encode_png(img), np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert np.array_equal(decoded[:, :, ::-1], img)
    assert filters.resize_rgb(img, 15, 10).shape == (10, 15, 3)
    assert filters.resize_rgb(img, 60, 40).shape == (40, 60, 3)


def test_board_map_to_json_matches_save(tmp_path: Path) -> None:
    frames = [SourceFrame("f", "f.png", "sha256:1", None, False)]
    board = merge_board_map("p.json", frames, {}, {})
    path = tmp_path / "m.json"
    board.save(path)
    assert path.read_text(encoding="utf-8") == board.to_json()
    assert BoardMap.load(path) == BoardMap.from_dict(json.loads(board.to_json()))


def test_frame_evidence_agrees() -> None:
    red, blank = tile_of_class("red-tile"), Tile()
    assert FrameEvidence("f", red, "red-tile", 0.9).agrees
    assert not FrameEvidence("f", red, "object", 0.9).agrees
    assert FrameEvidence("f", blank, "unknown", 0.5).agrees
    assert FrameEvidence("f", Tile("hill"), "unknown", 0.5).agrees  # no class for a hill
    assert not FrameEvidence("f", Tile("hill"), "plain-ground", 0.5).agrees
    assert not FrameEvidence("f", Tile("water"), "red-tile", 0.5).agrees
    assert not FrameEvidence("f", red, "unknown", 0.5).agrees  # the classifier has a class
    assert not FrameEvidence("f", None, "unknown", 0.5).agrees


# -- hill labels --------------------------------------------------------------------------


def _hill_doc(*cells: dict[str, object]) -> dict[str, object]:
    return {**LABEL_DOC, "cells": list(cells)}


def test_labels_accept_hill_with_an_optional_slope() -> None:
    doc = _hill_doc(
        {"u": 1, "v": 1, "terrain": "hill", "slope": "u+", "flags": []},
        {"u": 2, "v": 1, "terrain": "hill", "flags": ["blocked"]},
        {"u": 3, "v": 1, "terrain": "ground", "flags": []},
    )
    lf = parse_labels(doc, Path("x.json"))
    assert [c.slope for c in lf.cells] == ["u+", None, None]
    assert lf.to_dict() == doc  # a slope is written only where there is one
    assert "hill" in LABEL_CLASSES and SLOPES == ("unknown", "u+", "u-", "v+", "v-")
    assert (
        parse_labels(
            {**doc, "cells": [{"u": 1, "v": 1, "terrain": "hill", "slope": None, "flags": []}]},
            Path("x"),
        )
        .cells[0]
        .slope
        is None
    )


@pytest.mark.parametrize(
    "cell",
    [
        {"u": 1, "v": 1, "terrain": "ground", "flags": [], "slope": "u+"},
        {"u": 1, "v": 1, "terrain": "hill", "flags": [], "slope": "up"},
        {"u": 1, "v": 1, "terrain": "unknown", "flags": [], "slope": "unknown"},
    ],
)
def test_labels_refuse_a_bad_slope(cell: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="slope"):
        parse_labels(_hill_doc(cell), Path("x.json"))


def test_evaluation_leaves_hill_unscored() -> None:
    ev = evaluate([("hill", "unknown"), ("hill", "plain-ground"), ("plain-ground", "plain-ground")])
    out = ev.to_dict()["per_class"]["hill"]
    assert out["n"] == 2 and out["precision"] is None and out["recall"] is None


def _merge(
    slopes: dict[str, dict[tuple[int, int], str]], existing: BoardMap | None = None
) -> BoardMap:
    frames = [SourceFrame(f, f"{f}.png", "sha256:1", f"{f}.json", False) for f in ("a", "b")]
    labels = {f: {(1, 1): Tile("hill")} for f in ("a", "b")}
    return merge_board_map("p.json", frames, labels, {}, existing, slopes)


def test_merge_carries_a_labelled_slope_into_the_hill_attribute() -> None:
    rec = _merge({"a": {(1, 1): "v-"}, "b": {(1, 1): "v-"}}).get(1, 1)
    assert rec is not None and rec.terrain == "hill"
    assert rec.hill is not None and rec.hill.slope == "v-" and rec.hill_source == "human"
    assert rec.terrain_source == "human"


def test_merge_slope_disagreement_or_absence_is_unknown() -> None:
    differ = _merge({"a": {(1, 1): "v-"}, "b": {(1, 1): "u+"}}).get(1, 1)
    none = _merge({}).get(1, 1)
    assert differ is not None and differ.hill is not None and differ.hill.slope == "unknown"
    assert none is not None and none.hill is not None and none.hill.slope == "unknown"
    BoardMap.from_dict(_merge({}).to_dict())  # a valid document


def test_merge_keeps_an_existing_slope_and_fills_an_unknown_one() -> None:
    first = _merge({}).edit(1, 1, slope="u-")
    kept = _merge({"a": {(1, 1): "v+"}}, first).get(1, 1)
    assert kept is not None and kept.hill is not None and kept.hill.slope == "u-"
    unknown = _merge({}).get(1, 1)
    assert unknown is not None
    filled = _merge({"a": {(1, 1): "v+"}}, BoardMap("p.json", (), (unknown,))).get(1, 1)
    assert filled is not None and filled.hill is not None and filled.hill.slope == "v+"
    validated = BoardMap("p.json", (), (replace(unknown, validated=True),))
    held = _merge({"a": {(1, 1): "v+"}}, validated).get(1, 1)
    assert held is not None and held.hill is not None and held.hill.slope == "unknown"
