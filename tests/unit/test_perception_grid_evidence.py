"""Grid detection on the committed EXP-002 frames (experiments/evidence/exp-002/).

The expected outcome of each detection is the one EXP-003 established by looking at the frames:
the grid-off/grid-on labels do not say which frame shows the grid lines (in pairs 1-8 the user
was already in a build mode for many "grid-off" frames), so each frame's expectation comes from
inspection, not its label. Thresholds are the defaults; nothing is tuned per frame.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from tvw_solver.perception import GridModel, GridNotFound, detect_grid, lattice
from tvw_solver.perception.filters import load_rgb

EVIDENCE = Path(__file__).resolve().parents[2] / "experiments" / "evidence" / "exp-002"

# pair -> (grid-off frame, grid-on frame, pair difference): True = a model above threshold.
# Visual check (EXP-003): grid lines visible in 1-off, 4-off, 4-on, 8-off, 8-on, 16-on only.
EXPECTED: dict[int, tuple[bool, bool, bool]] = {
    1: (True, False, True),
    4: (True, True, False),  # both frames show the grid: the difference has no lines
    8: (True, True, False),  # likewise
    11: (False, False, False),  # neither frame shows the grid lines
    14: (False, False, False),  # neither (zoomed out; terrain only)
    16: (False, True, True),
}

pytestmark = pytest.mark.skipif(not EVIDENCE.is_dir(), reason="EXP-002 evidence not present")


@cache
def _frame(pair: int, label: str) -> np.ndarray:
    return load_rgb(EVIDENCE / f"pair-{pair:03d}-{label}.png")


@cache
def _detect(pair: int, which: str) -> GridModel | GridNotFound:
    if which == "pair":
        return detect_grid(_frame(pair, "grid-on"), reference=_frame(pair, "grid-off"))
    return detect_grid(_frame(pair, which))


@pytest.mark.parametrize("pair", sorted(EXPECTED))
@pytest.mark.parametrize("which", ["grid-off", "grid-on", "pair"])
def test_evidence_outcome(pair: int, which: str) -> None:
    expected = EXPECTED[pair][["grid-off", "grid-on", "pair"].index(which)]
    r = _detect(pair, which)
    if expected:
        assert isinstance(r, GridModel), r.to_dict()
        c = r.confidence
        assert c.points >= 250 and c.rms_px < 0.6 and c.line_contrast > 1.0
    else:
        assert isinstance(r, GridNotFound), r.to_dict()["confidence"]


def test_pair_difference_says_which_frame_had_the_grid() -> None:
    one = _detect(1, "pair")
    sixteen = _detect(16, "pair")
    assert isinstance(one, GridModel) and one.grid_frame == "reference"  # the "grid-off" frame
    assert isinstance(sixteen, GridModel) and sixteen.grid_frame == "image"


def test_refusal_records_the_pair_alignment() -> None:
    # Pair 14's frames show the same view (no grid in either); the alignment is still recorded.
    r = _detect(14, "pair")
    assert isinstance(r, GridNotFound)
    assert r.measured["alignment"]["response"] > 0.3


@pytest.mark.parametrize(("pair", "single"), [(1, "grid-off"), (16, "grid-on")])
def test_pair_difference_and_single_frame_agree(pair: int, single: str) -> None:
    a = _detect(pair, "pair")
    b = _detect(pair, single)
    assert isinstance(a, GridModel) and isinstance(b, GridModel)
    ha, hb = np.asarray(a.homography), np.asarray(b.homography)
    u, v = np.meshgrid(np.arange(a.region_uv[1] + 1), np.arange(a.region_uv[3] + 1))
    p = lattice.apply_homography(ha, np.stack([u.ravel(), v.ravel()], 1).astype(float))
    p = p[lattice.inside_polygon(np.asarray(a.region), p)]
    q = lattice.apply_homography(np.linalg.inv(hb), p)
    d = np.linalg.norm(lattice.apply_homography(hb, np.round(q)) - p, axis=1)
    assert np.percentile(d, 95) < 0.5


def test_provenance_hash_matches_the_capture_sidecar() -> None:
    r = _detect(16, "grid-on")
    sidecar = json.loads((EVIDENCE / "pair-016-grid-on.json").read_text(encoding="utf-8"))
    assert r.provenance.inputs[0].content_hash == sidecar["content_hash"]
