"""The board map of the EXP-007 session (experiments/evidence/exp-007/calibration-session.json),
merged from its seven label files and the packaged cell model run on its eight frames.

The label-only counts are exact (they depend on the label files only). The detector counts carry
a tolerance, so a different OpenCV build or platform still passes.
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest

from tvw_solver.perception import BoardCalibration
from tvw_solver.perception.board_map import (
    BoardMap,
    build_board_map,
    conflicting_cells,
    merge_summary,
)
from tvw_solver.perception.cell_labels import LabelFile, Tile, detected_tile, load_labels
from tvw_solver.perception.cells import CellClassifierConfig, candidate_cells

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments" / "evidence" / "exp-007"
PROFILE = "experiments/evidence/exp-007/calibration-session.json"
SESSION = (
    "pan-001",
    "pan-mid-003",
    "pan-mid-004",
    "zoom-ladder-005",
    "zoom-ladder-009",
    "zoom-ladder-013",
    "zoom-ladder-020",
)

pytestmark = pytest.mark.skipif(
    not (ROOT / PROFILE).is_file()
    or not all((EXP / "labels" / f"{n}.json").is_file() for n in (*SESSION, "pan-mid-009")),
    reason="EXP-007 evidence not present",
)


@cache
def _labels() -> tuple[LabelFile, ...]:
    return tuple(load_labels(EXP / "labels" / f"{n}.json") for n in SESSION)


@cache
def _map() -> BoardMap:
    return build_board_map(ROOT, PROFILE, _labels())


@cache
def _labels_only() -> BoardMap:
    return build_board_map(ROOT, PROFILE, _labels(), detect=False)


def test_the_map_records_the_profile_and_its_source_frames() -> None:
    board = _map()
    cal = BoardCalibration.load(ROOT / PROFILE)
    assert board.profile == PROFILE
    assert [f.frame_id for f in board.frames] == list(cal.frames)
    for f in board.frames:
        assert f.content_hash == cal.frames[f.frame_id].content_hash
        assert f.image == cal.frames[f.frame_id].path and f.detected
        expected = None if f.frame_id == "pan-mid-002" else f"{EXP.name}/labels/{f.frame_id}.json"
        assert f.labels == (None if expected is None else f"experiments/evidence/{expected}")
    assert board.detector is not None and board.detector.detector_version == "cells-1"


def test_every_candidate_and_labelled_cell_is_in_the_map() -> None:
    board = _map()
    cal = BoardCalibration.load(ROOT / PROFILE)
    cfg = CellClassifierConfig()
    expected = {c for fc in cal.frames.values() for c in candidate_cells(fc, cfg)}
    expected |= {(c.u, c.v) for lf in _labels() for c in lf.cells}
    assert {(c.u, c.v) for c in board.cells} == expected
    for c in board.cells:
        assert c.evidence  # every cell is seen in at least one frame
    pan_mid_002 = sum(1 for c in board.cells for e in c.evidence if e.frame_id == "pan-mid-002")
    assert pan_mid_002 > 0 and all(
        e.label is None for c in board.cells for e in c.evidence if e.frame_id == "pan-mid-002"
    )


def test_the_labels_alone_agree() -> None:
    board = _labels_only()
    s = merge_summary(board)
    assert s["cells"] == 546 and s["labelled_cells"] == 546
    assert s["cells_in_several_frames"] == 428
    # Schema 1 had one label conflict, (23, 5): other in one frame, dark-terrain in another. Both
    # load as unknown terrain (for review), so the tiles agree.
    assert s["conflicts"] == {"labels": 0, "detector": 0, "label-detector": 0}
    assert conflicting_cells(board) == []
    cell = board.get(23, 5)
    assert cell is not None and cell.tile == Tile() and len(cell.evidence) == 2
    assert {e.frame_id for e in cell.evidence} == {"zoom-ladder-009", "zoom-ladder-013"}


def test_merging_reports_agreement_and_conflicts() -> None:
    s = merge_summary(_map())
    assert s["cells"] >= 5000 and s["labelled_cells"] == 546
    assert s["detected_cells"] == s["cells"]
    assert s["conflicts"]["labels"] == 0
    # EXP-007: 487 agreeing cells, 68 conflicting (35 detector, 38 label-detector).
    assert s["agreeing_cells"] >= 487 - 15
    assert s["conflicting_cells"] <= 68 + 15
    assert 0 < s["conflicts"]["detector"] <= 35 + 15
    assert 0 < s["conflicts"]["label-detector"] <= 38 + 15
    for c in conflicting_cells(_map(), ["label-detector"]):
        assert c.labels and c.detector_claims


def test_human_labels_take_precedence() -> None:
    for c in _map().cells:
        labels = set(c.labels)
        if len(labels) == 1:
            assert c.tile == next(iter(labels)) and c.terrain_source in ("human", "both")
            claims = {detected_tile(d) for d in c.detector_claims}
            assert (c.terrain_source == "both") == (claims == labels)
        elif not labels:
            assert c.terrain_source == "detector"


def test_the_map_round_trips(tmp_path: Path) -> None:
    board = _map()
    path = tmp_path / "exp-007.board-map.json"
    board.save(path)
    assert BoardMap.load(path) == board
    assert json.loads(path.read_text(encoding="utf-8"))["kind"] == "tvw-board-map"


def test_rebuilding_keeps_validated_cells_and_edits() -> None:
    board = _map()
    conflict = conflicting_cells(board, ["label-detector"])[0]
    detector_only = next(
        c for c in board.cells if not c.labels and set(c.detector_claims) == {"dark-terrain"}
    )
    edited = board.edit(conflict.u, conflict.v, ignore=True, validated=True)
    edited = edited.edit(detector_only.u, detector_only.v, terrain="hill", notes="owner: a hill")
    again = build_board_map(ROOT, PROFILE, _labels(), existing=edited)
    v = again.get(conflict.u, conflict.v)
    h = again.get(detector_only.u, detector_only.v)
    assert v is not None and (v.ignore, v.validated) == (True, True)
    assert v.evidence == conflict.evidence  # the evidence is rebuilt, the same
    assert h is not None and (h.terrain, h.notes) == ("hill", "owner: a hill")
    assert h.hill is not None and h.hill.slope == "unknown"
    untouched = [c for c in again.cells if (c.u, c.v) not in {(v.u, v.v), (h.u, h.v)}]
    assert untouched == [c for c in board.cells if (c.u, c.v) not in {(v.u, v.v), (h.u, h.v)}]


def test_labels_of_another_profile_or_a_changed_frame_are_refused() -> None:
    other = load_labels(EXP / "labels" / "pan-mid-009.json")
    with pytest.raises(ValueError, match="labels of profile"):
        build_board_map(ROOT, PROFILE, [*_labels(), other], detect=False)
    changed = replace(_labels()[0], content_hash="sha256:" + "0" * 64)
    with pytest.raises(ValueError, match="content hash"):
        build_board_map(ROOT, PROFILE, [changed], detect=False)
