"""The Vision Workbench pipelines give what the detectors give (docs/pipelines.md).

`scripts/pipeline_parity.py` compares every saved frame; these keep a few of them in CI.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("vision_workbench")

from vision_workbench.contracts import Frame, Result

from tvw_solver.perception import BoardCalibration, FrameCalibration, GridModel, detect_grid
from tvw_solver.perception.cells import classify_cells
from tvw_solver.perception.filters import load_rgb
from tvw_solver.pipelines import cells, grid

FRAMES = Path(__file__).resolve().parents[2] / "experiments" / "evidence" / "exp-007"
NAMES = ("pan-mid-003", "pan-mid-004")

pytestmark = pytest.mark.skipif(
    not all((FRAMES / f"{n}.png").is_file() for n in NAMES), reason="EXP-007 frames not present"
)


def _frame(name: str) -> Frame:
    return Frame(frame_id=f"{name}.png", pixels=load_rgb(FRAMES / f"{name}.png"))


def _seen(result: Result) -> list[tuple[int, int, str | None, float | None]]:
    return [(o.data["u"], o.data["v"], o.label, o.score) for o in result.observations]


def test_cells_match_the_detector_over_a_session() -> None:
    session = cells.pipeline.open()
    board = BoardCalibration()
    for name in NAMES:
        frame = _frame(name)
        placed = board.add_frame(frame.pixels, frame_id=name)
        assert isinstance(placed, FrameCalibration)
        expected = classify_cells(frame.pixels, placed)
        got = session.process(frame)
        assert got.status == "ok"
        assert _seen(got) == [
            (o.u, o.v, None if o.label == "unknown" else o.label, o.confidence)
            for o in expected.observations
        ]
        assert [o.polygon for o in got.observations] == [o.polygon for o in expected.observations]
    session.close()


def test_finish_reads_what_the_detectors_retry_reads() -> None:
    """The widest ladder step first, then the closest, which can only be placed once the frames
    between are (the case of EXP-006's own retry test, which holds on Windows and Linux)."""
    folder = FRAMES.parent / "exp-006"
    names = ("zoom-ladder-020", "zoom-ladder-005", "zoom-ladder-013", "pan-mid-002")
    images = {name: load_rgb(folder / f"{name}.png") for name in names}
    board = BoardCalibration()
    for name, pixels in images.items():
        board.add_frame(pixels, frame_id=name)
    retried = board.retry_failed(images)
    assert [f.frame_id for f in retried] == ["zoom-ladder-005"]

    session = cells.pipeline.open()
    first = {name: session.process(Frame(name, pixels)) for name, pixels in images.items()}
    revised = {r.frame_id: r for r in session.finish()}

    for placed in retried:
        assert first[placed.frame_id].status == "refused"
        expected = classify_cells(images[placed.frame_id], placed)
        assert [o.polygon for o in revised[placed.frame_id].observations] == [
            o.polygon for o in expected.observations
        ]
    for failure in board.failures:
        final = revised.get(failure.frame_id, first[failure.frame_id])
        assert final.refusal is not None
        assert (final.refusal.code, final.refusal.detail) == (failure.reason, failure.detail)


def test_no_frames_are_retried_when_none_are_kept() -> None:
    session = cells.pipeline.open(cells.CellsConfig(retry_frames=0))
    folder = FRAMES.parent / "exp-006"
    for path in sorted(folder.glob("*.png")):
        session.process(Frame(path.stem, load_rgb(path)))
    assert session.finish() == []


def test_the_same_frame_again_gives_the_same_result() -> None:
    session = cells.pipeline.open()
    assert session.process(_frame(NAMES[0])) == session.process(_frame(NAMES[0]))


def test_grid_matches_the_detector() -> None:
    frame = _frame(NAMES[0])
    expected = detect_grid(frame.pixels)
    assert isinstance(expected, GridModel)
    got = grid.pipeline.open().process(frame)
    assert got.spaces[0].to_image == expected.homography
    assert got.observations[0].polygon == expected.region


@pytest.mark.parametrize(
    ("pipeline", "code"),
    [(cells.pipeline, "grid-not-found"), (grid.pipeline, "no-line-families")],
)
def test_a_blank_frame_is_refused_with_the_detectors_reason(
    pipeline: cells.CellsPipeline | grid.GridPipeline, code: str
) -> None:
    blank = Frame(frame_id="blank", pixels=np.zeros((1080, 1440, 3), np.uint8))
    got = pipeline.open().process(blank)
    assert got.refusal is not None
    assert got.refusal.code == code


def test_the_solver_runs_without_vision_workbench() -> None:
    """Every module but `tvw_solver.pipelines` imports with the workbench missing."""
    script = """
import importlib, pkgutil, sys
sys.modules["vision_workbench"] = None
import tvw_solver
for m in pkgutil.walk_packages(tvw_solver.__path__, "tvw_solver."):
    if not m.name.startswith("tvw_solver.pipelines"):
        if not m.name.startswith("tvw_solver.capture.win32") or sys.platform == "win32":
            importlib.import_module(m.name)
"""
    subprocess.run([sys.executable, "-c", script], check=True)
