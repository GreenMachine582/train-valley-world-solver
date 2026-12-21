"""Cell label files, and measuring the cell classifier against them (EXP-007).

A label file (JSON, ``kind: tvw-cell-labels``, schema 1) holds the labels of one frame::

    {"kind": "tvw-cell-labels", "schema": 1,
     "frame_id": "zoom-ladder-009",
     "image": "experiments/evidence/exp-007/zoom-ladder-009.png",
     "content_hash": "sha256:...",
     "calibration": {"profile": "experiments/evidence/exp-007/calibration-session.json",
                     "frame_id": "zoom-ladder-009"},
     "split": "train" | "test",
     "labeller": "...", "review": "...", "date": "2026-12-20",
     "cells": [{"u": 3, "v": 12, "class": "plain-ground"}, ...]}

(u, v) are board coordinates of the named calibration profile. ``class`` is one of `CLASSES`
or ``other``: a cell that shows something outside the class set, which the classifier should
report as unknown. ``hill`` (user-reported, docs/cell-classes.md) is likewise ignored by the
classifier and may carry an optional ``"slope"`` (`SLOPES`: the board direction it rises towards;
only on a hill). Paths are relative to a root folder (the repository root).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from tvw_solver.perception import filters
from tvw_solver.perception.calibration import BoardCalibration, FrameCalibration
from tvw_solver.perception.cells import (
    CLASSES,
    UNKNOWN,
    CellClassifierConfig,
    CellModel,
    cell_features,
    decide,
    fit_cell_model,
)

OTHER = "other"
HILL = "hill"  # user-reported (docs/cell-classes.md); the classifier never predicts it
SLOPES: tuple[str, ...] = ("unknown", "u+", "u-", "v+", "v-")
LABEL_CLASSES: tuple[str, ...] = (*CLASSES, HILL, OTHER)
NOT_DETECTED: tuple[str, ...] = (HILL, OTHER)  # labels the classifier should leave unknown


@dataclass(frozen=True)
class CellLabel:
    u: int
    v: int
    cls: str
    slope: str | None = None  # a hill's slope: the board direction it rises towards


@dataclass(frozen=True)
class LabelFile:
    path: Path
    frame_id: str
    image: str
    content_hash: str
    profile: str
    calibration_frame_id: str
    split: str
    labeller: str
    review: str
    date: str
    cells: tuple[CellLabel, ...]

    def to_dict(self) -> dict[str, Any]:
        """The ``tvw-cell-labels`` document, keys in the order the committed files use."""
        return {
            "kind": "tvw-cell-labels",
            "schema": 1,
            "frame_id": self.frame_id,
            "image": self.image,
            "content_hash": self.content_hash,
            "calibration": {"profile": self.profile, "frame_id": self.calibration_frame_id},
            "split": self.split,
            "labeller": self.labeller,
            "review": self.review,
            "date": self.date,
            "cells": [_cell_dict(c) for c in self.cells],
        }

    def to_json(self) -> str:
        """The file text: `to_dict` as indented JSON with a final newline."""
        return json.dumps(self.to_dict(), indent=1) + "\n"


def _cell_dict(c: CellLabel) -> dict[str, Any]:
    d: dict[str, Any] = {"u": c.u, "v": c.v, "class": c.cls}
    if c.slope is not None:
        d["slope"] = c.slope
    return d


def load_labels(path: Path) -> LabelFile:
    """Read and check a label file. Raises ``ValueError`` on a bad document."""
    return parse_labels(json.loads(path.read_text(encoding="utf-8")), path)


def parse_labels(d: Any, path: Path) -> LabelFile:
    """Check a parsed label document and build it (``path`` is only for messages and the
    result's ``path``). Raises ``ValueError`` on a bad document."""
    if not isinstance(d, dict) or d.get("kind") != "tvw-cell-labels" or d.get("schema") != 1:
        raise ValueError(f"{path}: not a tvw-cell-labels schema 1 document")
    try:
        return _build_labels(d, path)
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{path}: malformed label document ({exc!r})") from exc


def _build_labels(d: dict[str, Any], path: Path) -> LabelFile:
    cells = []
    seen: set[tuple[int, int]] = set()
    for c in d["cells"]:
        cls = str(c["class"])
        if cls not in LABEL_CLASSES:
            raise ValueError(f"{path}: unknown class {cls!r}")
        key = (int(c["u"]), int(c["v"]))
        if key in seen:
            raise ValueError(f"{path}: cell {key} labelled twice")
        seen.add(key)
        slope = c.get("slope")
        if slope is not None:
            if cls != HILL:
                raise ValueError(f"{path}: cell {key} has a slope but is not a hill")
            if slope not in SLOPES:
                raise ValueError(f"{path}: unknown slope {slope!r} (expected one of {SLOPES})")
        cells.append(CellLabel(key[0], key[1], cls, slope))
    cal = d["calibration"]
    return LabelFile(
        path=path,
        frame_id=str(d["frame_id"]),
        image=str(d["image"]),
        content_hash=str(d["content_hash"]),
        profile=str(cal["profile"]),
        calibration_frame_id=str(cal["frame_id"]),
        split=str(d["split"]),
        labeller=str(d.get("labeller", "")),
        review=str(d.get("review", "")),
        date=str(d.get("date", "")),
        cells=tuple(cells),
    )


def load_frame(labels: LabelFile, root: Path) -> tuple[filters.RgbArray, FrameCalibration]:
    """The labelled image and its frame calibration; refuses a changed image."""
    image = filters.load_rgb(root / labels.image)
    digest = filters.content_hash(image)
    if digest != labels.content_hash:
        raise ValueError(f"{labels.image}: content hash {digest} is not the labelled frame's")
    cal = BoardCalibration.load(root / labels.profile)
    if labels.calibration_frame_id not in cal.frames:
        raise ValueError(f"{labels.profile}: no frame {labels.calibration_frame_id!r}")
    return image, cal.frames[labels.calibration_frame_id]


@dataclass(frozen=True)
class LabelledFeatures:
    label_file: LabelFile
    features: Any  # (n, len(FEATURES)) float array, rows in label order


def labelled_features(
    files: Sequence[LabelFile], root: Path, config: CellClassifierConfig | None = None
) -> list[LabelledFeatures]:
    out = []
    for lf in files:
        image, frame = load_frame(lf, root)
        feats = cell_features(image, frame, [(c.u, c.v) for c in lf.cells], config)
        out.append(LabelledFeatures(lf, feats))
    return out


def fit_from_labels(
    files: Sequence[LabelFile], root: Path, config: CellClassifierConfig | None = None
) -> CellModel:
    """Fit a model on every labelled cell of the given files (``other`` cells are ignored)."""
    data = labelled_features(files, root, config)
    feats = np.concatenate([d.features for d in data], axis=0)
    labels = [c.cls for d in data for c in d.label_file.cells]
    trained_on = tuple(
        {
            "labels": d.label_file.path.as_posix()
            if not d.label_file.path.is_absolute()
            else d.label_file.path.name,
            "frame_id": d.label_file.frame_id,
            "content_hash": d.label_file.content_hash,
            "cells": len(d.label_file.cells),
        }
        for d in data
    )
    return fit_cell_model(feats, labels, config, trained_on)


@dataclass(frozen=True)
class Evaluation:
    """Counts of (true label, predicted label) pairs, and the measures derived from them.

    A true ``other`` cell is right when predicted unknown. Unknown predictions count against
    recall (a miss) and are left out of precision (no claim was made).
    """

    confusion: dict[str, dict[str, int]]

    @property
    def total(self) -> int:
        return sum(sum(r.values()) for r in self.confusion.values())

    def count(self, true: str, predicted: str) -> int:
        return self.confusion.get(true, {}).get(predicted, 0)

    def recall(self, cls: str) -> float | None:
        n = sum(self.confusion.get(cls, {}).values())
        return None if n == 0 else self.count(cls, cls) / n

    def precision(self, cls: str) -> float | None:
        n = sum(r.get(cls, 0) for r in self.confusion.values())
        return None if n == 0 else self.count(cls, cls) / n

    def unknown_rate(self, cls: str | None = None) -> float | None:
        rows = [self.confusion.get(cls, {})] if cls else list(self.confusion.values())
        n = sum(sum(r.values()) for r in rows)
        return None if n == 0 else sum(r.get(UNKNOWN, 0) for r in rows) / n

    def accuracy(self) -> float | None:
        """Share of cells of a known class labelled with that class (unknown is wrong)."""
        known = [c for c in CLASSES if c in self.confusion]
        n = sum(sum(self.confusion[c].values()) for c in known)
        return None if n == 0 else sum(self.count(c, c) for c in known) / n

    def wrong_rate(self) -> float | None:
        """Share of cells of a known class given a different known class: a confident error."""
        known = [c for c in CLASSES if c in self.confusion]
        n = sum(sum(self.confusion[c].values()) for c in known)
        wrong = sum(self.count(c, p) for c in known for p in CLASSES if p != c)
        return None if n == 0 else wrong / n

    def to_dict(self) -> dict[str, Any]:
        classes = [c for c in LABEL_CLASSES if c in self.confusion]

        def r(x: float | None) -> float | None:
            return None if x is None else round(x, 4)

        return {
            "cells": self.total,
            "accuracy": r(self.accuracy()),
            "wrong_rate": r(self.wrong_rate()),
            "unknown_rate": r(self.unknown_rate()),
            "per_class": {
                c: {
                    "n": sum(self.confusion[c].values()),
                    "precision": r(self.precision(c)) if c not in NOT_DETECTED else None,
                    "recall": r(self.recall(c)) if c not in NOT_DETECTED else None,
                    "unknown_rate": r(self.unknown_rate(c)),
                }
                for c in classes
            },
            "confusion": {c: dict(sorted(self.confusion[c].items())) for c in classes},
        }


def evaluate(pairs: Iterable[tuple[str, str]]) -> Evaluation:
    confusion: dict[str, dict[str, int]] = {}
    for true, pred in pairs:
        row = confusion.setdefault(true, {})
        row[pred] = row.get(pred, 0) + 1
    return Evaluation(confusion)


@dataclass(frozen=True)
class LabelledDecision:
    """The classifier's decision for one labelled cell."""

    label_file: LabelFile
    cell: CellLabel
    label: str  # a class, or ``unknown``
    best_class: str
    confidence: float
    distance: float


def decide_labelled(
    data: Sequence[LabelledFeatures], model: CellModel, config: CellClassifierConfig | None = None
) -> list[LabelledDecision]:
    """The decision (label, best class, confidence, distance) for every labelled cell."""
    out = []
    for d in data:
        for cell, dec in zip(d.label_file.cells, decide(model, d.features, config), strict=True):
            out.append(LabelledDecision(d.label_file, cell, dec[0], dec[1], dec[2], dec[3]))
    return out


def predict_labelled(
    data: Sequence[LabelledFeatures], model: CellModel, config: CellClassifierConfig | None = None
) -> list[tuple[LabelFile, CellLabel, str]]:
    """(label file, labelled cell, predicted label) for every labelled cell."""
    return [(d.label_file, d.cell, d.label) for d in decide_labelled(data, model, config)]
