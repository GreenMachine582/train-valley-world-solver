"""The board map: one record per board cell of a session, merged from labels and detections.

Scope is map tiles (docs/cell-classes.md). A board map file (JSON, ``kind: tvw-board-map``,
schema 3; its tile part as in schema 2, its geometry below) is keyed by board (u, v) in one
calibration profile::

    {"kind": "tvw-board-map", "schema": 3, "solver_version": "0.1.0",
     "profile": "experiments/evidence/exp-007/calibration-session.json",
     "detector": {"detector_version": "cells-1", "model_id": "sha256:...", "config": {...}},
     "frames": [{"frame_id": "zoom-ladder-009",
                 "image": "experiments/evidence/exp-007/zoom-ladder-009.png",
                 "content_hash": "sha256:...",
                 "labels": "experiments/evidence/exp-007/labels/zoom-ladder-009.json",
                 "detected": true}, ...],
     "cells": [{"u": 3, "v": 12, "terrain": "ground", "flags": [], "ignore": false,
                "source": {"terrain": "both", "flags": "both", "ignore": "both"},
                "notes": "", "validated": false,
                "evidence": [{"frame_id": "zoom-ladder-009",
                              "label": {"terrain": "ground", "flags": [], "ignore": false},
                              "detector": "plain-ground", "confidence": 0.97}, ...]},
               {"u": 4, "v": 12, "terrain": "hill", "flags": [], "ignore": false,
                "hill": {"slope": "unknown"},
                "source": {"terrain": "human", "flags": "human", "ignore": "human",
                           "hill": "human"}, ...}, ...]}

``terrain`` is one of ``cell_labels.TERRAINS``, ``flags`` a subset of ``cell_labels.FLAGS`` and
``ignore`` says the cell is hidden by a building or an icon (see ``cell_labels`` for the axes).
A cell nothing is known about has terrain ``unknown`` and no flag. ``hill`` (the slope) is
present exactly when the terrain is ``hill``. ``source`` says where each of the three axes and
``hill`` came from: ``detector``, ``human`` (a label file or an edit of the map) or ``both`` (a
human label the detector agrees with). ``notes`` and ``validated`` are only ever set by a
person. ``detector`` is null when no frame was run through the cell classifier.

``evidence`` holds, for each source frame that shows the cell, the frame's label as a tile
(null if unlabelled) and the detector's raw cells-1 label and confidence (null if the frame was
not run through the detector or the cell was not a candidate there). The detector's label is
read on the tile axes by ``cell_labels.detected_tile`` (plain-ground: ground; padlock-tile:
locked; red-tile: blocked; dark-terrain: unknown terrain; object: ignore). A label and a detector
label agree when the label is that tile, or the detector says ``unknown`` and the classifier has
no class for the label (``cell_labels.undetectable``). Agreement and conflicts are computed from
the evidence (`CellRecord.conflicts`); the map never resolves a conflict silently.

How the tile is chosen (`merge_board_map`):

1. A ``validated`` cell of the existing map keeps its tile, hill attribute, notes and sources.
2. An axis a person set by editing the existing map (a human axis that the existing cell's own
   evidence would not give by steps 3 and 4) is kept.
3. Otherwise the labels decide: all labels the same gives that tile (sources ``both`` when the
   detector's known labels are all that tile too, else ``human``); labels that differ give the
   blank tile.
4. Without labels the detector decides: its known (not ``unknown``) labels all the same gives
   that tile; none, or labels that differ, gives the blank tile.

The hill attribute and the notes of the existing map are always kept. Schema 1 maps (one
``class`` per cell) still load, through ``cell_labels.tile_of_class``. Paths are relative to a
root folder (the repository root), as in label files.

**Schema 3** adds the overlay geometry of `cell_geometry` (overlay geometry only, not a game
rule: a height is where the game draws its grid lines, never a level or passability)::

     "geometry_detector": {"version": "cell-geometry-1", "config": {...}},
     "vertices": [{"u": 3, "v": 40, "du": 0.0, "dv": 0.0, "h": 0.5,
                   "source": "detector", "known": true}, ...],
     "nudges": [{"frame_id": "pan-mid-004", "u": 3, "v": 40, "corner": null,
                 "dx": 1.5, "dy": -0.5}, ...],
     "cells": [{"u": 3, "v": 40, ..., "corners": [{"linked": true}, {"linked": true},
                {"linked": false, "du": 0.0, "dv": 0.0, "h": 0.0, "source": "human"},
                {"linked": true}]}, ...]

``vertices`` is the shared vertex table, keyed by board vertex; a vertex it lacks is unknown
(interpolated or flat when drawn). A cell's ``corners`` is present only when one of its corners
is unlinked: linked corners take the vertex table's value, unlinked ones carry their own.
``nudges`` are per-frame screen offsets (``corner`` null: the vertex (u, v); else that unlinked
corner of cell (u, v)). ``geometry_detector`` is null when no frame was measured. On a rebuild
human vertices, every cell's corners and the nudges are kept, and detector vertices are measured
again. Schema 3 is a bump, not an extension of 2, because the loader refuses unknown keys: a
file with geometry is not a valid schema 2 file. Schema 1 and 2 maps load as maps with no
geometry (every vertex unknown, every corner linked); maps are written as schema 3.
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
from tvw_solver.perception import cell_geometry as cg
from tvw_solver.perception import filters
from tvw_solver.perception.calibration import BoardCalibration
from tvw_solver.perception.cell_labels import (
    HILL,
    LABEL_CLASSES,
    TERRAINS,
    LabelFile,
    Tile,
    detected_tile,
    legacy_class,
    tile_of_class,
    undetectable,
)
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
SCHEMA = 3
SCHEMAS = (1, 2, 3)
MAP_CLASSES: tuple[str, ...] = (*CLASSES, HILL, "other", UNKNOWN)  # the schema 1 classes
DETECTOR_LABELS: tuple[str, ...] = (*CLASSES, UNKNOWN)
CONFIDENCE_DIGITS = 4
BLANK = Tile()

Source = Literal["detector", "human", "both"]
Slope = Literal["unknown", "u+", "u-", "v+", "v-"]
ConflictKind = Literal["labels", "detector", "label-detector"]
SOURCES: tuple[str, ...] = get_args(Source)
SLOPES: tuple[str, ...] = get_args(Slope)
CONFLICT_KINDS: tuple[str, ...] = get_args(ConflictKind)

Cell = tuple[int, int]


# -- records -----------------------------------------------------------------------------------


def label_agrees(label: Tile, detector: str) -> bool:
    """A frame's label and the detector's label agree (see the module docstring)."""
    if detector == UNKNOWN:
        return undetectable(label)
    return detected_tile(detector) == label


@dataclass(frozen=True)
class FrameEvidence:
    """What one frame says about one cell: its label, and the detector's label and confidence."""

    frame_id: str
    label: Tile | None = None
    detector: str | None = None
    confidence: float | None = None

    @property
    def agrees(self) -> bool:
        """The frame's label and detector label agree."""
        return _agrees(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "label": None if self.label is None else self.label.to_dict(),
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
    terrain: str = "unknown"
    flags: tuple[str, ...] = ()
    ignore: bool = False
    terrain_source: Source = "detector"
    flags_source: Source = "detector"
    ignore_source: Source = "detector"
    hill: HillAttribute | None = None
    hill_source: Source | None = None
    notes: str = ""
    validated: bool = False
    evidence: tuple[FrameEvidence, ...] = ()
    corners: tuple[cg.Corner, cg.Corner, cg.Corner, cg.Corner] | None = None  # None: all linked

    @property
    def tile(self) -> Tile:
        return Tile(self.terrain, self.flags, self.ignore)

    @property
    def appearance(self) -> str:
        """The cells-1 class that shows the tile (``unknown`` for a blank one): a view for
        summaries and the v1 studio UI, not stored."""
        return legacy_class(self.tile, UNKNOWN)

    @property
    def labels(self) -> tuple[Tile, ...]:
        return tuple(e.label for e in self.evidence if e.label is not None)

    @property
    def detector_claims(self) -> tuple[str, ...]:
        """The detector's known labels (``unknown`` is no claim)."""
        return tuple(e.detector for e in self.evidence if e.detector not in (None, UNKNOWN))

    def conflicts(self) -> tuple[ConflictKind, ...]:
        """``labels``: the frames' labels differ. ``detector``: the detector's known labels
        differ between frames. ``label-detector``: a known detector label is not a label's tile
        (so on a hill, cliff or water cell any known detector label conflicts, since it should
        say unknown)."""
        out: list[ConflictKind] = []
        labels, claims = set(self.labels), set(self.detector_claims)
        if len(labels) > 1:
            out.append("labels")
        if len(claims) > 1:
            out.append("detector")
        if any(detected_tile(c) != lab for lab in labels for c in claims):
            out.append("label-detector")
        return tuple(out)

    def agreements(self) -> int:
        """Frames whose label and detector label agree."""
        return sum(1 for e in self.evidence if _agrees(e))

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "u": self.u,
            "v": self.v,
            "terrain": self.terrain,
            "flags": list(self.flags),
            "ignore": self.ignore,
        }
        source: dict[str, str] = {
            "terrain": self.terrain_source,
            "flags": self.flags_source,
            "ignore": self.ignore_source,
        }
        if self.hill is not None:
            d["hill"] = {"slope": self.hill.slope}
            source["hill"] = self.hill_source or "human"
        d["source"] = source
        d["notes"] = self.notes
        d["validated"] = self.validated
        d["evidence"] = [e.to_dict() for e in self.evidence]
        if self.corners is not None:
            d["corners"] = [_corner_dict(c) for c in self.corners]
        return d


