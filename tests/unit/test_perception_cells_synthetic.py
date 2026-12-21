"""Cell classification on synthetic boards (cell_synth): geometry, features, fitting, decisions,
label files and the measures, with known answers."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest
from cell_synth import SYNTH_CELLS, layout, render

from tvw_solver.perception.cell_labels import evaluate, load_labels
from tvw_solver.perception.cells import (
    CLASSES,
    FEATURES,
    UNKNOWN,
    CellClassifierConfig,
    CellModel,
    candidate_cells,
    cell_features,
    cell_patches,
    classify_cells,
    decide,
    default_model,
    fit_cell_model,
)


def _fit(seed: int) -> CellModel:
    cells = layout(seed)
    img, frame = render(cells, seed)
    todo = candidate_cells(frame, SYNTH_CELLS)
    feats = cell_features(img, frame, todo, SYNTH_CELLS)
    return fit_cell_model(feats, [cells[c] for c in todo], SYNTH_CELLS)


def test_candidate_cells_lie_inside_the_margins() -> None:
    img, frame = render(layout(0), 0)
    cfg = replace(SYNTH_CELLS, margin_left=60, margin_top=40)
    todo = candidate_cells(frame, cfg)
    assert len(todo) > 50
    for u, v in todo:
        for x, y in frame.board_cell_polygon(u, v):
            assert 60 <= x <= frame.width - 8 and 40 <= y <= frame.height - 8
    # A cell straddling the left margin is left out.
    assert len(candidate_cells(frame, SYNTH_CELLS)) > len(todo)


def test_cell_patch_samples_the_cell_interior() -> None:
    """A cell painted red between two black neighbours reads back all red: no bleed."""
    cells = layout(1)
    img, frame = render(cells, 1)
    # Paint a known cell red and its neighbours dark: the patch must be all red (no bleed).
    target = (2, -1)
    img2 = img.copy()
    for (u, v), colour in (((2, -1), (250, 0, 0)), ((1, -1), (0, 0, 0)), ((3, -1), (0, 0, 0))):
        poly = np.round(np.asarray(frame.board_cell_polygon(u, v))).astype(np.int32)
        cv2.fillPoly(img2, [poly], colour)
    patch = cell_patches(img2, frame.board_to_screen_matrix, [target], SYNTH_CELLS)[0]
    assert patch.shape == (16, 16, 3)
    assert patch[..., 0].min() > 0.9 and patch[..., 1:].max() < 0.1


def test_fitted_model_classifies_a_new_board() -> None:
    model = _fit(seed=0)
    assert model.class_names == CLASSES
    cells = layout(seed=7)
    img, frame = render(cells, seed=7)
    result = classify_cells(img, frame, model, SYNTH_CELLS)
    assert len(result.observations) > 50
    right = sum(o.label == cells[(o.u, o.v)] for o in result.observations)
    assert right / len(result.observations) >= 0.95
    wrong = sum(o.label not in (UNKNOWN, cells[(o.u, o.v)]) for o in result.observations)
    assert wrong / len(result.observations) <= 0.02
    o = result.observations[0]
    assert len(o.polygon) == 4 and len(o.features) == len(FEATURES)
    assert result.provenance.model_id == model.model_id
    assert result.provenance.content_hash == frame.content_hash
    assert sum(result.counts.values()) == len(result.observations)


def test_a_look_outside_the_classes_is_unknown() -> None:
    model = _fit(seed=0)
    cells = {k: ("yellow" if (k[0] + k[1]) % 3 == 0 else c) for k, c in layout(seed=3).items()}
    img, frame = render(cells, seed=3)
    result = classify_cells(img, frame, model, SYNTH_CELLS)
    yellow = [o for o in result.observations if cells[(o.u, o.v)] == "yellow"]
    assert len(yellow) > 20
    assert all(o.label == UNKNOWN for o in yellow)
    assert all(o.unknown_reason == "far-from-classes" for o in yellow)
    assert all(o.best_class in CLASSES for o in yellow)


def test_unknown_follows_the_thresholds() -> None:
    model = _fit(seed=0)
    cells = layout(seed=5)
    img, frame = render(cells, seed=5)
    feats = cell_features(img, frame, candidate_cells(frame, SYNTH_CELLS), SYNTH_CELLS)
    strict = replace(SYNTH_CELLS, min_confidence=1.01)
    assert {d[0] for d in decide(model, feats, strict)} == {UNKNOWN}
    assert {d[4] for d in decide(model, feats, strict)} <= {"low-confidence", "far-from-classes"}
    far = replace(SYNTH_CELLS, max_distance=-1.0)
    assert {d[4] for d in decide(model, feats, far)} == {"far-from-classes"}
    for label, best, conf, dist, reason in decide(model, feats, SYNTH_CELLS):
        unknown = conf < SYNTH_CELLS.min_confidence or dist > SYNTH_CELLS.max_distance
        assert (label == UNKNOWN) == unknown
        assert label in (UNKNOWN, best) and (reason is None) == (not unknown)


def test_classify_refuses_a_different_image() -> None:
    img, frame = render(layout(0), 0)
    other = img.copy()
    other[0, 0] ^= 1
    with pytest.raises(ValueError, match="content hash"):
        classify_cells(other, frame, _fit(0), SYNTH_CELLS)


def test_model_round_trip_and_id(tmp_path: Path) -> None:
    model = _fit(0)
    path = tmp_path / "m.json"
    model.save(path)
    again = CellModel.load(path)
    assert again.model_id == model.model_id
    assert again.classes == model.classes
    bad = model.to_dict() | {"features": ["l_mean"]}
    with pytest.raises(ValueError, match="features"):
        CellModel.from_dict(bad)


def test_std_floor_is_applied() -> None:
    feats = np.zeros((4, len(FEATURES)))
    model = fit_cell_model(feats, ["red-tile"] * 4, CellClassifierConfig())
    assert model.classes[0].std == CellClassifierConfig().std_floor
    with pytest.raises(ValueError, match="no labelled cells"):
        fit_cell_model(feats, ["other"] * 4)


def test_config_refuses_unknown_keys_and_bad_floor() -> None:
    with pytest.raises(ValueError, match="unknown cell classifier config keys"):
        CellClassifierConfig.from_dict({"min_confidence": 0.5, "typo": 1})
    with pytest.raises(ValueError, match="std_floor"):
        CellClassifierConfig.from_dict({"std_floor": [1.0]})
    cfg = CellClassifierConfig.from_dict(CellClassifierConfig().to_dict())
    assert cfg == CellClassifierConfig()


def test_packaged_model_loads() -> None:
    model = default_model()
    assert model.class_names == CLASSES
    assert model.trained_on and all(t["frame_id"] for t in model.trained_on)


def test_evaluation_measures() -> None:
    e = evaluate(
        [
            ("plain-ground", "plain-ground"),
            ("plain-ground", "plain-ground"),
            ("plain-ground", UNKNOWN),
            ("object", "plain-ground"),
            ("object", "object"),
            ("other", UNKNOWN),
            ("other", "object"),
        ]
    )
    assert e.recall("plain-ground") == pytest.approx(2 / 3)
    assert e.precision("plain-ground") == pytest.approx(2 / 3)
    assert e.precision("object") == pytest.approx(1 / 2)
    assert e.accuracy() == pytest.approx(3 / 5)
    assert e.wrong_rate() == pytest.approx(1 / 5)
    assert e.unknown_rate("other") == pytest.approx(1 / 2)
    assert e.recall("red-tile") is None
    d = e.to_dict()
    assert d["per_class"]["other"]["recall"] is None
    assert d["confusion"]["object"] == {"object": 1, "plain-ground": 1}


def _label_doc(**over: object) -> dict[str, object]:
    doc: dict[str, object] = {
        "kind": "tvw-cell-labels",
        "schema": 1,
        "frame_id": "f",
        "image": "f.png",
        "content_hash": "sha256:0",
        "calibration": {"profile": "p.json", "frame_id": "f"},
        "split": "test",
        "cells": [{"u": 0, "v": 0, "class": "object"}, {"u": 1, "v": 0, "class": "other"}],
    }
    doc.update(over)
    return doc


def test_label_files_are_checked(tmp_path: Path) -> None:
    p = tmp_path / "l.json"
    p.write_text(json.dumps(_label_doc()), encoding="utf-8")
    lf = load_labels(p)
    assert [c.cls for c in lf.cells] == ["object", "other"] and lf.split == "test"
    for bad, match in (
        (_label_doc(kind="x"), "not a tvw-cell-labels"),
        (_label_doc(cells=[{"u": 0, "v": 0, "class": "station"}]), "unknown class"),
        (_label_doc(cells=[{"u": 0, "v": 0, "class": "object"}] * 2), "labelled twice"),
    ):
        p.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            load_labels(p)


def test_sampling_more_rows_than_remap_takes_is_chunked() -> None:
    """A zoomed-out frame stacks thousands of patches: past OpenCV's remap row limit the maps
    are sampled in chunks, with the same result as one call would give."""
    from tvw_solver.perception.filters import sample_at

    img = np.arange(4 * 5 * 3, dtype=np.uint8).reshape(4, 5, 3)
    rows = 70000
    ys = (np.arange(rows) % 4).astype(np.float32)[:, None].repeat(2, axis=1)
    xs = np.tile(np.array([[0.0, 4.0]], np.float32), (rows, 1))
    out = sample_at(img, xs, ys)
    assert out.shape == (rows, 2, 3)
    np.testing.assert_allclose(out[5, 1], img[1, 4] / 255.0, atol=1e-6)
    np.testing.assert_allclose(out[-1, 0], img[(rows - 1) % 4, 0] / 255.0, atol=1e-6)
