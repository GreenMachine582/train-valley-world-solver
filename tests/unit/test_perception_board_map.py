"""The board map on small synthetic cases: merging, precedence, conflicts, edits, rebuilds, the
file schema, and an end-to-end build from files (cell_synth frames)."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from cell_synth import SYNTH_CELLS, layout, render

from tvw_solver.detect_cli import EXIT_ERROR, EXIT_FOUND, main
from tvw_solver.perception import BoardCalibration
from tvw_solver.perception.board_map import (
    BoardMap,
    SourceFrame,
    build_board_map,
    conflicting_cells,
    merge_board_map,
    merge_summary,
)
from tvw_solver.perception.cell_labels import Tile, load_labels, tile_of_class
from tvw_solver.perception.cells import (
    DETECTOR_VERSION,
    FEATURES,
    UNKNOWN,
    CellClassification,
    CellClassifierConfig,
    CellObservation,
    CellProvenance,
    candidate_cells,
    cell_features,
    fit_cell_model,
)
from tvw_solver.perception.filters import save_rgb

Cell = tuple[int, int]
PROFILE = "session/calibration.json"


def _det(
    frame_id: str, cells: dict[Cell, tuple[str, float]], model_id: str = "sha256:m"
) -> CellClassification:
    obs = tuple(
        CellObservation(u, v, lab, "plain-ground" if lab == UNKNOWN else lab, conf, 1.0, ())
        for (u, v), (lab, conf) in sorted(cells.items())
    )
    prov = CellProvenance(
        frame_id, None, f"sha256:{frame_id}", {}, DETECTOR_VERSION, model_id, FEATURES,
        CellClassifierConfig(), "0",
    )  # fmt: skip
    return CellClassification(obs, prov)


def _frames(*ids: str) -> list[SourceFrame]:
    return [SourceFrame(f, f"{f}.png", f"sha256:{f}", f"{f}.json", True) for f in ids]


def _merge(
    labels: dict[str, dict[Cell, str]],
    detections: dict[str, dict[Cell, tuple[str, float]]],
    existing: BoardMap | None = None,
) -> BoardMap:
    dets = {f: _det(f, c) for f, c in detections.items()}
    tiles = {f: {k: tile_of_class(cls) for k, cls in m.items()} for f, m in labels.items()}
    return merge_board_map(PROFILE, _frames("a", "b"), tiles, dets, existing)


def _sources(rec: Any) -> tuple[str, str, str]:
    return rec.terrain_source, rec.flags_source, rec.ignore_source


def _cell(board: BoardMap, u: int, v: int) -> Any:
    rec = board.get(u, v)
    assert rec is not None
    return rec


# -- merging -----------------------------------------------------------------------------------


def test_a_label_takes_precedence_over_the_detector_and_the_disagreement_is_recorded() -> None:
    board = _merge({"a": {(0, 0): "plain-ground"}}, {"a": {(0, 0): ("red-tile", 0.9)}})
    rec = _cell(board, 0, 0)
    assert (rec.appearance, _sources(rec)) == ("plain-ground", ("human",) * 3)
    assert rec.conflicts() == ("label-detector",)
    assert rec.evidence[0].to_dict() == {
        "frame_id": "a", "detector": "red-tile", "confidence": 0.9,
        "label": {"terrain": "ground", "flags": [], "ignore": False},
    }  # fmt: skip


def test_a_label_the_detector_agrees_with_has_source_both() -> None:
    board = _merge(
        {"a": {(0, 0): "object"}},
        {"a": {(0, 0): ("object", 0.8)}, "b": {(0, 0): (UNKNOWN, 0.4)}},
    )
    rec = _cell(board, 0, 0)
    assert (rec.appearance, _sources(rec)) == ("object", ("both",) * 3)
    assert rec.tile == Tile("unknown", (), True)
    assert rec.agreements() == 1 and rec.conflicts() == ()
    assert [e.frame_id for e in rec.evidence] == ["a", "b"]


def test_labels_that_differ_between_frames_give_unknown_and_a_conflict() -> None:
    board = _merge({"a": {(1, 2): "red-tile"}, "b": {(1, 2): "object"}}, {})
    rec = _cell(board, 1, 2)
    assert (rec.tile, _sources(rec)) == (Tile(), ("human",) * 3)
    assert rec.conflicts() == ("labels",)
    assert conflicting_cells(board) == [rec]
    assert conflicting_cells(board, ["detector"]) == []


def test_without_labels_the_detectors_known_claims_decide() -> None:
    board = _merge(
        {},
        {
            "a": {(0, 0): ("object", 0.9), (1, 0): ("object", 0.9), (2, 0): (UNKNOWN, 0.3)},
            "b": {(0, 0): (UNKNOWN, 0.3), (1, 0): ("red-tile", 0.7), (2, 0): (UNKNOWN, 0.2)},
        },
    )
    assert (_cell(board, 0, 0).appearance, _sources(_cell(board, 0, 0))) == (
        "object", ("detector",) * 3,
    )  # fmt: skip
    assert _cell(board, 1, 0).tile == Tile()
    assert _cell(board, 1, 0).conflicts() == ("detector",)
    assert _cell(board, 2, 0).tile == Tile() and _cell(board, 2, 0).conflicts() == ()


def test_other_agrees_with_unknown_and_conflicts_with_any_known_claim() -> None:
    board = _merge(
        {"a": {(0, 0): "other", (1, 0): "other"}},
        {"a": {(0, 0): (UNKNOWN, 0.3), (1, 0): ("plain-ground", 0.9)}},
    )
    assert _cell(board, 0, 0).tile == Tile()
    assert _cell(board, 0, 0).agreements() == 1 and _cell(board, 0, 0).conflicts() == ()
    assert _cell(board, 1, 0).conflicts() == ("label-detector",)


def test_summary_counts_agreements_and_conflicts() -> None:
    board = _merge(
        {"a": {(0, 0): "object", (1, 0): "object"}, "b": {(1, 0): "red-tile"}},
        {"a": {(0, 0): ("object", 0.9), (2, 0): ("object", 0.9)}, "b": {(2, 0): ("red-tile", 0.8)}},
    )
    s = merge_summary(board)
    assert s["cells"] == 3 and s["labelled_cells"] == 2 and s["detected_cells"] == 2
    assert s["agreeing_cells"] == 1 and s["conflicting_cells"] == 2
    assert s["conflicts"] == {"labels": 1, "detector": 1, "label-detector": 0}


def test_merge_refuses_evidence_from_frames_that_are_not_sources() -> None:
    with pytest.raises(ValueError, match="not a source frame"):
        _merge({"c": {(0, 0): "object"}}, {})
    with pytest.raises(ValueError, match="unknown class"):
        _merge({"a": {(0, 0): "swamp"}}, {})


def test_merge_refuses_detections_from_different_models() -> None:
    dets = {"a": _det("a", {(0, 0): ("object", 0.9)}), "b": _det("b", {}, model_id="sha256:n")}
    with pytest.raises(ValueError, match="different detectors"):
        merge_board_map(PROFILE, _frames("a", "b"), {}, dets)


# -- edits and rebuilds ------------------------------------------------------------------------


def test_edits_set_human_axes_and_keep_the_hill_attribute_with_the_hill_terrain() -> None:
    board = _merge({}, {"a": {(0, 0): ("dark-terrain", 0.7)}})
    board = board.edit(0, 0, terrain="hill", notes="ramp seen in game?").edit(0, 0, slope="u+")
    rec = _cell(board, 0, 0)
    assert (rec.terrain, rec.terrain_source, rec.hill.slope, rec.hill_source) == (
        "hill", "human", "u+", "human",
    )  # fmt: skip
    assert rec.flags_source == "detector"  # only the axis that was edited is human
    assert rec.evidence  # an edit keeps the evidence
    assert _cell(board.edit(0, 0, terrain="ground"), 0, 0).hill is None
    flagged = _cell(board.edit(0, 0, flags=["blocked", "locked"], ignore=True), 0, 0)
    assert (flagged.flags, flagged.ignore, flagged.flags_source) == (
        ("locked", "blocked"), True, "human",
    )  # fmt: skip
    with pytest.raises(ValueError, match="not a hill"):
        board.edit(0, 0, terrain="ground").edit(0, 0, slope="v-")
    with pytest.raises(ValueError, match="unknown terrain"):
        board.edit(0, 0, terrain="swamp")
    with pytest.raises(ValueError, match="unknown flag"):
        board.edit(0, 0, flags=["haunted"])
    # A cell with no evidence can be added by hand.
    assert _cell(board.edit(9, 9, terrain="ground"), 9, 9).evidence == ()


def test_rebuilding_keeps_validated_cells_and_human_edits() -> None:
    labels = {"a": {(0, 0): "plain-ground", (1, 0): "plain-ground", (2, 0): "red-tile"}}
    first = _merge(labels, {"a": {(3, 0): ("dark-terrain", 0.7)}})
    edited = (
        first.edit(0, 0, ignore=True, validated=True)  # validated against its label
        .edit(3, 0, terrain="hill", slope="v-", notes="steep")  # a map edit, not validated
        .edit(1, 0, notes="check by day")
    )
    changed = {"a": {(0, 0): "red-tile", (1, 0): "object", (2, 0): "object"}}
    again = _merge(changed, {"a": {(3, 0): ("dark-terrain", 0.6)}}, existing=edited)
    v = _cell(again, 0, 0)
    assert (v.terrain, v.flags, v.ignore, v.validated) == ("ground", (), True, True)
    assert v.evidence[0].label == tile_of_class("red-tile")
    assert v.conflicts() == ()  # one label, no detector claim
    h = _cell(again, 3, 0)
    assert (h.terrain, h.hill.slope, h.notes) == ("hill", "v-", "steep")
    assert (h.terrain_source, h.flags_source) == ("human", "detector")
    assert h.evidence[0].confidence == 0.6  # evidence is refreshed
    # Tiles that came from labels follow the labels; notes stay.
    assert (_cell(again, 1, 0).appearance, _cell(again, 1, 0).notes) == ("object", "check by day")
    assert _cell(again, 2, 0).appearance == "object"


def test_a_conflict_resolved_in_the_labels_is_picked_up_on_rebuild() -> None:
    first = _merge({"a": {(0, 0): "red-tile"}, "b": {(0, 0): "object"}}, {})
    assert _cell(first, 0, 0).tile == Tile()
    again = _merge({"a": {(0, 0): "object"}, "b": {(0, 0): "object"}}, {}, existing=first)
    assert _cell(again, 0, 0).appearance == "object"


def test_rebuild_refuses_a_map_of_another_profile() -> None:
    other = merge_board_map("elsewhere.json", _frames("a"), {}, {})
    with pytest.raises(ValueError, match="profile"):
        _merge({}, {}, existing=other)


# -- the file ----------------------------------------------------------------------------------


def _sample() -> BoardMap:
    board = _merge(
        {"a": {(0, 0): "plain-ground", (1, 0): "other"}},
        {"a": {(0, 0): ("plain-ground", 0.91234567)}, "b": {(2, 3): ("object", 0.7)}},
    )
    return board.edit(2, 3, terrain="hill", notes="n").edit(0, 0, validated=True)


def test_a_map_round_trips_through_json(tmp_path: Path) -> None:
    board = _sample()
    assert BoardMap.from_dict(json.loads(json.dumps(board.to_dict()))) == board
    path = tmp_path / "maps" / "map.json"
    board.save(path)
    loaded = BoardMap.load(path)
    assert loaded == board
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["kind"] == "tvw-board-map" and d["schema"] == 3 and d["profile"] == PROFILE
    assert d["vertices"] == [] and d["nudges"] == [] and d["geometry_detector"] is None
    assert [f["frame_id"] for f in d["frames"]] == ["a", "b"]
    hill = next(c for c in d["cells"] if c["terrain"] == "hill")
    assert hill["hill"] == {"slope": "unknown"} and hill["source"] == {
        "terrain": "human", "flags": "detector", "ignore": "detector", "hill": "human",
    }  # fmt: skip
    assert hill["flags"] == [] and hill["ignore"] is True


Mutation = Callable[[dict[str, Any]], None]


def _set(path: tuple[Any, ...], value: Any) -> Mutation:
    def f(d: dict[str, Any]) -> None:
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = value

    return f


def _drop(path: tuple[Any, ...]) -> Mutation:
    def f(d: dict[str, Any]) -> None:
        for k in path[:-1]:
            d = d[k]
        del d[path[-1]]

    return f


def _dup_cell(d: dict[str, Any]) -> None:
    d["cells"].append(copy.deepcopy(d["cells"][0]))


def _dup_frame(d: dict[str, Any]) -> None:
    d["frames"].append(copy.deepcopy(d["frames"][0]))


def _hill(d: dict[str, Any]) -> int:
    return next(i for i, c in enumerate(d["cells"]) if c["terrain"] == "hill")


BAD: dict[str, tuple[Mutation, str]] = {
    "kind": (_set(("kind",), "tvw-cell-labels"), "not a tvw-board-map"),
    "schema": (_set(("schema",), 4), "not a tvw-board-map"),
    "extra key": (_set(("extra",), 1), "unknown keys extra"),
    "missing key": (_drop(("frames",)), "missing frames"),
    "unknown terrain": (_set(("cells", 0, "terrain"), "swamp"), "unknown terrain"),
    "unknown flag": (_set(("cells", 0, "flags"), ["haunted"]), "unknown flag"),
    "flag twice": (_set(("cells", 0, "flags"), ["locked", "locked"]), "given twice"),
    "ignore not bool": (_set(("cells", 0, "ignore"), "yes"), "ignore must be"),
    "class in schema 2": (_set(("cells", 0, "class"), "object"), "unknown keys class"),
    "u not int": (_set(("cells", 0, "u"), 1.5), "u must be an integer"),
    "u bool": (_set(("cells", 0, "u"), True), "u must be an integer"),
    "validated not bool": (_set(("cells", 0, "validated"), "yes"), "validated must be"),
    "bad source": (_set(("cells", 0, "source", "terrain"), "guess"), "unknown terrain source"),
    "cell extra key": (_set(("cells", 0, "colour"), "red"), "unknown keys colour"),
    "duplicate cell": (_dup_cell, "listed twice"),
    "duplicate frame": (_dup_frame, "frame is listed twice"),
    "evidence frame": (_set(("cells", 0, "evidence", 0, "frame_id"), "z"), "does not list"),
    "evidence label": (
        _set(("cells", 0, "evidence", 0, "label"), "swamp"),
        "expected an object with terrain",
    ),
    "evidence label terrain": (
        _set(("cells", 0, "evidence", 0, "label"), {"terrain": "swamp", "flags": []}),
        "unknown terrain",
    ),
    "evidence empty": (
        _set(
            ("cells", 0, "evidence", 0),
            {"frame_id": "a", "label": None, "detector": None, "confidence": None},
        ),
        "says nothing",
    ),  # fmt: skip
    "confidence alone": (_set(("cells", 0, "evidence", 0, "detector"), None), "go together"),
    "confidence range": (_set(("cells", 0, "evidence", 0, "confidence"), 1.5), "in 0..1"),
    "detector unlisted": (
        _set(("frames", 0, "detected"), False),
        "which was not detected",
    ),
    "no detector": (_set(("detector",), None), "names no detector"),
    "detector config": (_set(("detector", "config", "typo"), 1), "unknown cell classifier"),
    "labels unlisted": (_set(("frames", 0, "labels"), None), "has no label file"),
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_bad_documents_are_refused(case: str) -> None:
    mutate, message = BAD[case]
    d = _sample().to_dict()
    mutate(d)
    with pytest.raises(ValueError, match=message):
        BoardMap.from_dict(d)


def test_the_hill_attribute_and_the_hill_terrain_go_together() -> None:
    d = _sample().to_dict()
    i = _hill(d)
    no_attr = copy.deepcopy(d)
    del no_attr["cells"][i]["hill"]
    with pytest.raises(ValueError, match="unknown keys hill|hill attribute"):
        BoardMap.from_dict(no_attr)
    del no_attr["cells"][i]["source"]["hill"]
    with pytest.raises(ValueError, match="hill attribute"):
        BoardMap.from_dict(no_attr)
    bad_slope = copy.deepcopy(d)
    bad_slope["cells"][i]["hill"]["slope"] = "up"
    with pytest.raises(ValueError, match="unknown slope"):
        BoardMap.from_dict(bad_slope)
    not_hill = copy.deepcopy(d)
    not_hill["cells"][i]["terrain"] = "ground"
    with pytest.raises(ValueError, match="hill attribute"):
        BoardMap.from_dict(not_hill)


def test_a_schema_1_map_loads_through_the_mapping(tmp_path: Path) -> None:
    ev = {"frame_id": "a", "label": "padlock-tile", "detector": "object", "confidence": 0.5}
    cell = {"u": 0, "v": 0, "class": "object", "source": {"class": "both"}, "notes": "",
            "validated": True, "evidence": [ev]}  # fmt: skip
    hill = {"u": 1, "v": 0, "class": "hill", "hill": {"slope": "u+"},
            "source": {"class": "human", "hill": "human"}, "notes": "n", "validated": False,
            "evidence": []}  # fmt: skip
    old = _sample().to_dict()
    for k in ("vertices", "nudges", "geometry_detector"):  # schema 3 only
        del old[k]
    old.update(schema=1, cells=[cell, hill])
    board = BoardMap.from_dict(old)
    first, second = _cell(board, 0, 0), _cell(board, 1, 0)
    assert (first.tile, _sources(first), first.validated) == (
        Tile("unknown", (), True), ("both",) * 3, True,
    )  # fmt: skip
    assert first.evidence[0].label == Tile("unknown", ("locked",))
    assert (second.terrain, second.hill.slope, second.hill_source) == ("hill", "u+", "human")
    assert board.to_dict()["schema"] == 3  # written as schema 3
    assert board.vertices == {} and board.nudges == ()
    assert BoardMap.from_dict(board.to_dict()) == board
    old["cells"][0]["class"] = "swamp"
    with pytest.raises(ValueError, match="unknown class"):
        BoardMap.from_dict(old)


def test_load_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "m.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match=r"m\.json: not a tvw-board-map"):
        BoardMap.load(path)


# -- building from files -----------------------------------------------------------------------


@pytest.fixture
def session(tmp_path: Path) -> dict[str, Any]:
    """A synthetic frame, its one-frame calibration profile, a model fitted on another
    synthetic board, and a label file for a few cells of the frame."""
    cells = layout(3)
    img, frame = render(cells, 3)
    (tmp_path / "session").mkdir()
    save_rgb(tmp_path / "session" / "f.png", img)
    frame = replace(frame, frame_id="f", path="session/f.png")
    cal = BoardCalibration()
    cal.frames["f"] = frame
    cal.reference_id = cal.last_good_id = "f"
    cal.save(tmp_path / PROFILE)
    train = layout(4)
    timg, tframe = render(train, 4)
    todo = candidate_cells(tframe, SYNTH_CELLS)
    model = fit_cell_model(
        cell_features(timg, tframe, todo, SYNTH_CELLS), [train[c] for c in todo], SYNTH_CELLS
    )
    model.save(tmp_path / "model.json")
    labelled = candidate_cells(frame, SYNTH_CELLS)[:5]
    labels = {
        "kind": "tvw-cell-labels", "schema": 1, "frame_id": "f", "image": "session/f.png",
        "content_hash": frame.content_hash,
        "calibration": {"profile": PROFILE, "frame_id": "f"}, "split": "train",
        "cells": [{"u": u, "v": v, "class": "other" if i == 0 else cells[(u, v)]}
                  for i, (u, v) in enumerate(labelled)],
    }  # fmt: skip
    (tmp_path / "session" / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    (tmp_path / "cells.json").write_text(json.dumps(SYNTH_CELLS.to_dict()), encoding="utf-8")
    return {"root": tmp_path, "cells": cells, "model": model, "labelled": labelled}


def test_build_from_files_merges_labels_and_detections(session: dict[str, Any]) -> None:
    root = session["root"]
    lf = load_labels(root / "session" / "labels.json")
    board = build_board_map(root, PROFILE, [lf], model=session["model"], config=SYNTH_CELLS)
    assert board.frames == (
        SourceFrame("f", "session/f.png", lf.content_hash, "session/labels.json", True),
    )
    assert board.detector is not None and board.detector.model_id == session["model"].model_id
    first = _cell(board, *session["labelled"][0])
    assert first.tile == Tile() and first.terrain_source in ("human", "both")
    detected = [c for c in board.cells if not c.labels]
    right = sum(c.tile == tile_of_class(session["cells"][(c.u, c.v)]) for c in detected)
    assert right / len(detected) > 0.9
    labels_only = build_board_map(root, PROFILE, [lf], detect=False)
    assert len(labels_only.cells) == 5 and labels_only.detector is None


def test_build_refuses_labels_of_another_frame_or_profile(session: dict[str, Any]) -> None:
    root = session["root"]
    lf = load_labels(root / "session" / "labels.json")
    with pytest.raises(ValueError, match="labels of profile"):
        build_board_map(root, PROFILE, [replace(lf, profile="x.json")])
    with pytest.raises(ValueError, match="content hash"):
        build_board_map(root, PROFILE, [replace(lf, content_hash="sha256:0")])
    with pytest.raises(ValueError, match="two label files"):
        build_board_map(root, PROFILE, [lf, lf], detect=False)
    with pytest.raises(ValueError, match="no frame"):
        build_board_map(root, PROFILE, [], frame_ids=["g"])


def test_cli_writes_a_map_and_keeps_human_work(
    session: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    root = session["root"]
    out = root / "out" / "map.json"
    args = ["board-map", PROFILE, str(root / "session" / "labels.json"), "--root", str(root),
            "--model", str(root / "model.json"), "--cell-config", str(root / "cells.json"),
            "--out", str(out)]  # fmt: skip
    assert main(args) == EXIT_FOUND
    printed = json.loads(capsys.readouterr().out)
    board = BoardMap.load(out)
    assert printed["cells"] == len(board.cells) and printed["labelled_cells"] == 5
    u, v = session["labelled"][1]
    board.edit(u, v, terrain="hill", validated=True).save(out)
    assert main([*args, "--existing", str(out)]) == EXIT_FOUND
    capsys.readouterr()
    assert _cell(BoardMap.load(out), u, v).terrain == "hill"
    assert main([*args[:-2], "--out", str(out), "--frame", "nope"]) == EXIT_ERROR
