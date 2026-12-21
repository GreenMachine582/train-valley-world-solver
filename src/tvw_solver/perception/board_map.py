"""The board map: one record per board cell of a session, merged from labels and detections.

A board map file (JSON, ``kind: tvw-board-map``, schema 1) is keyed by board (u, v) in one
calibration profile::

    {"kind": "tvw-board-map", "schema": 1, "solver_version": "0.1.0",
     "profile": "experiments/evidence/exp-007/calibration-session.json",
     "detector": {"detector_version": "cells-1", "model_id": "sha256:...", "config": {...}},
     "frames": [{"frame_id": "zoom-ladder-009",
                 "image": "experiments/evidence/exp-007/zoom-ladder-009.png",
                 "content_hash": "sha256:...",
                 "labels": "experiments/evidence/exp-007/labels/zoom-ladder-009.json",
                 "detected": true}, ...],
     "cells": [{"u": 3, "v": 12, "class": "plain-ground",
                "source": {"class": "both"},
                "notes": "", "validated": false,
                "evidence": [{"frame_id": "zoom-ladder-009", "label": "plain-ground",
                              "detector": "plain-ground", "confidence": 0.97}, ...]},
               {"u": 4, "v": 12, "class": "hill", "hill": {"slope": "unknown"},
                "source": {"class": "human", "hill": "human"}, ...}, ...]}

``class`` is one of `MAP_CLASSES`: a `cells.CLASSES` name, ``hill`` (user-reported, see
docs/cell-classes.md; only a person sets it), ``other`` or ``unknown``. ``hill`` is present
exactly when the class is ``hill``. ``source`` says where each of ``class`` and ``hill`` came
from: ``detector``, ``human`` (a label file or an edit of the map) or ``both`` (a human label
the detector agrees with). ``notes`` and ``validated`` are only ever set by a person.
``detector`` is null when no frame was run through the cell classifier.

``evidence`` holds, for each source frame that shows the cell, the frame's label (null if
unlabelled) and the detector's label and confidence (null if the frame was not run through the
detector or the cell was not a candidate there). Agreement and conflicts are computed from it
(`CellRecord.conflicts`); the map never resolves a conflict silently.

How the class is chosen (`merge_board_map`):

1. A ``validated`` cell of the existing map keeps its class, hill attribute, notes and sources.
2. A class a person set by editing the existing map (a human class that the existing cell's
   own evidence would not give by steps 3 and 4) is kept.
3. Otherwise the labels decide: all labels the same gives that class (source ``both`` when the
   detector's known labels are all that class too, else ``human``); labels that differ give
   ``unknown``.
4. Without labels the detector decides: its known (not ``unknown``) labels all the same gives
   that class; none, or labels that differ, gives ``unknown``.

The hill attribute and the notes of the existing map are always kept. Paths are relative to a
root folder (the repository root), as in label files.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Literal, cast, get_args

from tvw_solver import __version__
from tvw_solver.perception import filters
from tvw_solver.perception.calibration import BoardCalibration
from tvw_solver.perception.cell_labels import HILL, LABEL_CLASSES, NOT_DETECTED, OTHER, LabelFile
from tvw_solver.perception.cells import (
    CLASSES,
    UNKNOWN,
    CellClassification,
    CellClassifierConfig,
    CellModel,
    classify_cells,
)

log = logging.getLogger(__name__)

KIND = "tvw-board-map"
SCHEMA = 1
MAP_CLASSES: tuple[str, ...] = (*CLASSES, HILL, OTHER, UNKNOWN)
DETECTOR_LABELS: tuple[str, ...] = (*CLASSES, UNKNOWN)
CONFIDENCE_DIGITS = 4

Source = Literal["detector", "human", "both"]
Slope = Literal["unknown", "u+", "u-", "v+", "v-"]
ConflictKind = Literal["labels", "detector", "label-detector"]
SOURCES: tuple[str, ...] = get_args(Source)
SLOPES: tuple[str, ...] = get_args(Slope)
CONFLICT_KINDS: tuple[str, ...] = get_args(ConflictKind)

Cell = tuple[int, int]


# -- records -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class FrameEvidence:
    """What one frame says about one cell: its label, and the detector's label and confidence."""

    frame_id: str
    label: str | None = None
    detector: str | None = None
    confidence: float | None = None

    @property
    def agrees(self) -> bool:
        """The frame's label and detector label agree (``other`` agrees with ``unknown``)."""
        return _agrees(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "label": self.label,
            "detector": self.detector,
            "confidence": None
            if self.confidence is None
            else round(self.confidence, CONFIDENCE_DIGITS),
        }