def _corner_dict(c: cg.Corner) -> dict[str, Any]:
    if c.linked:
        return {"linked": True}
    return {"linked": False, "du": c.du, "dv": c.dv, "h": c.h, "source": c.source}


def _vertex_dict(key: cg.Vertex, p: cg.VertexPoint) -> dict[str, Any]:
    return {
        "u": key[0],
        "v": key[1],
        "du": p.du,
        "dv": p.dv,
        "h": p.h,
        "source": p.source,
        "known": p.known,
    }


def _nudge_dict(n: cg.Nudge) -> dict[str, Any]:
    return {"frame_id": n.frame_id, "u": n.u, "v": n.v, "corner": n.corner, "dx": n.dx, "dy": n.dy}


def _agrees(e: FrameEvidence) -> bool:
    if e.label is None or e.detector is None:
        return False
    return label_agrees(e.label, e.detector)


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
class GeometryDetectorRef:
    """The geometry detector a map's detector vertices came from (`cell_geometry`)."""

    version: str
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "config": dict(self.config)}


@dataclass(frozen=True)
class BoardMap:
    profile: str
    frames: tuple[SourceFrame, ...]
    cells: tuple[CellRecord, ...]
    detector: DetectorRef | None = None
    solver_version: str = __version__
    vertices: Mapping[cg.Vertex, cg.VertexPoint] = field(default_factory=dict)
    nudges: tuple[cg.Nudge, ...] = ()
    geometry_detector: GeometryDetectorRef | None = None

    @cached_property
    def _index(self) -> dict[Cell, CellRecord]:
        return {(c.u, c.v): c for c in self.cells}

    def get(self, u: int, v: int) -> CellRecord | None:
        return self._index.get((u, v))

    @property
    def geometry(self) -> cg.Geometry:
        """The overlay geometry (`cell_geometry.Geometry`): not a game rule."""
        return cg.Geometry(
            vertices=self.vertices,
            corners={(c.u, c.v): c.corners for c in self.cells if c.corners is not None},
            nudges=self.nudges,
        )

    def with_geometry(self, geometry: cg.Geometry) -> BoardMap:
        """A copy with this overlay geometry. A cell given unlinked corners that the map lacks
        gets a blank record."""
        cells = dict(self._index)
        for key, rec in cells.items():
            if rec.corners is not None and key not in geometry.corners:
                cells[key] = replace(rec, corners=None)
        for key, corners in geometry.corners.items():
            rec = cells.get(key) or CellRecord(key[0], key[1])
            cells[key] = replace(rec, corners=None if all(c.linked for c in corners) else corners)
        return replace(
            self,
            cells=tuple(cells[k] for k in sorted(cells)),
            vertices=dict(sorted(geometry.vertices.items())),
            nudges=cg.sort_nudges(geometry.nudges),
        )

    def edit_geometry(self, edits: Sequence[cg.GeometryEdit]) -> BoardMap:
        """A copy with a person's geometry edits applied (`cell_geometry.apply_edit`)."""
        return self.with_geometry(cg.apply_edits(self.geometry, edits))

    def edit(
        self,
        u: int,
        v: int,
        *,
        terrain: str | None = None,
        flags: Iterable[str] | None = None,
        ignore: bool | None = None,
        slope: Slope | None = None,
        notes: str | None = None,
        validated: bool | None = None,
    ) -> BoardMap:
        """A copy with a person's edit of one cell (a new record if the map lacks it).

        Each axis given (``terrain``, ``flags``, ``ignore``) is set with source ``human``. Setting
        the terrain to ``hill`` adds a hill attribute (slope unknown unless given); any other
        terrain drops it. ``slope`` needs the cell to be a hill.
        """
        old = self.get(u, v) or CellRecord(u, v)
        rec = old
        if terrain is not None:
            _check_member(terrain, TERRAINS, "terrain")
            rec = replace(rec, terrain=terrain, terrain_source="human")
            if terrain == HILL and rec.hill is None:
                rec = replace(rec, hill=HillAttribute(), hill_source="human")
            elif terrain != HILL:
                rec = replace(rec, hill=None, hill_source=None)
        if flags is not None:
            rec = replace(rec, flags=Tile(rec.terrain, tuple(flags)).flags, flags_source="human")
        if ignore is not None:
            rec = replace(rec, ignore=ignore, ignore_source="human")
        if slope is not None:
            _check_member(slope, SLOPES, "slope")
            if rec.terrain != HILL:
                raise ValueError(f"cell ({u}, {v}) is {rec.terrain!r}, not a hill: no slope")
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
            "geometry_detector": None
            if self.geometry_detector is None
            else self.geometry_detector.to_dict(),
            "vertices": [_vertex_dict(k, p) for k, p in sorted(self.vertices.items())],
            "nudges": [_nudge_dict(n) for n in self.nudges],
            "cells": [c.to_dict() for c in self.cells],
        }

    @classmethod
    def from_dict(cls, d: Any) -> BoardMap:
        """Build from a parsed document (schema 1, 2 or 3). Raises ``ValueError`` on anything
        malformed."""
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


