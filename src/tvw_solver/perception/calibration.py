"""Board calibration: one stable board coordinate frame per session, across camera moves.

`detect_grid` fits a lattice to one frame, and its integer origin is arbitrary (the smallest
matched crossing), so the same board cell gets different (u, v) in two frames once the camera
pans or zooms. This module ties the frames together (EXP-004 in experiments/experiment-log.md
has the evidence):

1. `canonicalise` fixes which line family is u and which is v, and their signs, from screen
   geometry alone: +u runs down-right, +v up-right. The origin is left where it is.
2. `register` finds the integer lattice offset between two frames that both show the grid. ORB
   features on the scenery (HUD margins masked) are matched with a ratio test, a RANSAC
   homography rejects matches that disagree with one screen motion, and each surviving match
   is mapped into both lattices: on the ground plane the two lattice coordinates of one point
   differ by the same integer (du, dv). The votes for each integer offset decide; a weak, split
   or noisy vote is a `RegistrationFailed`, never a guess. The first stage alone,
   `screen_motion`, needs no grid lines and measures how far two frames overlap (EXP-005).
3. `BoardCalibration` anchors the board frame to a reference frame: board (u, v) are the
   reference's canonical lattice coordinates. Each added frame is detected, canonicalised and
   registered against the reference, or failing that against the last frame that calibrated,
   and gets its own board-to-screen homography. `retry_failed` tries the frames whose
   registration failed again once others are placed, so a frame can be reached through a chain
   of frames added after it (EXP-006). The whole session saves to a JSON calibration profile;
   nothing is hard-coded.

Board coordinates are this solver's own: nothing here says which cell is which in the game's
terms, and a camera rotation (never observed) would be refused, not modelled.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from tvw_solver import __version__
from tvw_solver.perception import filters, lattice
from tvw_solver.perception.grid import detect_grid
from tvw_solver.perception.models import GridDetectionConfig, GridModel, GridNotFound

log = logging.getLogger(__name__)

PROFILE_KIND = "tvw-board-calibration"
PROFILE_SCHEMA = 1

Matrix = NDArray[np.float64]


# --- configuration ------------------------------------------------------------------------


@dataclass(frozen=True)
class CalibrationConfig:
    """Every threshold used by canonicalisation and registration (EXP-004 for the defaults)."""

    # Canonical axes: each axis, pointed towards screen +x, must be at least this many degrees
    # away from screen horizontal and vertical, or "down-right" and "up-right" are ambiguous.
    # EXP-004 measured +38.6..+39.8 and -38.2..-39.4 degrees on all 17 grid frames.
    min_axis_margin_deg: float = 10.0

    # Screen margins left out of feature matching (HUD and toolbars), in pixels. Calibration
    # data for the 1440 x 1080 client area, the same values as GridDetectionConfig's.
    margin_top: int = 80
    margin_bottom: int = 80
    margin_left: int = 100
    margin_right: int = 100

    # ORB features and matching.
    orb_features: int = 4000
    orb_scale_factor: float = 1.2
    orb_levels: int = 8
    orb_fast_threshold: int = 10
    ratio_test: float = 0.75  # Lowe's ratio: best match distance < ratio x second best

    # Screen-motion RANSAC (OpenCV, seeded).
    ransac_threshold_px: float = 3.0
    ransac_iterations: int = 5000
    ransac_confidence: float = 0.999
    random_seed: int = 0

    # Acceptance: below any of these the result is RegistrationFailed.
    min_matches: int = 30  # ratio-test matches
    # Matches consistent with one screen homography. The counts scale with the frame size and
    # orb_features (calibration data for 1440 x 1080 and 4000 features): in EXP-004 frames that
    # overlap gave 190-3899, frames of different map areas at most 33, so 80 sits between.
    min_inliers: int = 80
    # A match supports an integer offset when its lattice offset is within this many cells of it
    # on both axes.
    snap_tolerance_cells: float = 0.25
    min_supporting: int = 80
    # The winning offset needs this many times the votes of the runner-up.
    min_vote_ratio: float = 5.0
    # Median fractional offset over the supporting matches must be at least this far (cells)
    # from halfway to the next integer: 0.5 means exactly on an integer, 0 means halfway.
    min_margin_cells: float = 0.25
    # Median distance (cells) of the inlier matches' lattice offsets from the integer offset.
    max_residual_cells: float = 0.15
    # The affine map between the two lattices, fitted on the inlier matches, must have a linear
    # part within this of the identity (largest entry difference). A rotated or mirrored lattice
    # fails here.
    max_axis_error: float = 0.1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CalibrationConfig:
        """Build from a mapping, refusing unknown keys so a typo cannot pass silently."""
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unknown calibration config keys: {', '.join(unknown)}")
        return cls(**data)


# --- canonical axes -----------------------------------------------------------------------

# The eight symmetries of the square lattice that keep the origin: signed permutations.
_SYMMETRIES: tuple[NDArray[np.int64], ...] = tuple(
    np.array(m, dtype=np.int64)
    for m in (
        [[1, 0], [0, 1]],
        [[-1, 0], [0, 1]],
        [[1, 0], [0, -1]],
        [[-1, 0], [0, -1]],
        [[0, 1], [1, 0]],
        [[0, -1], [1, 0]],
        [[0, 1], [-1, 0]],
        [[0, -1], [-1, 0]],
    )
)


class CanonicalAxesError(ValueError):
    """The lattice axes cannot be ordered and signed from screen geometry."""


def axis_angles(homography: Matrix, at_xy: tuple[float, float]) -> tuple[float, float]:
    """Screen angles (degrees, image axes with y down) of the +u and +v steps at a pixel."""
    h = np.asarray(homography, dtype=np.float64)
    c = lattice.apply_homography(np.linalg.inv(h), np.array([at_xy], dtype=np.float64))[0]
    p = lattice.apply_homography(h, np.array([c, c + [1.0, 0.0], c + [0.0, 1.0]]))
    du, dv = p[1] - p[0], p[2] - p[0]
    return (
        float(np.degrees(np.arctan2(du[1], du[0]))),
        float(np.degrees(np.arctan2(dv[1], dv[0]))),
    )


def _region_centre(model: GridModel) -> tuple[float, float]:
    c = np.asarray(model.region, dtype=np.float64).mean(axis=0)
    return float(c[0]), float(c[1])


def _is_canonical_angles(u_deg: float, v_deg: float, margin: float) -> bool:
    return margin <= u_deg <= 90.0 - margin and -(90.0 - margin) <= v_deg <= -margin


def is_canonical(model: GridModel, config: CalibrationConfig | None = None) -> bool:
    """True when +u runs down-right and +v up-right at the region centre, clear of the margins."""
    cfg = config or CalibrationConfig()
    u, v = axis_angles(np.asarray(model.homography), _region_centre(model))
    return _is_canonical_angles(u, v, cfg.min_axis_margin_deg)


def canonicalise(model: GridModel, config: CalibrationConfig | None = None) -> GridModel:
    """The same lattice with u along the down-right family and v along the up-right one.

    Of the eight symmetries of the square lattice that keep the origin, the one that makes +u
    point down-right and +v up-right on screen (measured at the centre of the board region) is
    applied to the homography and to ``region_uv``. The origin stays. Raises
    `CanonicalAxesError` when no symmetry clears ``min_axis_margin_deg``, for example when a
    line family is near screen vertical.
    """
    cfg = config or CalibrationConfig()
    h = np.asarray(model.homography, dtype=np.float64)
    centre = _region_centre(model)
    for t in _SYMMETRIES:
        t3 = np.eye(3)
        t3[:2, :2] = t
        h2 = h @ t3
        u, v = axis_angles(h2, centre)
        if not _is_canonical_angles(u, v, cfg.min_axis_margin_deg):
            continue
        if np.array_equal(t, _SYMMETRIES[0]):
            return model
        h2 = h2 / h2[2, 2]
        u0, u1, v0, v1 = model.region_uv
        corners = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]], dtype=np.int64)
        # New coordinates q satisfy old = t @ q, so q = t^-1 @ old (t is orthogonal).
        q = corners @ t  # rows: (t^T @ old)^T
        return replace(
            model,
            homography=tuple(tuple(float(c) for c in row) for row in h2),
            region_uv=(
                int(q[:, 0].min()),
                int(q[:, 0].max()),
                int(q[:, 1].min()),
                int(q[:, 1].max()),
            ),
        )
    u, v = axis_angles(h, centre)
    raise CanonicalAxesError(
        f"axes at {u:.1f} and {v:.1f} deg: no lattice symmetry puts +u down-right and +v up-right "
        f"with {cfg.min_axis_margin_deg} deg to spare"
    )


# --- registration -------------------------------------------------------------------------


@dataclass(frozen=True)
class RegistrationEvidence:
    """The measurements behind an accepted lattice offset."""

    keypoints: tuple[int, int]  # ORB keypoints in frame a and frame b
    matches: int  # ratio-test matches
    inliers: int  # matches consistent with the RANSAC screen homography
    votes: int  # inlier matches whose rounded lattice offset is the winner
    second_offset: tuple[int, int] | None  # the runner-up rounded offset, if any
    second_votes: int
    supporting: int  # inlier matches within snap_tolerance_cells of the winner
    fractional_offset: tuple[float, float]  # median lattice offset of the supporting matches
    margin_cells: float  # 0.5 - largest |fractional - integer| (0.5 = exact, 0 = halfway)
    residual_cells: float  # median |lattice offset - integer offset| over the inlier matches
    residual_px: float  # median screen distance in frame b over the inlier matches
    axis_matrix: tuple[tuple[float, float], tuple[float, float]]  # lattice a -> b linear part
    screen_homography: tuple[tuple[float, ...], ...]  # frame a pixels -> frame b pixels

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["keypoints"] = list(self.keypoints)
        d["second_offset"] = None if self.second_offset is None else list(self.second_offset)
        d["fractional_offset"] = list(self.fractional_offset)
        d["axis_matrix"] = [list(r) for r in self.axis_matrix]
        d["screen_homography"] = [list(r) for r in self.screen_homography]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> RegistrationEvidence:
        so = d.get("second_offset")
        return cls(
            keypoints=(int(d["keypoints"][0]), int(d["keypoints"][1])),
            matches=int(d["matches"]),
            inliers=int(d["inliers"]),
            votes=int(d["votes"]),
            second_offset=None if so is None else (int(so[0]), int(so[1])),
            second_votes=int(d["second_votes"]),
            supporting=int(d["supporting"]),
            fractional_offset=(float(d["fractional_offset"][0]), float(d["fractional_offset"][1])),
            margin_cells=float(d["margin_cells"]),
            residual_cells=float(d["residual_cells"]),
            residual_px=float(d["residual_px"]),
            axis_matrix=(
                (float(d["axis_matrix"][0][0]), float(d["axis_matrix"][0][1])),
                (float(d["axis_matrix"][1][0]), float(d["axis_matrix"][1][1])),
            ),
            screen_homography=tuple(tuple(float(c) for c in r) for r in d["screen_homography"]),
        )


@dataclass(frozen=True)
class LatticeOffset:
    """A ground point with lattice coordinates (u, v) in frame a has (u + du, v + dv) in b."""

    du: int
    dv: int
    evidence: RegistrationEvidence
    found: Literal[True] = True

    def to_dict(self) -> dict[str, Any]:
        return {"found": True, "du": self.du, "dv": self.dv, "evidence": self.evidence.to_dict()}


RegistrationReason = Literal[
    "anchor-unavailable",
    "axes-not-canonical",
    "size-mismatch",
    "too-few-matches",
    "no-screen-motion",
    "too-few-inliers",
    "axes-disagree",
    "too-few-supporting",
    "ambiguous-offset",
    "residual-too-high",
]


@dataclass(frozen=True)
class RegistrationFailed:
    """Registration refused. ``reason`` is the first test that failed; ``measured`` has values."""

    reason: RegistrationReason
    detail: str
    measured: dict[str, Any] = field(default_factory=dict)
    found: Literal[False] = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "found": False,
            "reason": self.reason,
            "detail": self.detail,
            "measured": self.measured,
        }


def feature_mask(shape: tuple[int, ...], cfg: CalibrationConfig) -> NDArray[np.bool_]:
    h, w = shape[:2]
    m = np.zeros((h, w), dtype=bool)
    m[
        cfg.margin_top : max(h - cfg.margin_bottom, cfg.margin_top),
        cfg.margin_left : max(w - cfg.margin_right, cfg.margin_left),
    ] = True
    return m


def register(
    model_a: GridModel,
    frame_a: filters.ImageLike,
    model_b: GridModel,
    frame_b: filters.ImageLike,
    config: CalibrationConfig | None = None,
) -> LatticeOffset | RegistrationFailed:
    """The integer offset from frame a's lattice to frame b's, or a refusal with the evidence.

    Both models must be canonical (`canonicalise`); ``frame_a`` and ``frame_b`` are the RGB (or
    grey) frames they were detected in.
    """
    cfg = config or CalibrationConfig()
    for name, m in (("a", model_a), ("b", model_b)):
        if not is_canonical(m, cfg):
            u, v = axis_angles(np.asarray(m.homography), _region_centre(m))
            return _failed(
                "axes-not-canonical",
                f"model {name} axes at {u:.1f}/{v:.1f} deg: canonicalise it first",
                {"axis_angles_deg": [round(u, 2), round(v, 2)]},
            )
    return register_lattices(
        np.asarray(model_a.homography, dtype=np.float64),
        filters.to_gray(np.asarray(frame_a)),
        np.asarray(model_b.homography, dtype=np.float64),
        filters.to_gray(np.asarray(frame_b)),
        cfg,
    )


@dataclass(frozen=True, eq=False)
class ScreenMotion:
    """One screen homography between two frames, and the feature matches that agree with it.

    The first stage of registration, which needs no grid lines: ORB features (HUD margins
    masked), Lowe's ratio test and a seeded RANSAC homography, accepted on the same
    ``min_matches`` and ``min_inliers`` as `register`. A pan over ground with buildings and
    hills is not one homography (parallax), so ``homography`` is only trustworthy near the
    inliers (EXP-005); the inlier pairs are what registration votes with.
    """

    keypoints: tuple[int, int]  # ORB keypoints in frame a and frame b
    matches: int  # ratio-test matches
    homography: Matrix  # frame a pixels -> frame b pixels
    points_a: NDArray[np.float64]  # inlier matches, frame a pixels (n x 2)
    points_b: NDArray[np.float64]  # the same matches in frame b
    found: Literal[True] = True

    @property
    def inliers(self) -> int:
        return len(self.points_a)

    def to_dict(self) -> dict[str, Any]:
        return {
            "found": True,
            "keypoints": list(self.keypoints),
            "matches": self.matches,
            "inliers": self.inliers,
            "homography": [list(r) for r in _as_tuple(self.homography)],
        }


def screen_motion(
    gray_a: filters.FloatImage,
    gray_b: filters.FloatImage,
    config: CalibrationConfig | None = None,
) -> ScreenMotion | RegistrationFailed:
    """The screen motion from grey frame a to grey frame b, or a refusal with the counts.

    Refusal reasons are registration's first three: ``too-few-matches``, ``no-screen-motion``
    and ``too-few-inliers``.
    """
    cfg = config or CalibrationConfig()
    pa, da = filters.orb_features(
        gray_a,
        feature_mask(gray_a.shape, cfg),
        cfg.orb_features,
        cfg.orb_scale_factor,
        cfg.orb_levels,
        cfg.orb_fast_threshold,
    )
    pb, db = filters.orb_features(
        gray_b,
        feature_mask(gray_b.shape, cfg),
        cfg.orb_features,
        cfg.orb_scale_factor,
        cfg.orb_levels,
        cfg.orb_fast_threshold,
    )
    pairs = filters.match_descriptors(da, db, cfg.ratio_test)
    measured: dict[str, Any] = {"keypoints": [len(pa), len(pb)], "matches": len(pairs)}
    if len(pairs) < cfg.min_matches:
        return _failed(
            "too-few-matches", f"{len(pairs)} feature matches < {cfg.min_matches}", measured
        )
    xa, xb = pa[pairs[:, 0]], pb[pairs[:, 1]]
    fit = filters.ransac_homography(
        xa,
        xb,
        cfg.ransac_threshold_px,
        cfg.ransac_iterations,
        cfg.ransac_confidence,
        cfg.random_seed,
    )
    if fit is None:
        return _failed("no-screen-motion", "no homography fits the feature matches", measured)
    screen, inl = fit
    measured["inliers"] = int(inl.sum())
    if int(inl.sum()) < cfg.min_inliers:
        return _failed(
            "too-few-inliers",
            f"{int(inl.sum())} matches agree on one screen motion < {cfg.min_inliers}",
            measured,
        )
    return ScreenMotion(
        keypoints=(len(pa), len(pb)),
        matches=len(pairs),
        homography=np.asarray(screen, dtype=np.float64),
        points_a=np.asarray(xa[inl], dtype=np.float64),
        points_b=np.asarray(xb[inl], dtype=np.float64),
    )


def register_lattices(
    h_a: Matrix,
    gray_a: filters.FloatImage,
    h_b: Matrix,
    gray_b: filters.FloatImage,
    cfg: CalibrationConfig,
) -> LatticeOffset | RegistrationFailed:
    """`register` on canonical lattice homographies and grey frames (no canonical check)."""
    motion = screen_motion(gray_a, gray_b, cfg)
    if isinstance(motion, RegistrationFailed):
        return motion
    screen = motion.homography
    measured: dict[str, Any] = {
        "keypoints": list(motion.keypoints),
        "matches": motion.matches,
        "inliers": motion.inliers,
    }

    # Each inlier match in both lattices. On the ground plane the difference is the offset.
    ba = lattice.apply_homography(np.linalg.inv(h_a), motion.points_a)
    bb = lattice.apply_homography(np.linalg.inv(h_b), motion.points_b)
    d = bb - ba

    design = np.hstack([ba, np.ones((len(ba), 1))])
    coef, *_ = np.linalg.lstsq(design, bb, rcond=None)
    linear = coef[:2, :].T  # bb ~ linear @ ba + t
    axis_error = float(np.max(np.abs(linear - np.eye(2))))
    measured["axis_matrix"] = np.round(linear, 4).tolist()
    if axis_error > cfg.max_axis_error:
        return _failed(
            "axes-disagree",
            f"the lattice-to-lattice map is not a translation: linear part off identity by "
            f"{axis_error:.3f} > {cfg.max_axis_error}",
            measured,
        )

    counts = Counter((int(a), int(b)) for a, b in np.round(d).astype(np.int64))
    ranked = counts.most_common()
    best, votes = ranked[0]
    second, second_votes = ranked[1] if len(ranked) > 1 else (None, 0)
    off = np.array(best, dtype=np.float64)
    supporting = np.max(np.abs(d - off), axis=1) < cfg.snap_tolerance_cells
    n_sup = int(supporting.sum())
    measured.update(
        {
            "offset": list(best),
            "votes": votes,
            "second_offset": None if second is None else list(second),
            "second_votes": second_votes,
            "supporting": n_sup,
        }
    )
    if votes < cfg.min_vote_ratio * second_votes:
        return _failed(
            "ambiguous-offset",
            f"offset {best} has {votes} votes, runner-up {second} {second_votes}: ratio below "
            f"{cfg.min_vote_ratio}",
            measured,
        )
    if n_sup < cfg.min_supporting:
        return _failed(
            "too-few-supporting",
            f"{n_sup} matches within {cfg.snap_tolerance_cells} cells of offset {best} < "
            f"{cfg.min_supporting}",
            measured,
        )
    frac = np.median(d[supporting], axis=0)
    margin = 0.5 - float(np.max(np.abs(frac - off)))
    # Medians over every inlier: features off the ground plane (buildings, hill tops) are
    # displaced by parallax when the camera moves, so a mean would be pulled by a few of them.
    resid = float(np.median(np.linalg.norm(d - off, axis=1)))
    resid_px = float(np.median(lattice.residuals(h_b, ba + off, motion.points_b)))
    measured.update(
        {
            "fractional_offset": np.round(frac, 4).tolist(),
            "margin_cells": round(margin, 4),
            "residual_cells": round(resid, 4),
            "residual_px": round(resid_px, 3),
        }
    )
    if margin < cfg.min_margin_cells:
        return _failed(
            "ambiguous-offset",
            f"median offset {np.round(frac, 3).tolist()} is {margin:.3f} cells from halfway "
            f"< {cfg.min_margin_cells}",
            measured,
        )
    if resid > cfg.max_residual_cells:
        return _failed(
            "residual-too-high",
            f"offset residual {resid:.3f} cells > {cfg.max_residual_cells}",
            measured,
        )
    evidence = RegistrationEvidence(
        keypoints=motion.keypoints,
        matches=motion.matches,
        inliers=motion.inliers,
        votes=votes,
        second_offset=second,
        second_votes=second_votes,
        supporting=n_sup,
        fractional_offset=(round(float(frac[0]), 4), round(float(frac[1]), 4)),
        margin_cells=round(margin, 4),
        residual_cells=round(resid, 4),
        residual_px=round(resid_px, 3),
        axis_matrix=(
            (round(float(linear[0, 0]), 4), round(float(linear[0, 1]), 4)),
            (round(float(linear[1, 0]), 4), round(float(linear[1, 1]), 4)),
        ),
        screen_homography=tuple(tuple(float(c) for c in row) for row in screen),
    )
    log.info(
        "registered: offset (%d, %d), %d supporting of %d inliers, residual %.3f cells",
        best[0],
        best[1],
        n_sup,
        motion.inliers,
        resid,
        extra={"event": "registration_found", "offset": list(best), "supporting": n_sup},
    )
    return LatticeOffset(best[0], best[1], evidence)


def _failed(
    reason: RegistrationReason, detail: str, measured: dict[str, Any]
) -> RegistrationFailed:
    log.info(
        "registration failed: %s",
        detail,
        extra={"event": "registration_failed", "reason": reason},
    )
    return RegistrationFailed(reason, detail, dict(measured))


# --- board calibration --------------------------------------------------------------------


def _translation(du: float, dv: float) -> Matrix:
    return np.array([[1.0, 0.0, du], [0.0, 1.0, dv], [0.0, 0.0, 1.0]])


def _as_tuple(h: Matrix) -> tuple[tuple[float, ...], ...]:
    return tuple(tuple(float(c) for c in row) for row in h)


@dataclass(frozen=True)
class FrameCalibration:
    """One frame placed in the session's board frame.

    ``lattice_homography`` is the frame's canonical grid model (lattice (u, v) to pixels) and
    ``offset`` is (lattice - board): board (u, v) has lattice coordinates (u + du, v + dv) in
    this frame. ``board_to_screen`` is therefore ``lattice_homography @ T(offset)``.
    """

    frame_id: str
    path: str | None
    content_hash: str
    width: int
    height: int
    lattice_homography: tuple[tuple[float, ...], ...]
    offset: tuple[int, int]
    region: tuple[tuple[float, float], ...]  # matched crossings' hull, frame pixels
    region_lattice: tuple[int, int, int, int]  # u_min, u_max, v_min, v_max in lattice coords
    registered_against: str | None  # frame_id, or None for the reference
    registration: LatticeOffset | None
    grid_points: int
    grid_rms_px: float

    @property
    def board_to_screen_matrix(self) -> Matrix:
        h = np.asarray(self.lattice_homography, dtype=np.float64)
        m = h @ _translation(float(self.offset[0]), float(self.offset[1]))
        return np.asarray(m / m[2, 2], dtype=np.float64)

    @property
    def region_board(self) -> tuple[int, int, int, int]:
        u0, u1, v0, v1 = self.region_lattice
        du, dv = self.offset
        return u0 - du, u1 - du, v0 - dv, v1 - dv

    def board_to_screen(self, u: float, v: float) -> tuple[float, float]:
        x, y = lattice.apply_homography(self.board_to_screen_matrix, np.array([[u, v]]))[0]
        return float(x), float(y)

    def screen_to_board(self, x: float, y: float) -> tuple[float, float]:
        """Continuous board coordinates of a pixel (floor them for the cell)."""
        hinv = np.linalg.inv(self.board_to_screen_matrix)
        u, v = lattice.apply_homography(hinv, np.array([[x, y]], dtype=np.float64))[0]
        return float(u), float(v)

    def board_cell_at(self, x: float, y: float) -> tuple[int, int]:
        u, v = self.screen_to_board(x, y)
        return int(np.floor(u)), int(np.floor(v))

    def board_cell_polygon(self, u: int, v: int) -> tuple[tuple[float, float], ...]:
        """Pixel corners of board cell (u, v): (u, v), (u+1, v), (u+1, v+1), (u, v+1)."""
        c = np.array([[u, v], [u + 1, v], [u + 1, v + 1], [u, v + 1]], dtype=np.float64)
        return tuple(
            (float(x), float(y))
            for x, y in lattice.apply_homography(self.board_to_screen_matrix, c)
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "path": self.path,
            "content_hash": self.content_hash,
            "width": self.width,
            "height": self.height,
            "board_to_screen": [list(r) for r in _as_tuple(self.board_to_screen_matrix)],
            "lattice_homography": [list(r) for r in self.lattice_homography],
            "offset": list(self.offset),
            "region": [list(p) for p in self.region],
            "region_lattice": list(self.region_lattice),
            "region_board": list(self.region_board),
            "registered_against": self.registered_against,
            "registration": None if self.registration is None else self.registration.to_dict(),
            "grid_points": self.grid_points,
            "grid_rms_px": self.grid_rms_px,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FrameCalibration:
        reg = d.get("registration")
        return cls(
            frame_id=str(d["frame_id"]),
            path=d.get("path"),
            content_hash=str(d["content_hash"]),
            width=int(d["width"]),
            height=int(d["height"]),
            lattice_homography=tuple(tuple(float(c) for c in r) for r in d["lattice_homography"]),
            offset=(int(d["offset"][0]), int(d["offset"][1])),
            region=tuple((float(p[0]), float(p[1])) for p in d["region"]),
            region_lattice=(
                int(d["region_lattice"][0]),
                int(d["region_lattice"][1]),
                int(d["region_lattice"][2]),
                int(d["region_lattice"][3]),
            ),
            registered_against=d.get("registered_against"),
            registration=None
            if reg is None
            else LatticeOffset(
                int(reg["du"]), int(reg["dv"]), RegistrationEvidence.from_dict(reg["evidence"])
            ),
            grid_points=int(d["grid_points"]),
            grid_rms_px=float(d["grid_rms_px"]),
        )


CalibrationReason = Literal[
    "duplicate-frame-id",
    "grid-not-found",
    "axes-ambiguous",
    "registration-failed",
    "anchor-unavailable",
]


@dataclass(frozen=True)
class CalibrationFailed:
    """A frame that could not be placed in the board frame, with the reason and the evidence."""

    frame_id: str
    path: str | None
    reason: CalibrationReason
    detail: str
    grid: GridNotFound | None = None
    attempts: tuple[tuple[str, RegistrationFailed], ...] = ()  # (against frame_id, refusal)
    found: Literal[False] = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "path": self.path,
            "reason": self.reason,
            "detail": self.detail,
            "grid": None if self.grid is None else self.grid.to_dict(),
            "attempts": [{"against": a, **r.to_dict()} for a, r in self.attempts],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CalibrationFailed:
        # The grid refusal is kept in the profile for reading; it is not rebuilt on load.
        attempts = tuple(
            (str(a["against"]), RegistrationFailed(a["reason"], a["detail"], a.get("measured", {})))
            for a in d.get("attempts", [])
        )
        return cls(str(d["frame_id"]), d.get("path"), d["reason"], d["detail"], None, attempts)


class BoardCalibration:
    """A session's board frame: board (u, v) are the reference frame's canonical lattice coords.

    The first frame that calibrates becomes the reference. Later frames are registered against
    the reference, and if that fails against the last frame that calibrated (a chain, so a
    camera can move further than one view's overlap). The grey images of those two anchors are
    kept in memory; after `load` they are re-read from their recorded paths and checked against
    their content hashes before use.
    """

    def __init__(
        self,
        config: CalibrationConfig | None = None,
        grid_config: GridDetectionConfig | None = None,
    ) -> None:
        self.config = config or CalibrationConfig()
        self.grid_config = grid_config or GridDetectionConfig()
        self.frames: dict[str, FrameCalibration] = {}
        self.failures: list[CalibrationFailed] = []
        self.reference_id: str | None = None
        self.last_good_id: str | None = None
        self._gray: dict[str, filters.FloatImage] = {}

    # -- adding frames --

    def add_frame(
        self,
        frame: filters.ImageLike,
        *,
        frame_id: str | None = None,
        path: Path | None = None,
    ) -> FrameCalibration | CalibrationFailed:
        """Detect, canonicalise and register one frame; record and return the outcome."""
        image = np.asarray(frame)
        fid = frame_id or (path.stem if path is not None else f"frame-{len(self.frames) + 1:03d}")
        spath = None if path is None else str(path)
        if fid in self.frames:
            return self._fail(
                CalibrationFailed(fid, spath, "duplicate-frame-id", f"{fid} is already calibrated")
            )
        grid = detect_grid(image, config=self.grid_config, image_path=path)
        if isinstance(grid, GridNotFound):
            return self._fail(
                CalibrationFailed(
                    fid, spath, "grid-not-found", f"{grid.reason}: {grid.detail}", grid
                )
            )
        try:
            model = canonicalise(grid, self.config)
        except CanonicalAxesError as exc:
            return self._fail(CalibrationFailed(fid, spath, "axes-ambiguous", str(exc)))
        gray = filters.to_gray(image)
        h = np.asarray(model.homography, dtype=np.float64)

        if self.reference_id is None:
            fc = self._frame(fid, spath, image, model, (0, 0), None, None)
            self.reference_id = fid
            return self._accept(fc, gray)

        attempts: list[tuple[str, RegistrationFailed]] = []
        anchors = [self.reference_id]
        if self.last_good_id is not None and self.last_good_id != self.reference_id:
            anchors.append(self.last_good_id)
        for anchor_id in anchors:
            anchor = self.frames[anchor_id]
            anchor_gray = self._anchor_gray(anchor)
            if anchor_gray is None:
                attempts.append(
                    (
                        anchor_id,
                        RegistrationFailed(
                            "anchor-unavailable",
                            f"cannot read {anchor.path!r} back with content hash "
                            f"{anchor.content_hash}",
                        ),
                    )
                )
                continue
            if anchor_gray.shape != gray.shape:
                attempts.append(
                    (
                        anchor_id,
                        RegistrationFailed(
                            "size-mismatch",
                            f"frame is {gray.shape[1]}x{gray.shape[0]}, anchor "
                            f"{anchor_gray.shape[1]}x{anchor_gray.shape[0]}",
                        ),
                    )
                )
                continue
            reg = register_lattices(
                np.asarray(anchor.lattice_homography, dtype=np.float64),
                anchor_gray,
                h,
                gray,
                self.config,
            )
            if isinstance(reg, RegistrationFailed):
                attempts.append((anchor_id, reg))
                continue
            offset = (anchor.offset[0] + reg.du, anchor.offset[1] + reg.dv)
            fc = self._frame(fid, spath, image, model, offset, anchor_id, reg)
            return self._accept(fc, gray)
        if all(r.reason == "anchor-unavailable" for _, r in attempts):
            return self._fail(
                CalibrationFailed(
                    fid,
                    spath,
                    "anchor-unavailable",
                    "no anchor image could be read back (moved, or its content changed)",
                    attempts=tuple(attempts),
                )
            )
        detail = "; ".join(f"against {a}: {r.reason} ({r.detail})" for a, r in attempts)
        return self._fail(
            CalibrationFailed(fid, spath, "registration-failed", detail, attempts=tuple(attempts))
        )

    def retry_failed(
        self, images: Mapping[str, filters.ImageLike], max_passes: int = 10
    ) -> list[FrameCalibration]:
        """Try the frames whose registration failed again, until a pass places none.

        Anchors are still the reference and the last frame placed, so each newly placed frame
        opens a path for the next: a zoom ladder added close end first, after a wide reference,
        is placed from its wide end down (EXP-006). ``images`` maps frame ids to their images;
        failures without an image, and those that are not ``registration-failed`` (no grid
        lines, ambiguous axes), are not retried. A frame that is placed loses its old failure
        record; one that fails again keeps only its latest attempts. Returns the frames placed.
        """
        placed: list[FrameCalibration] = []
        for n in range(1, max_passes + 1):
            pending = [
                f
                for f in self.failures
                if f.reason == "registration-failed" and f.frame_id in images
            ]
            progress = 0
            for failure in pending:
                self.failures.remove(failure)
                result = self.add_frame(
                    images[failure.frame_id],
                    frame_id=failure.frame_id,
                    path=None if failure.path is None else Path(failure.path),
                )
                if isinstance(result, FrameCalibration):
                    placed.append(result)
                    progress += 1
            log.info(
                "calibration retry pass %d: %d of %d placed",
                n,
                progress,
                len(pending),
                extra={
                    "event": "calibration_retry_pass",
                    "pass": n,
                    "placed": progress,
                    "pending": len(pending),
                },
            )
            if not progress:
                break
        return placed

    def _frame(
        self,
        fid: str,
        spath: str | None,
        image: NDArray[Any],
        model: GridModel,
        offset: tuple[int, int],
        against: str | None,
        reg: LatticeOffset | None,
    ) -> FrameCalibration:
        return FrameCalibration(
            frame_id=fid,
            path=spath,
            content_hash=model.provenance.inputs[0].content_hash,
            width=int(image.shape[1]),
            height=int(image.shape[0]),
            lattice_homography=model.homography,
            offset=offset,
            region=model.region,
            region_lattice=model.region_uv,
            registered_against=against,
            registration=reg,
            grid_points=model.confidence.points,
            grid_rms_px=model.confidence.rms_px,
        )

    def _accept(self, fc: FrameCalibration, gray: filters.FloatImage) -> FrameCalibration:
        self.frames[fc.frame_id] = fc
        previous = self.last_good_id
        self.last_good_id = fc.frame_id
        self._gray[fc.frame_id] = gray
        if previous is not None and previous != self.reference_id:
            self._gray.pop(previous, None)  # keep only the reference and the last good frame
        log.info(
            "calibrated %s: offset %s against %s",
            fc.frame_id,
            list(fc.offset),
            fc.registered_against,
            extra={
                "event": "calibration_frame_added",
                "frame_id": fc.frame_id,
                "offset": list(fc.offset),
                "against": fc.registered_against,
            },
        )
        return fc

    def _fail(self, failure: CalibrationFailed) -> CalibrationFailed:
        self.failures.append(failure)
        log.info(
            "calibration failed for %s: %s",
            failure.frame_id,
            failure.reason,
            extra={
                "event": "calibration_failed",
                "frame_id": failure.frame_id,
                "reason": failure.reason,
            },
        )
        return failure

    def _anchor_gray(self, anchor: FrameCalibration) -> filters.FloatImage | None:
        cached = self._gray.get(anchor.frame_id)
        if cached is not None:
            return cached
        if anchor.path is None:
            return None
        try:
            rgb = filters.load_rgb(Path(anchor.path))
        except (OSError, ValueError):
            return None
        if filters.content_hash(rgb) != anchor.content_hash:
            return None
        gray = filters.to_gray(rgb)
        self._gray[anchor.frame_id] = gray
        return gray

    # -- profile --

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": PROFILE_KIND,
            "schema": PROFILE_SCHEMA,
            "solver_version": __version__,
            "board": {
                "reference": self.reference_id,
                "last_good": self.last_good_id,
                "definition": "board (u, v) are the reference frame's canonical lattice "
                "coordinates: +u down-right, +v up-right on screen; board_to_screen maps "
                "(u, v, 1) to frame pixels",
            },
            "config": self.config.to_dict(),
            "grid_config": self.grid_config.to_dict(),
            "frames": [f.to_dict() for f in self.frames.values()],
            "failures": [f.to_dict() for f in self.failures],
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BoardCalibration:
        if data.get("kind") != PROFILE_KIND:
            raise ValueError(f"not a board calibration profile (kind {data.get('kind')!r})")
        if data.get("schema") != PROFILE_SCHEMA:
            raise ValueError(f"unsupported calibration profile schema {data.get('schema')!r}")
        cal = cls(
            CalibrationConfig.from_dict(data["config"]),
            GridDetectionConfig.from_dict(data["grid_config"]),
        )
        for fd in data["frames"]:
            fc = FrameCalibration.from_dict(fd)
            cal.frames[fc.frame_id] = fc
        cal.failures = [CalibrationFailed.from_dict(f) for f in data.get("failures", [])]
        cal.reference_id = data["board"]["reference"]
        cal.last_good_id = data["board"].get("last_good")
        for fid in (cal.reference_id, cal.last_good_id):
            if fid is not None and fid not in cal.frames:
                raise ValueError(f"profile names frame {fid!r} but does not contain it")
        return cal

    @classmethod
    def load(cls, path: Path) -> BoardCalibration:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected a JSON object")
        return cls.from_dict(data)
