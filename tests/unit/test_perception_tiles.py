"""The tile taxonomy (terrain, flags, ignore): the schema 1 mapping, schema 2 round trips of
every committed label file, and the tile view of the evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tvw_solver.detect_cli import EXIT_FOUND, main
from tvw_solver.perception.cell_labels import (
    AXES,
    DETECTED_AXES,
    CellLabel,
    Tile,
    detected_tile,
    evaluate,
    evaluate_axes,
    legacy_class,
    load_labels,
    parse_labels,
    tile_of_class,
    undetectable,
)
from tvw_solver.perception.cells import CLASSES, UNKNOWN

ROOT = Path(__file__).resolve().parents[2]
LABELS = sorted((ROOT / "experiments" / "evidence" / "exp-007" / "labels").glob("*.json"))


def test_the_schema_1_mapping() -> None:
    assert tile_of_class("plain-ground") == Tile("ground")
    assert tile_of_class("padlock-tile") == Tile("unknown", ("locked",))
    assert tile_of_class("red-tile") == Tile("unknown", ("blocked",))
    assert tile_of_class("dark-terrain") == Tile("unknown") == tile_of_class("other")
    assert tile_of_class("object") == Tile("unknown", (), True)
    assert tile_of_class("hill") == Tile("hill")
    assert detected_tile(UNKNOWN) is None
    with pytest.raises(ValueError, match="unknown class"):
        tile_of_class("swamp")


def test_flags_are_kept_in_a_fixed_order_and_the_view_of_a_tile_is_a_class() -> None:
    assert Tile("ground", ("blocked", "locked")).flags == ("locked", "blocked")
    assert legacy_class(Tile("ground")) == "plain-ground"
    assert legacy_class(Tile("water", ("blocked",))) == "red-tile"
    assert legacy_class(Tile("cliff")) == "other" and legacy_class(Tile(), UNKNOWN) == UNKNOWN
    for cls in CLASSES:
        if cls != "dark-terrain":
            assert legacy_class(tile_of_class(cls)) == cls
    assert undetectable(Tile("hill")) and undetectable(Tile()) and undetectable(Tile("water"))
    assert undetectable(Tile("ground", ("locked",)))
    assert not undetectable(Tile("ground")) and not undetectable(Tile("unknown", (), True))


@pytest.mark.skipif(not LABELS, reason="EXP-007 labels not present")
@pytest.mark.parametrize("path", LABELS, ids=lambda p: p.stem)
def test_every_committed_schema_1_file_loads_and_round_trips_as_schema_2(path: Path) -> None:
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == 1
    lf = load_labels(path)
    assert lf.cells and all(c.cls in CLASSES or c.cls == "other" for c in lf.cells)
    doc = json.loads(lf.to_json())
    assert doc["schema"] == 2
    again = parse_labels(doc, path)
    assert [(c.u, c.v, c.tile, c.slope) for c in again.cells] == [
        (c.u, c.v, c.tile, c.slope) for c in lf.cells
    ]
    assert again.to_json() == lf.to_json()


def _cells(*specs: Tile) -> list[CellLabel]:
    return [CellLabel(i, 0, t.terrain, None, t.flags, t.ignore) for i, t in enumerate(specs)]


def test_axis_evaluation_scores_terrain_and_each_flag_separately() -> None:
    ground, locked, blocked = (
        Tile("ground"),
        Tile("unknown", ("locked",)),
        Tile("ground", ("blocked",)),
    )
    hidden, hill = Tile("unknown", (), True), Tile("hill")
    pairs = list(
        zip(
            _cells(ground, ground, locked, locked, blocked, hidden, hidden, hill, Tile("water")),
            [
                "plain-ground",
                "padlock-tile",
                "padlock-tile",
                UNKNOWN,
                "red-tile",
                "object",
                "plain-ground",
                "dark-terrain",
                UNKNOWN,
            ],  # fmt: skip
            strict=True,
        )
    )
    ev = evaluate_axes(pairs)
    c = ev.counts
    # ground: 3 truth (two ground, one ground+blocked), claimed on cells 0 and 6 (the hidden cell
    # is not scored), right on cell 0 only
    assert c["terrain:ground"] == {"support": 3, "predicted": 1, "tp": 1}
    assert c["flag:locked"] == {"support": 2, "predicted": 2, "tp": 1}  # ground 1 wrongly padlock
    assert c["flag:blocked"] == {"support": 1, "predicted": 1, "tp": 1}
    assert c["ignore"] == {"support": 2, "predicted": 1, "tp": 1}
    # unknown terrain: hill is hill, water is water; a flagged unknown is not visible
    assert c["terrain:unknown"] == {"support": 0, "predicted": 1, "tp": 0}
    assert c["terrain:hill"]["support"] == 1 and c["terrain:water"]["support"] == 1
    d = ev.to_dict()
    assert list(d["axes"]) == list(AXES) and d["cells"] == 9
    assert d["axes"]["terrain:ground"]["precision"] == 1.0
    assert d["axes"]["terrain:ground"]["recall"] == pytest.approx(0.3333, abs=1e-4)
    assert d["axes"]["terrain:hill"]["precision"] is None  # no detector class
    assert d["axes"]["flag:locked"]["recall"] == 0.5
    assert set(DETECTED_AXES) <= set(AXES)


def test_the_old_class_view_is_unchanged_by_the_mapping() -> None:
    lf = parse_labels(
        {
            "kind": "tvw-cell-labels",
            "schema": 1,
            "frame_id": "f",
            "image": "i.png",
            "content_hash": "sha256:0",
            "split": "test",
            "calibration": {"profile": "p.json", "frame_id": "f"},
            "cells": [{"u": 0, "v": 0, "class": "dark-terrain"}, {"u": 1, "v": 0, "class": "hill"}],
        },  # fmt: skip
        Path("x.json"),
    )
    ev = evaluate((c.cls, p) for c, p in zip(lf.cells, ["dark-terrain", UNKNOWN], strict=True))
    assert ev.count("dark-terrain", "dark-terrain") == 1 and ev.count("hill", UNKNOWN) == 1


@pytest.mark.skipif(not LABELS, reason="EXP-007 labels not present")
def test_cells_eval_reports_the_tile_view_beside_the_unchanged_class_view(
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = ["cells-eval", *map(str, LABELS), "--split", "test", "--root", str(ROOT)]
    assert main(args) == EXIT_FOUND
    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"model_id", "config", "overall", "per_frame", "tiles"}
    axes = report["tiles"]["overall"]["axes"]
    assert report["tiles"]["overall"]["cells"] == report["overall"]["cells"]
    # EXP-007 test split: the same cells as the class view (plain-ground 895, padlock 178,
    # red 19, object 144, dark-terrain and other as unknown terrain)
    assert axes["terrain:ground"]["support"] == report["overall"]["per_class"]["plain-ground"]["n"]
    assert axes["flag:locked"]["support"] == report["overall"]["per_class"]["padlock-tile"]["n"]
    assert axes["flag:blocked"]["support"] == report["overall"]["per_class"]["red-tile"]["n"]
    assert axes["ignore"]["support"] == report["overall"]["per_class"]["object"]["n"]
    assert set(report["tiles"]["per_frame"]) == set(report["per_frame"])