_MAP_KEYS = {"kind", "schema", "solver_version", "profile", "detector", "frames", "cells"}
_GEOMETRY_KEYS = {"geometry_detector", "vertices"}


def _parse_map(d: Any) -> BoardMap:
    if not isinstance(d, dict) or d.get("kind") != KIND or d.get("schema") not in SCHEMAS:
        raise ValueError(f"not a {KIND} schema 1, 2 or 3 document")
    schema = d["schema"]
    if schema >= 3:
        _obj(d, "map", _MAP_KEYS | _GEOMETRY_KEYS, frozenset({"nudges"}))
    else:
        _obj(d, "map", _MAP_KEYS)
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
    by_id = {f.frame_id: f for f in frames}
    cells = tuple(_parse_cell(c, by_id, schema) for c in _list(d, "cells", "map"))
    keys = [(c.u, c.v) for c in cells]
    if len(set(keys)) != len(keys):
        dup = next(k for k in keys if keys.count(k) > 1)
        raise ValueError(f"cell {dup} listed twice")
    vertices: dict[cg.Vertex, cg.VertexPoint] = {}
    nudges: tuple[cg.Nudge, ...] = ()
    geometry_detector = None
    if schema >= 3:
        geometry_detector = _parse_geometry_detector(d["geometry_detector"])
        for x in _list(d, "vertices", "map"):
            key, p = _parse_vertex(x)
            if key in vertices:
                raise ValueError(f"vertex {key} listed twice")
            vertices[key] = p
        if not isinstance(d.get("nudges", []), list):
            raise ValueError("map: nudges must be a list")
        parsed = [_parse_nudge(x) for x in d.get("nudges", [])]
        if len({n.key for n in parsed}) != len(parsed):
            raise ValueError("a nudge is listed twice")
        nudges = cg.sort_nudges(parsed)
    return BoardMap(
        profile=_str(d, "profile", "map"),
        frames=frames,
        cells=tuple(sorted(cells, key=lambda c: (c.u, c.v))),
        detector=detector,
        solver_version=_str(d, "solver_version", "map"),
        vertices=dict(sorted(vertices.items())),
        nudges=nudges,
        geometry_detector=geometry_detector,
    )