@dataclass(frozen=True)
class HillAttribute:
    slope: Slope = "unknown"


@dataclass(frozen=True)
class CellRecord:
    u: int
    v: int
    cls: str = UNKNOWN
    class_source: Source = "detector"
    hill: HillAttribute | None = None
    hill_source: Source | None = None
    notes: str = ""
    validated: bool = False
    evidence: tuple[FrameEvidence, ...] = ()

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(e.label for e in self.evidence if e.label is not None)

    @property
    def detector_claims(self) -> tuple[str, ...]:
        """The detector's known labels (``unknown`` is no claim)."""
        return tuple(e.detector for e in self.evidence if e.detector not in (None, UNKNOWN))

    def conflicts(self) -> tuple[ConflictKind, ...]:
        """``labels``: the frames' labels differ. ``detector``: the detector's known labels
        differ between frames. ``label-detector``: a known detector label differs from a label
        (on an ``other`` cell any known detector label does, since it should say unknown)."""
        out: list[ConflictKind] = []
        labels, claims = set(self.labels), set(self.detector_claims)
        if len(labels) > 1:
            out.append("labels")
        if len(claims) > 1:
            out.append("detector")
        if (
            labels
            and claims
            and (len(labels | claims) > 1 or any(x in NOT_DETECTED for x in labels))
        ):
            out.append("label-detector")
        return tuple(out)

    def agreements(self) -> int:
        """Frames whose label and detector label agree (``other`` agrees with ``unknown``)."""
        return sum(1 for e in self.evidence if _agrees(e))

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"u": self.u, "v": self.v, "class": self.cls}
        source: dict[str, str] = {"class": self.class_source}
        if self.hill is not None:
            d["hill"] = {"slope": self.hill.slope}
            source["hill"] = self.hill_source or "human"
        d["source"] = source
        d["notes"] = self.notes
        d["validated"] = self.validated
        d["evidence"] = [e.to_dict() for e in self.evidence]
        return d


def _agrees(e: FrameEvidence) -> bool:
    if e.label is None or e.detector is None:
        return False
    return e.label == e.detector or (e.label in NOT_DETECTED and e.detector == UNKNOWN)


@dataclass(frozen=True)
class SourceFrame:
    """A profile frame the map was built from: its image, labels file and whether detected."""

    frame_id: str
    image: str | None
    content_hash: str
    labels: str | None = None
    detected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "image": self.image,
            "content_hash": self.content_hash,
            "labels": self.labels,
            "detected": self.detected,
        }


@dataclass(frozen=True)
class DetectorRef:
    detector_version: str
    model_id: str
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "detector_version": self.detector_version,
            "model_id": self.model_id,
            "config": dict(self.config),
        }


