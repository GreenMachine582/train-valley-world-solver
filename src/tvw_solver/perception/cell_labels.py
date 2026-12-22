"""Cell label files, and measuring the cell classifier against them (EXP-007).

Scope is map tiles: buildings, labels and icons are not labelled, only hidden cells are marked.
A label file (JSON, ``kind: tvw-cell-labels``, schema 2) holds the labels of one frame::

    {"kind": "tvw-cell-labels", "schema": 2,
     "frame_id": "zoom-ladder-009",
     "image": "experiments/evidence/exp-007/zoom-ladder-009.png",
     "content_hash": "sha256:...",
     "calibration": {"profile": "experiments/evidence/exp-007/calibration-session.json",
                     "frame_id": "zoom-ladder-009"},
     "split": "train" | "test",
     "labeller": "...", "review": "...", "date": "2026-12-20",
     "cells": [{"u": 3, "v": 12, "terrain": "ground", "flags": []},
               {"u": 4, "v": 12, "terrain": "hill", "slope": "u+", "flags": ["blocked"]},
               {"u": 5, "v": 12, "terrain": "unknown", "flags": ["locked"]},
               {"u": 6, "v": 12, "terrain": "unknown", "flags": [], "ignore": true}, ...]}

(u, v) are board coordinates of the named calibration profile. Per cell, three axes
(docs/cell-classes.md; the game meanings there are user-reported and unverified):

* ``terrain``: one of `TERRAINS` (``unknown`` when it cannot be seen);
* ``flags``: a subset of `FLAGS`: ``locked`` (greyed or padlocked until bought) and ``blocked``
  (red tint, not buildable). A flagged cell whose terrain is not visible keeps ``unknown``;
* ``ignore``: true for a cell hidden by a building or an icon. It is a flag beside the terrain,
  not a terrain value, so a hidden cell can still carry a terrain or flag known from elsewhere,
  and the axes are scored and merged one by one. ``ignore`` is omitted when false.

``slope`` (`SLOPES`: the board direction a hill rises towards) goes only on terrain ``hill``.

Schema 1 files (a single ``class`` per cell) still load, through `tile_of_class`: plain-ground to
ground, padlock-tile to locked, red-tile to blocked, dark-terrain and other to unknown terrain
(for review), object to ignore, hill to hill. The loaded cell remembers its schema 1 class
(`CellLabel.appearance`), which keeps the cells-1 per-class evaluation reproducible. Files are
always written as schema 2. Paths are relative to a root folder (the repository root).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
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

KIND = "tvw-cell-labels"
SCHEMA = 2
OTHER = "other"
HILL = "hill"  # user-reported (docs/cell-classes.md); the classifier never predicts it
SLOPES: tuple[str, ...] = ("unknown", "u+", "u-", "v+", "v-")
LABEL_CLASSES: tuple[str, ...] = (*CLASSES, HILL, OTHER)  # the cells-1 view (schema 1 classes)
NOT_DETECTED: tuple[str, ...] = (HILL, OTHER)  # labels the classifier should leave unknown

GROUND = "ground"
CLIFF = "cliff"
WATER = "water"
UNKNOWN_TERRAIN = "unknown"
TERRAINS: tuple[str, ...] = (GROUND, HILL, CLIFF, WATER, UNKNOWN_TERRAIN)
LOCKED = "locked"
BLOCKED = "blocked"
FLAGS: tuple[str, ...] = (LOCKED, BLOCKED)


@dataclass(frozen=True)
class Tile:
    """What a label or a board map says about one cell: terrain, flags (in `FLAGS` order) and
    whether the cell is hidden (``ignore``)."""

    terrain: str = UNKNOWN_TERRAIN
    flags: tuple[str, ...] = ()
    ignore: bool = False

    def __post_init__(self) -> None:
        if self.terrain not in TERRAINS:
            raise ValueError(f"unknown terrain {self.terrain!r} (expected one of {TERRAINS})")
        bad = [f for f in self.flags if f not in FLAGS]
        if bad:
            raise ValueError(f"unknown flag {bad[0]!r} (expected one of {FLAGS})")
        if len(set(self.flags)) != len(self.flags):
            raise ValueError("a flag is given twice")
        object.__setattr__(self, "flags", tuple(f for f in FLAGS if f in self.flags))

    @property
    def blank(self) -> bool:
        """Nothing is known: unknown terrain, no flag, not hidden."""
        return self.terrain == UNKNOWN_TERRAIN and not self.flags and not self.ignore

    def to_dict(self) -> dict[str, Any]:
        return {"terrain": self.terrain, "flags": list(self.flags), "ignore": self.ignore}

    @classmethod
    def from_dict(cls, d: Any, what: str = "tile") -> Tile:
        """Build from ``{terrain, flags, ignore?}``. Raises ``ValueError`` on anything else."""
        if not isinstance(d, dict) or not {"terrain", "flags"} <= set(d):
            raise ValueError(f"{what}: expected an object with terrain and flags")
        extra = sorted(set(d) - {"terrain", "flags", "ignore"})
        if extra:
            raise ValueError(f"{what}: unknown keys {', '.join(extra)}")
        flags, ignore = d["flags"], d.get("ignore", False)
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            raise ValueError(f"{what}: flags must be a list of strings")
        if not isinstance(ignore, bool):
            raise ValueError(f"{what}: ignore must be true or false")
        if not isinstance(d["terrain"], str):
            raise ValueError(f"{what}: terrain must be a string")
        try:
            return cls(d["terrain"], tuple(flags), ignore)
        except ValueError as exc:
            raise ValueError(f"{what}: {exc}") from exc


# The cells-1 appearance classes on the tile axes (docs/cell-classes.md): the schema 1 mapping for
# labels, and the claim each detector class makes when its output is scored on the axes.
_CLASS_TILES: dict[str, Tile] = {
    "plain-ground": Tile(GROUND),
    "padlock-tile": Tile(UNKNOWN_TERRAIN, (LOCKED,)),
    "red-tile": Tile(UNKNOWN_TERRAIN, (BLOCKED,)),
    "dark-terrain": Tile(UNKNOWN_TERRAIN),
    "object": Tile(UNKNOWN_TERRAIN, (), True),
    HILL: Tile(HILL),
    OTHER: Tile(UNKNOWN_TERRAIN),
    UNKNOWN: Tile(UNKNOWN_TERRAIN),
}


def tile_of_class(cls: str) -> Tile:
    """The tile a schema 1 class (or detector label, or ``unknown``) stands for."""
    try:
        return _CLASS_TILES[cls]
    except KeyError:
        raise ValueError(f"unknown class {cls!r}") from None


def legacy_class(tile: Tile, blank: str = OTHER) -> str:
    """The cells-1 appearance class that shows a tile: object when hidden, padlock-tile when
    locked, red-tile when blocked, plain-ground, hill, else ``blank`` (``other`` for labels,
    ``unknown`` for the board map). The reverse of `tile_of_class` where that is one to one:
    dark-terrain and other both load as a blank tile, so they do not come back."""
    if tile.ignore:
        return "object"
    if LOCKED in tile.flags:
        return "padlock-tile"
    if BLOCKED in tile.flags:
        return "red-tile"
    if tile.terrain == GROUND:
        return "plain-ground"
    if tile.terrain == HILL:
        return HILL
    return blank


def detected_tile(label: str) -> Tile | None:
    """What a detector label claims on the tile axes, None for ``unknown`` (no claim)."""
    return None if label == UNKNOWN else tile_of_class(label)


def undetectable(tile: Tile) -> bool:
    """A tile the classifier has no class for, so it should leave it ``unknown``: hill, cliff,
    water, a ground tile with a flag, both flags, and a blank tile."""
    if tile.blank:
        return True
    return all(detected_tile(c) != tile for c in CLASSES)


@dataclass(frozen=True)
class CellLabel:
    u: int
    v: int
    terrain: str = UNKNOWN_TERRAIN
    slope: str | None = None  # a hill's slope: the board direction it rises towards
    flags: tuple[str, ...] = ()
    ignore: bool = False
    appearance: str | None = field(default=None, compare=False)  # the schema 1 class, if loaded

    @property
    def tile(self) -> Tile:
        return Tile(self.terrain, self.flags, self.ignore)

    @property
    def cls(self) -> str:
        """The cells-1 class this cell is scored as in the per-class evaluation: the schema 1
        class it was loaded from, else `legacy_class`."""
        return self.appearance if self.appearance is not None else legacy_class(self.tile)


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
        """The ``tvw-cell-labels`` schema 2 document, keys in the order the files use."""
        return {
            "kind": KIND,
            "schema": SCHEMA,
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
    d: dict[str, Any] = {"u": c.u, "v": c.v, "terrain": c.terrain}
    if c.slope is not None:
        d["slope"] = c.slope
    d["flags"] = list(c.flags)
    if c.ignore:
        d["ignore"] = True
    return d


def load_labels(path: Path) -> LabelFile:
    """Read and check a label file (schema 1 or 2). Raises ``ValueError`` on a bad document."""
    return parse_labels(json.loads(path.read_text(encoding="utf-8")), path)


def parse_labels(d: Any, path: Path) -> LabelFile:
    """Check a parsed label document and build it (``path`` is only for messages and the
    result's ``path``). Raises ``ValueError`` on a bad document."""
    if not isinstance(d, dict) or d.get("kind") != KIND or d.get("schema") not in (1, 2):
        raise ValueError(f"{path}: not a {KIND} schema 1 or 2 document")
    try:
        return _build_labels(d, path)
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{path}: malformed label document ({exc!r})") from exc


def _check_slope(path: Path, key: tuple[int, int], slope: Any, terrain: str) -> None:
    if slope is None:
        return
    if terrain != HILL:
        raise ValueError(f"{path}: cell {key} has a slope but is not a hill")
    if slope not in SLOPES:
        raise ValueError(f"{path}: unknown slope {slope!r} (expected one of {SLOPES})")


def _build_cell(c: dict[str, Any], schema: int, path: Path) -> CellLabel:
    key = (int(c["u"]), int(c["v"]))
    if schema == 1:
        cls = str(c["class"])
        if cls not in LABEL_CLASSES:
            raise ValueError(f"{path}: unknown class {cls!r}")
        tile = tile_of_class(cls)
        slope = c.get("slope")
        _check_slope(path, key, slope, tile.terrain)
        return CellLabel(key[0], key[1], tile.terrain, slope, tile.flags, tile.ignore, cls)
    extra = sorted(set(c) - {"u", "v", "terrain", "slope", "flags", "ignore"})
    if extra:
        raise ValueError(f"{path}: cell {key} has unknown keys {', '.join(extra)}")
    tile = Tile.from_dict(
        {k: c[k] for k in ("terrain", "flags", "ignore") if k in c}, f"{path}: cell {key}"
    )
    slope = c.get("slope")
    _check_slope(path, key, slope, tile.terrain)
    return CellLabel(key[0], key[1], tile.terrain, slope, tile.flags, tile.ignore)


def _build_labels(d: dict[str, Any], path: Path) -> LabelFile:
    cells = []
    seen: set[tuple[int, int]] = set()
    for c in d["cells"]:
        cell = _build_cell(c, d["schema"], path)
        if (cell.u, cell.v) in seen:
            raise ValueError(f"{path}: cell {(cell.u, cell.v)} labelled twice")
        seen.add((cell.u, cell.v))
        cells.append(cell)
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


# -- the tile view of the evaluation -----------------------------------------------------------

DETECTED_AXES: tuple[str, ...] = (
    "terrain:ground",
    "terrain:unknown",
    "flag:locked",
    "flag:blocked",
    "ignore",
)
AXES: tuple[str, ...] = (
    "terrain:ground",
    "terrain:hill",
    "terrain:cliff",
    "terrain:water",
    "terrain:unknown",
    "flag:locked",
    "flag:blocked",
    "ignore",
)


def _truth_axes(tile: Tile) -> set[str]:
    """The axes a labelled cell is positive on. Terrain counts only for a cell that is not hidden
    (its terrain is not asked), nor does ``unknown`` terrain under a flag. Flags and ``ignore``
    count for every cell."""
    out = {f"flag:{f}" for f in tile.flags}
    if tile.ignore:
        out.add("ignore")
    elif tile.terrain != UNKNOWN_TERRAIN or not tile.flags:
        out.add(f"terrain:{tile.terrain}")  # unknown under a flag: not visible, not asked
    return out


def _predicted_axes(label: str, truth_ignore: bool) -> set[str]:
    """The axes a detector label claims: the five classes map to plain-ground: terrain ground,
    dark-terrain: terrain unknown, padlock-tile: locked, red-tile: blocked, object: ignore;
    ``unknown`` claims nothing. A terrain claim on a cell labelled hidden is not scored."""
    claim = detected_tile(label)
    if claim is None:
        return set()
    out = {f"flag:{f}" for f in claim.flags}
    if claim.ignore:
        out.add("ignore")
    elif claim.flags:
        pass  # a flag claim says nothing about the terrain
    elif not truth_ignore:
        out.add(f"terrain:{claim.terrain}")
    return out


@dataclass(frozen=True)
class AxisEvaluation:
    """Per-axis counts of the detector against labels, with the cells-1 outputs mapped onto
    terrain and flags (`_predicted_axes`). Each axis is scored one against the rest: ``support``
    is the labelled cells positive on it, ``predicted`` the cells the detector claims it for,
    ``tp`` both. An ``unknown`` prediction claims nothing (a miss on every positive axis, no
    false positive). Terrain axes only count cells not labelled ``ignore`` and not unknown terrain
    under a flag. Only
    `DETECTED_AXES` have precision and recall (the detector has no class for hill, cliff, water);
    the others report support."""

    cells: int
    counts: dict[str, dict[str, int]]

    def precision(self, axis: str) -> float | None:
        c = self.counts[axis]
        return None if c["predicted"] == 0 else c["tp"] / c["predicted"]

    def recall(self, axis: str) -> float | None:
        c = self.counts[axis]
        return None if c["support"] == 0 else c["tp"] / c["support"]

    def to_dict(self) -> dict[str, Any]:
        def r(x: float | None) -> float | None:
            return None if x is None else round(x, 4)

        no_rates: dict[str, float | None] = {"precision": None, "recall": None}
        return {
            "cells": self.cells,
            "axes": {
                a: {
                    "support": self.counts[a]["support"],
                    "predicted": self.counts[a]["predicted"],
                    "tp": self.counts[a]["tp"],
                    **(
                        {"precision": r(self.precision(a)), "recall": r(self.recall(a))}
                        if a in DETECTED_AXES
                        else no_rates
                    ),
                }
                for a in AXES
            },
        }


def evaluate_axes(pairs: Iterable[tuple[CellLabel, str]]) -> AxisEvaluation:
    """Score (labelled cell, detector label) pairs on the tile axes."""
    counts = {a: {"support": 0, "predicted": 0, "tp": 0} for a in AXES}
    n = 0
    for cell, label in pairs:
        n += 1
        truth = _truth_axes(cell.tile)
        pred = _predicted_axes(label, cell.ignore)
        for a in truth:
            counts[a]["support"] += 1
        for a in pred:
            counts[a]["predicted"] += 1
        for a in truth & pred:
            counts[a]["tp"] += 1
    return AxisEvaluation(n, counts)