def _num(d: dict[str, Any], key: str, what: str) -> float:
    x = d[key]
    if isinstance(x, bool) or not isinstance(x, int | float) or x != x or abs(x) > 1e6:
        raise ValueError(f"{what}: {key} must be a finite number")
    return float(x) + 0.0


def _geometry_source(d: dict[str, Any], what: str) -> cg.GeometrySource:
    s = d["source"]
    if s not in cg.GEOMETRY_SOURCES:
        raise ValueError(f"{what}: unknown source {s!r}")
    return cast(cg.GeometrySource, s)


def _parse_geometry_detector(g: Any) -> GeometryDetectorRef | None:
    if g is None:
        return None
    _obj(g, "geometry_detector", {"version", "config"})
    if not isinstance(g["config"], dict):
        raise ValueError("geometry_detector: config must be an object")
    cg.GeometryConfig.from_dict(g["config"])  # refuses unknown keys
    return GeometryDetectorRef(_str(g, "version", "geometry_detector"), g["config"])


def _parse_vertex(x: Any) -> tuple[cg.Vertex, cg.VertexPoint]:
    _obj(x, "vertex", {"u", "v", "du", "dv", "h", "source", "known"})
    u, v = _int(x, "u", "vertex"), _int(x, "v", "vertex")
    what = f"vertex ({u}, {v})"
    if not isinstance(x["known"], bool):
        raise ValueError(f"{what}: known must be true or false")
    return (u, v), cg.VertexPoint(
        _num(x, "du", what), _num(x, "dv", what), _num(x, "h", what),
        _geometry_source(x, what), x["known"],
    )  # fmt: skip


