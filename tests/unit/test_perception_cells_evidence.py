"""Cell classification on the EXP-007 labelled frames (experiments/evidence/exp-007/labels).

The labels are agent-labelled and need user review. The split is by frame: the packaged model was
fitted on the train files and the thresholds chosen by leave-one-frame-out on them; the test
files were measured once, and the numbers here are EXP-007's, with a small tolerance. A change
that makes them worse, or that makes the classifier guess where it used to say unknown, fails.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest

from tvw_solver.perception.cell_labels import (
    Evaluation,
    LabelFile,
    evaluate,
    fit_from_labels,
    labelled_features,
    load_labels,
    predict_labelled,
)
from tvw_solver.perception.cells import UNKNOWN, CellClassifierConfig, decide, default_model

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "experiments" / "evidence" / "exp-007" / "labels"
TRAIN = ("pan-001", "pan-mid-004", "zoom-ladder-005", "zoom-ladder-013")
TEST = ("pan-mid-003", "pan-mid-009", "zoom-ladder-009", "zoom-ladder-020")
TOL = 0.02

pytestmark = pytest.mark.skipif(
    not all((LABELS / f"{n}.json").is_file() for n in TRAIN + TEST),
    reason="EXP-007 labels not present",
)


@cache
def _files(names: tuple[str, ...]) -> tuple[LabelFile, ...]:
    return tuple(load_labels(LABELS / f"{n}.json") for n in names)


@cache
def _test_eval() -> Evaluation:
    data = labelled_features(_files(TEST), ROOT)
    return evaluate((c.cls, p) for _, c, p in predict_labelled(data, default_model()))


def test_splits_are_by_frame() -> None:
    assert {f.split for f in _files(TRAIN)} == {"train"}
    assert {f.split for f in _files(TEST)} == {"test"}
    assert not {f.content_hash for f in _files(TRAIN)} & {f.content_hash for f in _files(TEST)}


def test_packaged_model_is_the_train_fit() -> None:
    """The shipped model refits from the train labels with the default config (to 1e-3, so a
    different OpenCV build or platform still passes)."""
    shipped = default_model()
    refit = fit_from_labels(
        [load_labels(LABELS / f"{n}.json") for n in sorted(TRAIN)],
        ROOT,
    )
    assert refit.class_names == shipped.class_names
    for a, b in zip(refit.classes, shipped.classes, strict=True):
        assert a.count == b.count
        assert a.mean == pytest.approx(b.mean, abs=1e-3)
        assert a.std == pytest.approx(b.std, abs=1e-3)
    assert {t["frame_id"] for t in shipped.trained_on} == set(TRAIN)


def test_held_out_measures_hold() -> None:
    e = _test_eval()
    assert e.total == 1280
    accuracy, wrong = e.accuracy(), e.wrong_rate()
    assert accuracy is not None and accuracy >= 0.8949 - TOL
    assert wrong is not None and wrong <= 0.0424 + TOL
    floors = {
        "plain-ground": (0.9944, 0.9966),
        "padlock-tile": (0.9551, 0.9189),
        "red-tile": (0.6316, 0.75),
        "dark-terrain": (0.2308, 0.20),
        "object": (0.4167, 1.0),
    }
    for cls, (recall, precision) in floors.items():
        r, p = e.recall(cls), e.precision(cls)
        assert r is not None and r >= recall - TOL, (cls, r)
        # A class with few predictions moves a lot per cell: allow one more cell's worth.
        assert p is not None and p >= precision - TOL - 0.05, (cls, p)


def test_unknowns_stay_unknown() -> None:
    """The classifier keeps saying unknown where it is unsure: the share of unknowns does not
    fall (a fall would mean guesses), and every unknown follows the thresholds."""
    e = _test_eval()
    rate = e.unknown_rate()
    assert rate is not None and rate >= 0.0633 - TOL
    other = e.unknown_rate("other")
    assert other is not None and other >= 0.2 - 1e-9
    cfg = CellClassifierConfig()
    data = labelled_features(_files(TEST), ROOT)
    for d in data:
        for label, _best, conf, dist, reason in decide(default_model(), d.features, cfg):
            assert (label == UNKNOWN) == (conf < cfg.min_confidence or dist > cfg.max_distance)
            assert (reason is None) == (label != UNKNOWN)