@dataclass(frozen=True)
class BoardMap:
    profile: str
    frames: tuple[SourceFrame, ...]
    cells: tuple[CellRecord, ...]
    detector: DetectorRef | None = None
    solver_version: str = __version__

    @cached_property
    def _index(self) -> dict[Cell, CellRecord]:
        return {(c.u, c.v): c for c in self.cells}

    def get(self, u: int, v: int) -> CellRecord | None:
        return self._index.get((u, v))

    def edit(
        self,
        u: int,
        v: int,
        *,
        cls: str | None = None,
        slope: Slope | None = None,
        notes: str | None = None,
        validated: bool | None = None,
    ) -> BoardMap:
        """A copy with a person's edit of one cell (a new record if the map lacks it).

        Setting ``cls`` to ``hill`` adds a hill attribute (slope unknown unless given); any
        other class drops it. ``slope`` needs the cell to be a hill.
        """
        old = self.get(u, v) or CellRecord(u, v)
        rec = old
        if cls is not None:
            _check_member(cls, MAP_CLASSES, "class")
            rec = replace(rec, cls=cls, class_source="human")
            if cls == HILL and rec.hill is None:
                rec = replace(rec, hill=HillAttribute(), hill_source="human")
            elif cls != HILL:
                rec = replace(rec, hill=None, hill_source=None)
        if slope is not None:
            _check_member(slope, SLOPES, "slope")
            if rec.cls != HILL:
                raise ValueError(f"cell ({u}, {v}) is {rec.cls!r}, not a hill: no slope")
            rec = replace(rec, hill=HillAttribute(slope), hill_source="human")
        if notes is not None:
            rec = replace(rec, notes=notes)
        if validated is not None:
            rec = replace(rec, validated=validated)
        cells = {**self._index, (u, v): rec}
        return replace(self, cells=tuple(cells[k] for k in sorted(cells)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": KIND,
            "schema": SCHEMA,
            "solver_version": self.solver_version,
            "profile": self.profile,
            "detector": None if self.detector is None else self.detector.to_dict(),
            "frames": [f.to_dict() for f in self.frames],
            "cells": [c.to_dict() for c in self.cells],
        }

    @classmethod
    def from_dict(cls, d: Any) -> BoardMap:
        """Build from a parsed document. Raises ``ValueError`` on anything malformed."""
        return _parse_map(d)

    def to_json(self) -> str:
        """The file text: `to_dict` as indented JSON with a final newline."""
        return json.dumps(self.to_dict(), indent=1) + "\n"

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> BoardMap:
        try:
            return _parse_map(json.loads(path.read_text(encoding="utf-8")))
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc


# -- parsing -----------------------------------------------------------------------------------


def _check_member(value: str, allowed: tuple[str, ...], what: str) -> None:
    if value not in allowed:
        raise ValueError(f"unknown {what} {value!r} (expected one of {', '.join(allowed)})")


def _obj(d: Any, what: str, required: set[str], optional: frozenset[str] = frozenset()) -> None:
    if not isinstance(d, dict):
        raise ValueError(f"{what}: expected a JSON object")
    missing = sorted(required - set(d))
    extra = sorted(set(d) - required - optional)
    if missing:
        raise ValueError(f"{what}: missing {', '.join(missing)}")
    if extra:
        raise ValueError(f"{what}: unknown keys {', '.join(extra)}")


def _str(d: dict[str, Any], key: str, what: str, *, null: bool = False) -> Any:
    x = d[key]
    if not (isinstance(x, str) or (null and x is None)):
        raise ValueError(f"{what}: {key} must be a string{' or null' if null else ''}")
    return x


def _int(d: dict[str, Any], key: str, what: str) -> int:
    x = d[key]
    if isinstance(x, bool) or not isinstance(x, int):
        raise ValueError(f"{what}: {key} must be an integer")
    return x


def _list(d: dict[str, Any], key: str, what: str) -> list[Any]:
    x = d[key]
    if not isinstance(x, list):
        raise ValueError(f"{what}: {key} must be a list")
    return x


def _parse_map(d: Any) -> BoardMap:
    if not isinstance(d, dict) or d.get("kind") != KIND or d.get("schema") != SCHEMA:
        raise ValueError(f"not a {KIND} schema {SCHEMA} document")
    _obj(d, "map", {"kind", "schema", "solver_version", "profile", "detector", "frames", "cells"})
    detector = None
    if d["detector"] is not None:
        dd = d["detector"]
        _obj(dd, "detector", {"detector_version", "model_id", "config"})
        if not isinstance(dd["config"], dict):
            raise ValueError("detector: config must be an object")
        CellClassifierConfig.from_dict(dd["config"])  # refuses unknown keys
        detector = DetectorRef(
            _str(dd, "detector_version", "detector"), _str(dd, "model_id", "detector"), dd["config"]
        )
    frames = tuple(_parse_frame(f) for f in _list(d, "frames", "map"))
    ids = [f.frame_id for f in frames]
    if len(set(ids)) != len(ids):
        raise ValueError("a frame is listed twice")
    if detector is None and any(f.detected for f in frames):
        raise ValueError("frames are marked detected but the map names no detector")
    cells = tuple(_parse_cell(c, {f.frame_id: f for f in frames}) for c in _list(d, "cells", "map"))
    keys = [(c.u, c.v) for c in cells]
    if len(set(keys)) != len(keys):
        dup = next(k for k in keys if keys.count(k) > 1)
        raise ValueError(f"cell {dup} listed twice")
    return BoardMap(
        profile=_str(d, "profile", "map"),
        frames=frames,
        cells=tuple(sorted(cells, key=lambda c: (c.u, c.v))),
        detector=detector,
        solver_version=_str(d, "solver_version", "map"),
    )


def _parse_frame(f: Any) -> SourceFrame:
    _obj(f, "frame", {"frame_id", "image", "content_hash", "labels", "detected"})
    if not isinstance(f["detected"], bool):
        raise ValueError("frame: detected must be true or false")
    return SourceFrame(
        frame_id=_str(f, "frame_id", "frame"),
        image=_str(f, "image", "frame", null=True),
        content_hash=_str(f, "content_hash", "frame"),
        labels=_str(f, "labels", "frame", null=True),
        detected=f["detected"],
    )


def _parse_cell(c: Any, frames: dict[str, SourceFrame]) -> CellRecord:
    _obj(
        c,
        "cell",
        {"u", "v", "class", "source", "notes", "validated", "evidence"},
        frozenset({"hill"}),
    )
    u, v = _int(c, "u", "cell"), _int(c, "v", "cell")
    what = f"cell ({u}, {v})"
    cls = _str(c, "class", what)
    _check_member(cls, MAP_CLASSES, "class")
    src = c["source"]
    has_hill = "hill" in c
    _obj(src, f"{what} source", {"class", "hill"} if has_hill else {"class"})
    for k, s in src.items():
        if s not in SOURCES:
            raise ValueError(f"{what}: unknown {k} source {s!r}")
    hill = None
    if has_hill:
        _obj(c["hill"], f"{what} hill", {"slope"})
        slope = c["hill"]["slope"]
        if slope not in SLOPES:
            raise ValueError(f"{what}: unknown slope {slope!r}")
        hill = HillAttribute(cast(Slope, slope))
    if (cls == HILL) != has_hill:
        raise ValueError(f"{what}: the hill attribute goes with class hill, and only with it")
    if not isinstance(c["validated"], bool):
        raise ValueError(f"{what}: validated must be true or false")
    evidence = tuple(_parse_evidence(e, what, frames) for e in _list(c, "evidence", what))
    seen = [e.frame_id for e in evidence]
    if len(set(seen)) != len(seen):
        raise ValueError(f"{what}: a frame gives evidence twice")
    return CellRecord(
        u=u,
        v=v,
        cls=cls,
        class_source=cast(Source, src["class"]),
        hill=hill,
        hill_source=cast(Source, src["hill"]) if has_hill else None,
        notes=_str(c, "notes", what),
        validated=c["validated"],
        evidence=evidence,
    )


def _parse_evidence(e: Any, what: str, frames: dict[str, SourceFrame]) -> FrameEvidence:
    _obj(e, f"{what} evidence", {"frame_id", "label", "detector", "confidence"})
    fid = _str(e, "frame_id", what)
    if fid not in frames:
        raise ValueError(f"{what}: evidence from frame {fid!r}, which the map does not list")
    label = _str(e, "label", what, null=True)
    det = _str(e, "detector", what, null=True)
    conf = e["confidence"]
    if label is not None:
        _check_member(label, LABEL_CLASSES, "label")
        if frames[fid].labels is None:
            raise ValueError(f"{what}: label from frame {fid!r}, which has no label file")
    if det is not None:
        _check_member(det, DETECTOR_LABELS, "detector label")
        if not frames[fid].detected:
            raise ValueError(f"{what}: detector label from frame {fid!r}, which was not detected")
    if (det is None) != (conf is None):
        raise ValueError(f"{what}: a detector label and its confidence go together")
    if conf is not None:
        if isinstance(conf, bool) or not isinstance(conf, int | float) or not 0.0 <= conf <= 1.0:
            raise ValueError(f"{what}: confidence must be a number in 0..1")
        conf = float(conf)
    if label is None and det is None:
        raise ValueError(f"{what}: evidence from {fid!r} says nothing")
    return FrameEvidence(fid, label, det, conf)


# -- merging -----------------------------------------------------------------------------------


def _unanimous(values: Iterable[str]) -> str | None:
    s = set(values)
    return next(iter(s)) if len(s) == 1 else None


def _derived_class(evidence: Sequence[FrameEvidence]) -> tuple[str, Source]:
    """Steps 3 and 4 of the module docstring: the class from the labels, else the detector."""
    labels = [e.label for e in evidence if e.label is not None]
    claims = [e.detector for e in evidence if e.detector not in (None, UNKNOWN)]
    detected = _unanimous(c for c in claims if c is not None)
    if labels:
        label = _unanimous(labels)
        if label is None:
            return UNKNOWN, "human"
        return label, "both" if detected == label else "human"
    return detected or UNKNOWN, "detector"


def _is_map_edit(rec: CellRecord) -> bool:
    """A human class that its own evidence would not give: a person edited the map."""
    return rec.class_source != "detector" and _derived_class(rec.evidence)[0] != rec.cls


def _label_slope(slopes: Mapping[str, Mapping[Cell, str]] | None, key: Cell) -> str | None:
    """The slope every labelled frame gives the cell, ``unknown`` if they differ, None if none."""
    found = {m[key] for m in (slopes or {}).values() if key in m}
    if not found:
        return None
    return next(iter(found)) if len(found) == 1 else "unknown"


def _with_label_slope(rec: CellRecord, prev: CellRecord | None, slope: str | None) -> CellRecord:
    if rec.hill is None:
        return replace(
            rec, hill=HillAttribute(cast(Slope, slope or "unknown")), hill_source="human"
        )
    keep = prev is not None and prev.validated
    if rec.hill.slope == "unknown" and slope not in (None, "unknown") and not keep:
        return replace(rec, hill=HillAttribute(cast(Slope, slope)), hill_source="human")
    return rec


def _detector_ref(detections: Mapping[str, CellClassification]) -> DetectorRef | None:
    refs = {
        (c.provenance.detector_version, c.provenance.model_id): c.provenance.config
        for c in detections.values()
    }
    if not refs:
        return None
    if len(refs) > 1:
        raise ValueError("the frames were classified by different detectors or models")
    (version, model_id), cfg = next(iter(refs.items()))
    return DetectorRef(version, model_id, cfg.to_dict())


def merge_board_map(
    profile: str,
    frames: Sequence[SourceFrame],
    labels: Mapping[str, Mapping[Cell, str]],
    detections: Mapping[str, CellClassification],
    existing: BoardMap | None = None,
    slopes: Mapping[str, Mapping[Cell, str]] | None = None,
) -> BoardMap:
    """Merge per-frame labels and detections into a board map (no file access).

    ``slopes`` (by frame id, then cell) are the slopes of labelled hills. A cell that comes out
    as a hill without a hill attribute gets one from them (the slope all frames give, else
    ``unknown``), source ``human``; an existing ``unknown`` slope is filled in the same way
    unless the cell is validated.

    ``labels`` and ``detections`` are keyed by frame id; every key must be one of ``frames``.
    ``existing`` (a map of the same profile) keeps its validated cells and human edits (module
    docstring); its evidence is replaced by this merge's.
    """
    ids = [f.frame_id for f in frames]
    if len(set(ids)) != len(ids):
        raise ValueError("a frame is listed twice")
    for fid in [*labels, *detections]:
        if fid not in ids:
            raise ValueError(f"evidence for frame {fid!r}, which is not a source frame")
    if existing is not None and Path(existing.profile).as_posix() != Path(profile).as_posix():
        raise ValueError(f"the existing map is of profile {existing.profile!r}, not {profile!r}")
    evidence: dict[Cell, list[FrameEvidence]] = {}
    for fid in ids:
        lab = labels.get(fid, {})
        det = {} if fid not in detections else {(o.u, o.v): o for o in detections[fid].observations}
        for key in sorted(set(lab) | set(det)):
            if key in lab:
                _check_member(lab[key], LABEL_CLASSES, "label")
            o = det.get(key)
            evidence.setdefault(key, []).append(
                FrameEvidence(
                    fid,
                    lab.get(key),
                    None if o is None else o.label,
                    # rounded as written, so a map equals itself read back
                    None if o is None else round(o.confidence, CONFIDENCE_DIGITS),
                )
            )
    old = {} if existing is None else {(c.u, c.v): c for c in existing.cells}
    cells = []
    for key in sorted(set(evidence) | set(old)):
        ev = tuple(evidence.get(key, ()))
        prev = old.get(key)
        cls, source = _derived_class(ev)
        rec = CellRecord(key[0], key[1], cls, source, evidence=ev)
        if prev is not None:
            rec = replace(rec, hill=prev.hill, hill_source=prev.hill_source, notes=prev.notes)
            if prev.validated:
                rec = replace(rec, cls=prev.cls, class_source=prev.class_source, validated=True)
            elif _is_map_edit(prev):
                claims = {e.detector for e in ev if e.detector not in (None, UNKNOWN)}
                kept: Source = "both" if claims == {prev.cls} else "human"
                rec = replace(rec, cls=prev.cls, class_source=kept)
            if rec.cls != HILL:  # a hill attribute only stays with a hill
                rec = replace(rec, hill=None, hill_source=None)
        if rec.cls == HILL:
            rec = _with_label_slope(rec, prev, _label_slope(slopes, key))
        cells.append(rec)
    return BoardMap(
        profile=profile,
        frames=tuple(frames),
        cells=tuple(cells),
        detector=_detector_ref(detections),
    )


def conflicting_cells(
    board: BoardMap, kinds: Iterable[ConflictKind] = get_args(ConflictKind)
) -> list[CellRecord]:
    """Cells with at least one conflict of the given kinds (default: all), in (u, v) order."""
    want = set(kinds)
    return [c for c in board.cells if want & set(c.conflicts())]


def merge_summary(board: BoardMap) -> dict[str, Any]:
    """Counts for a report: cells, labelled and detected cells, agreements, conflicts by kind."""
    conflicts = {k: 0 for k in CONFLICT_KINDS}
    for c in board.cells:
        for k in c.conflicts():
            conflicts[k] += 1
    classes: dict[str, int] = {}
    for c in board.cells:
        classes[c.cls] = classes.get(c.cls, 0) + 1
    return {
        "cells": len(board.cells),
        "frames": len(board.frames),
        "labelled_cells": sum(1 for c in board.cells if c.labels),
        "detected_cells": sum(1 for c in board.cells if any(e.detector for e in c.evidence)),
        "cells_in_several_frames": sum(1 for c in board.cells if len(c.evidence) > 1),
        "agreeing_cells": sum(1 for c in board.cells if c.agreements() and not c.conflicts()),
        "conflicting_cells": sum(1 for c in board.cells if c.conflicts()),
        "conflicts": conflicts,
        "validated": sum(1 for c in board.cells if c.validated),
        "classes": dict(sorted(classes.items())),
    }


# -- building from files -----------------------------------------------------------------------


def build_board_map(
    root: Path,
    profile: str,
    label_files: Sequence[LabelFile] = (),
    *,
    detect: bool = True,
    frame_ids: Sequence[str] | None = None,
    model: CellModel | None = None,
    config: CellClassifierConfig | None = None,
    existing: BoardMap | None = None,
) -> BoardMap:
    """Build a board map from a calibration profile (``profile``, relative to ``root``), label
    files of that profile, and, with ``detect``, the cell classifier run on each frame.

    The source frames are ``frame_ids`` (default: every profile frame when detecting, else the
    labelled frames). A label file must name this profile and one of the source frames, with the
    profile frame's content hash. The detector reads each frame's image from its profile path
    (relative to ``root``); `classify_cells` checks its content hash.
    """
    cal = BoardCalibration.load(root / profile)
    by_frame: dict[str, LabelFile] = {}
    for lf in label_files:
        if Path(lf.profile).as_posix() != Path(profile).as_posix():
            raise ValueError(f"{lf.path}: labels of profile {lf.profile!r}, not {profile!r}")
        fid = lf.calibration_frame_id
        if fid not in cal.frames:
            raise ValueError(f"{lf.path}: {profile} has no frame {fid!r}")
        if lf.content_hash != cal.frames[fid].content_hash:
            raise ValueError(f"{lf.path}: content hash differs from frame {fid!r} of {profile}")
        if fid in by_frame:
            raise ValueError(f"{lf.path}: frame {fid!r} has two label files")
        by_frame[fid] = lf
    if frame_ids is None:
        chosen = list(cal.frames) if detect else [f for f in cal.frames if f in by_frame]
    else:
        chosen = list(frame_ids)
    for fid in chosen:
        if fid not in cal.frames:
            raise ValueError(f"{profile} has no frame {fid!r}")
    for fid in by_frame:
        if fid not in chosen:
            raise ValueError(f"labels for frame {fid!r}, which is not a chosen source frame")
    detections: dict[str, CellClassification] = {}
    if detect:
        for fid in chosen:
            frame = cal.frames[fid]
            if frame.path is None:
                raise ValueError(f"{profile}: frame {fid!r} has no image path to detect on")
            image = filters.load_rgb(root / frame.path)
            detections[fid] = classify_cells(
                image,
                frame,
                model,
                config,
                calibration_ref={"profile": profile},
                image_path=Path(frame.path),
            )
    frames = [
        SourceFrame(
            frame_id=fid,
            image=cal.frames[fid].path or (by_frame[fid].image if fid in by_frame else None),
            content_hash=cal.frames[fid].content_hash,
            labels=None if fid not in by_frame else _rel(by_frame[fid].path, root),
            detected=fid in detections,
        )
        for fid in chosen
    ]
    labels = {fid: {(c.u, c.v): c.cls for c in lf.cells} for fid, lf in by_frame.items()}
    slopes = {
        fid: {(c.u, c.v): c.slope for c in lf.cells if c.slope is not None}
        for fid, lf in by_frame.items()
    }
    board = merge_board_map(profile, frames, labels, detections, existing, slopes)
    summary = merge_summary(board)
    log.info(
        "board map built: %d cells, %d conflicting",
        summary["cells"],
        summary["conflicting_cells"],
        extra={"event": "board_map_built", "profile": profile, "summary": summary},
    )
    return board


def _rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()