def _parse_corners(c: Any, what: str) -> tuple[cg.Corner, cg.Corner, cg.Corner, cg.Corner]:
    if not isinstance(c, list) or len(c) != 4:
        raise ValueError(f"{what}: corners must be a list of 4")
    out = []
    for k, x in enumerate(c):
        w = f"{what} corner {k}"
        if not isinstance(x, dict) or not isinstance(x.get("linked"), bool):
            raise ValueError(f"{w}: linked must be true or false")
        if x["linked"]:
            _obj(x, w, {"linked"})
            out.append(cg.LINKED)
        else:
            _obj(x, w, {"linked", "du", "dv", "h", "source"})
            out.append(
                cg.Corner(
                    False,
                    _num(x, "du", w),
                    _num(x, "dv", w),
                    _num(x, "h", w),
                    _geometry_source(x, w),
                )  # fmt: skip
            )
    if all(k.linked for k in out):
        raise ValueError(f"{what}: corners are written only when one is unlinked")
    return (out[0], out[1], out[2], out[3])


def _parse_nudge(x: Any) -> cg.Nudge:
    _obj(x, "nudge", {"frame_id", "u", "v", "corner", "dx", "dy"})
    u, v = _int(x, "u", "nudge"), _int(x, "v", "nudge")
    corner = x["corner"]
    if corner is not None and (
        isinstance(corner, bool) or not isinstance(corner, int) or not 0 <= corner <= 3
    ):
        raise ValueError(f"nudge ({u}, {v}): corner must be null or 0..3")
    what = f"nudge ({u}, {v})"
    return cg.Nudge(
        _str(x, "frame_id", what), u, v, corner, _num(x, "dx", what), _num(x, "dy", what)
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


def _parse_cell(c: Any, frames: dict[str, SourceFrame], schema: int) -> CellRecord:
    if schema == 1:
        c = _cell_from_schema_1(c)
    _obj(
        c,
        "cell",
        {"u", "v", "terrain", "flags", "ignore", "source", "notes", "validated", "evidence"},
        frozenset({"hill", "corners"}) if schema >= 3 else frozenset({"hill"}),
    )
    u, v = _int(c, "u", "cell"), _int(c, "v", "cell")
    what = f"cell ({u}, {v})"
    try:
        tile = Tile.from_dict({k: c[k] for k in ("terrain", "flags", "ignore")}, what)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    src = c["source"]
    has_hill = "hill" in c
    _obj(src, f"{what} source", {"terrain", "flags", "ignore", "hill"} if has_hill else _AXES)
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
    if (tile.terrain == HILL) != has_hill:
        raise ValueError(f"{what}: the hill attribute goes with terrain hill, and only with it")
    if not isinstance(c["validated"], bool):
        raise ValueError(f"{what}: validated must be true or false")
    evidence = tuple(_parse_evidence(e, what, frames, schema) for e in _list(c, "evidence", what))
    seen = [e.frame_id for e in evidence]
    if len(set(seen)) != len(seen):
        raise ValueError(f"{what}: a frame gives evidence twice")
    return CellRecord(
        u=u,
        v=v,
        terrain=tile.terrain,
        flags=tile.flags,
        ignore=tile.ignore,
        terrain_source=cast(Source, src["terrain"]),
        flags_source=cast(Source, src["flags"]),
        ignore_source=cast(Source, src["ignore"]),
        hill=hill,
        hill_source=cast(Source, src["hill"]) if has_hill else None,
        notes=_str(c, "notes", what),
        validated=c["validated"],
        evidence=evidence,
        corners=_parse_corners(c["corners"], what) if "corners" in c else None,
    )


_AXES = {"terrain", "flags", "ignore"}


def _cell_from_schema_1(c: Any) -> Any:
    """A schema 1 cell (``class``, ``source.class``, string labels) as a schema 2 one, through
    ``cell_labels.tile_of_class``. Anything malformed is passed on for `_parse_cell` to refuse."""
    _obj(
        c,
        "cell",
        {"u", "v", "class", "source", "notes", "validated", "evidence"},
        frozenset({"hill"}),
    )
    cls = c["class"]
    _check_member(cls, MAP_CLASSES, "class")
    if not isinstance(c["source"], dict) or "class" not in c["source"]:
        raise ValueError("cell: source must give the class source")
    tile = tile_of_class(cls)
    out = {k: c[k] for k in ("u", "v", "notes", "validated", "evidence")}
    out.update(terrain=tile.terrain, flags=list(tile.flags), ignore=tile.ignore)
    out["source"] = {a: c["source"]["class"] for a in _AXES}
    if "hill" in c:
        out["hill"] = c["hill"]
        out["source"]["hill"] = c["source"].get("hill")
    return out


def _parse_evidence(
    e: Any, what: str, frames: dict[str, SourceFrame], schema: int
) -> FrameEvidence:
    _obj(e, f"{what} evidence", {"frame_id", "label", "detector", "confidence"})
    fid = _str(e, "frame_id", what)
    if fid not in frames:
        raise ValueError(f"{what}: evidence from frame {fid!r}, which the map does not list")
    raw = e["label"]
    label: Tile | None = None
    if raw is not None:
        if schema == 1:
            _check_member(_str(e, "label", what), LABEL_CLASSES, "label")
            label = tile_of_class(raw)
        else:
            label = Tile.from_dict(raw, f"{what} label")
        if frames[fid].labels is None:
            raise ValueError(f"{what}: label from frame {fid!r}, which has no label file")
    det = _str(e, "detector", what, null=True)
    conf = e["confidence"]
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


def _unanimous(values: Iterable[Any]) -> Any | None:
    s = set(values)
    return next(iter(s)) if len(s) == 1 else None


def _detected_tile(evidence: Sequence[FrameEvidence]) -> Tile | None:
    """The tile every known detector label of the frames stands for, None if none or they differ."""
    claims = [detected_tile(e.detector) for e in evidence if e.detector not in (None, UNKNOWN)]
    return _unanimous(c for c in claims if c is not None)


def _derived_tile(evidence: Sequence[FrameEvidence]) -> tuple[Tile, Source]:
    """Steps 3 and 4 of the module docstring: the tile from the labels, else the detector."""
    labels = [e.label for e in evidence if e.label is not None]
    detected = _detected_tile(evidence)
    if labels:
        label = _unanimous(labels)
        if label is None:
            return BLANK, "human"
        return label, "both" if detected == label else "human"
    return detected or BLANK, "detector"


def _edited_axes(rec: CellRecord) -> set[str]:
    """The axes a person set on the map: a non-detector source whose value its own evidence
    would not give."""
    derived, _ = _derived_tile(rec.evidence)
    sources = {
        "terrain": rec.terrain_source,
        "flags": rec.flags_source,
        "ignore": rec.ignore_source,
    }
    return {
        a
        for a, src in sources.items()
        if src != "detector" and getattr(rec, a) != getattr(derived, a)
    }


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
    labels: Mapping[str, Mapping[Cell, Tile]],
    detections: Mapping[str, CellClassification],
    existing: BoardMap | None = None,
    slopes: Mapping[str, Mapping[Cell, str]] | None = None,
    vertices: Mapping[cg.Vertex, cg.VertexPoint] | None = None,
    geometry_detector: GeometryDetectorRef | None = None,
) -> BoardMap:
    """Merge per-frame labels and detections into a board map (no file access).

    ``vertices`` are the detector's vertex table (`cell_geometry.detect_vertices`), None when no
    frame was measured: then ``existing``'s vertices are kept as they are. Otherwise the human
    vertices of ``existing`` are kept and its detector vertices replaced. Every cell's corners
    and the nudges of ``existing`` are always kept.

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
        tile, source = _derived_tile(ev)
        rec = CellRecord(
            key[0],
            key[1],
            tile.terrain,
            tile.flags,
            tile.ignore,
            source,
            source,
            source,
            evidence=ev,
        )
        if prev is not None:
            rec = replace(
                rec,
                hill=prev.hill,
                hill_source=prev.hill_source,
                notes=prev.notes,
                corners=prev.corners,
            )
            if prev.validated:
                rec = replace(
                    rec,
                    terrain=prev.terrain,
                    flags=prev.flags,
                    ignore=prev.ignore,
                    terrain_source=prev.terrain_source,
                    flags_source=prev.flags_source,
                    ignore_source=prev.ignore_source,
                    validated=True,
                )
            else:
                rec = _keep_edits(rec, prev, _detected_tile(ev))
            if rec.terrain != HILL:  # a hill attribute only stays with a hill
                rec = replace(rec, hill=None, hill_source=None)
        if rec.terrain == HILL:
            rec = _with_label_slope(rec, prev, _label_slope(slopes, key))
        cells.append(rec)
    if vertices is None and existing is not None:
        geometry_detector = existing.geometry_detector
    return BoardMap(
        profile=profile,
        frames=tuple(frames),
        cells=tuple(cells),
        detector=_detector_ref(detections),
        vertices=cg.merge_vertices(None if existing is None else existing.vertices, vertices),
        nudges=() if existing is None else existing.nudges,
        geometry_detector=geometry_detector,
    )


def _keep_edits(rec: CellRecord, prev: CellRecord, detected: Tile | None) -> CellRecord:
    """``rec`` with each axis a person set on ``prev`` kept; its source is ``both`` when the
    detector's tile has that value too."""
    for axis in sorted(_edited_axes(prev)):
        value = getattr(prev, axis)
        same = detected is not None and getattr(detected, axis) == value
        source: Source = "both" if same else "human"
        rec = replace(rec, **{axis: value, f"{axis}_source": source})
    return rec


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
    terrains: dict[str, int] = {}
    flags: dict[str, int] = {}
    for c in board.cells:
        classes[c.appearance] = classes.get(c.appearance, 0) + 1
        terrains[c.terrain] = terrains.get(c.terrain, 0) + 1
        for f in c.flags:
            flags[f] = flags.get(f, 0) + 1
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
        "terrains": dict(sorted(terrains.items())),
        "flags": dict(sorted(flags.items())),
        "ignored": sum(1 for c in board.cells if c.ignore),
        "classes": dict(
            sorted(classes.items())
        ),  # the cells-1 appearance view (`CellRecord.appearance`)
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
    geometry: bool = True,
    geometry_config: cg.GeometryConfig | None = None,
) -> BoardMap:
    """Build a board map from a calibration profile (``profile``, relative to ``root``), label
    files of that profile, and, with ``detect``, the cell classifier run on each frame. With
    ``detect`` and ``geometry``, each frame's overlay geometry is measured too
    (`cell_geometry.measure_frame`) and merged into the vertex table.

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
    measured: list[cg.FrameGeometry] = []
    gcfg = geometry_config or cg.GeometryConfig()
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
            if geometry:
                measured.append(cg.measure_frame(image, frame, gcfg))
    vertices = cg.detect_vertices(measured) if measured else None
    geometry_ref = GeometryDetectorRef(cg.VERSION, gcfg.to_dict()) if measured else None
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
    labels = {fid: {(c.u, c.v): c.tile for c in lf.cells} for fid, lf in by_frame.items()}
    slopes = {
        fid: {(c.u, c.v): c.slope for c in lf.cells if c.slope is not None}
        for fid, lf in by_frame.items()
    }
    board = merge_board_map(
        profile, frames, labels, detections, existing, slopes, vertices, geometry_ref
    )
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
