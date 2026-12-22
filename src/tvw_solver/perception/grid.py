"""Grid lattice detection: fit a projective lattice to the grid lines drawn in build modes.

Pipeline (EXP-003 in experiments/experiment-log.md has the evidence for each step):

1. Signal image: the frame's grey levels (``single-frame``), or with a grid-off reference the
   difference image after a phase-correlation alignment check (``pair-diff``). The grid lines are
   dark in the signal.
2. Dark-ridge filter (Hessian of a Gaussian) gives line strength and direction per pixel.
3. The two strongest directions in the strength-weighted orientation histogram are the two line
   families.
4. Each family's strength is smoothed along its own direction; the geometric mean of the two
   peaks at line crossings. Local maxima are intersection candidates.
5. The step between neighbouring crossings along each family comes from the histogram of
   pairwise distances. A seed with all four neighbours present starts a breadth-first growth
   that gives each candidate integer grid coordinates while following the perspective.
6. A RANSAC homography from grid coordinates to pixels, then rounds of predict, match and refit
   over the whole frame.
7. Acceptance: enough points and lines, inlier ratio, reprojection RMS and line contrast must all
   pass the configured thresholds, or the result is ``GridNotFound``. There is no fallback guess.

Grid coordinates (canonical choice). Integer (u, v) are line intersections. The u axis runs along
the line family that goes down-right on screen, the v axis along the family that goes up-right,
both increasing towards screen +x. The origin is shifted so the smallest u and the smallest v
among the matched intersections are 0. The lattice from one frame is therefore defined only up
to that choice: the same board cell gets different (u, v) when the camera moves, and nothing here
identifies cells in the game's own terms.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from tvw_solver import __version__
from tvw_solver.perception import filters, lattice
from tvw_solver.perception.models import (
    Alignment,
    GridConfidence,
    GridDetectionConfig,
    GridModel,
    GridNotFound,
    InputImage,
    Method,
    Provenance,
    Reason,
)

log = logging.getLogger(__name__)

ImageArray = NDArray[Any]


@dataclass(frozen=True)
class _Fit:
    """Intermediate result of the lattice fit on one signal image."""

    homography: lattice.Matrix
    uv: NDArray[np.int64]
    xy: lattice.Points
    assigned: int
    matched: int
    measured: dict[str, Any]


@dataclass(frozen=True)
class _Refusal:
    reason: Reason
    detail: str
    measured: dict[str, Any]


# --- public API ---------------------------------------------------------------------------


def detect_grid(
    image: ImageArray,
    reference: ImageArray | None = None,
    config: GridDetectionConfig | None = None,
    *,
    image_path: Path | None = None,
    reference_path: Path | None = None,
) -> GridModel | GridNotFound:
    """Detect the grid lattice in ``image`` (RGB uint8 or grey).

    With ``reference`` (a frame from the same camera position, normally without the grid
    lines) the pair difference is used, after checking that the camera did not move. Both
    polarities are tried, and the model's ``grid_frame`` says which input showed the lines:
    capture labels were found to be unreliable (EXP-003). The paths only go into the
    provenance.
    """
    cfg = config or GridDetectionConfig()
    inputs = [_input("image", image, image_path)]
    if reference is not None:
        inputs.append(_input("reference", reference, reference_path))
    prov = Provenance(inputs=tuple(inputs), config=cfg, solver_version=__version__)
    gray = filters.to_gray(image)
    mask = search_mask(gray.shape, cfg)

    if reference is None:
        log.info("grid detection: single frame", extra={"event": "grid_detect_start"})
        outcome = _fit_lattice(gray, mask, cfg)
        return _finish(outcome, gray, mask, cfg, prov, "single-frame", "image", None)

    log.info("grid detection: pair difference", extra={"event": "grid_detect_start"})
    ref = filters.to_gray(reference)
    if ref.shape != gray.shape:
        return GridNotFound(
            reason="size-mismatch",
            detail=f"image is {gray.shape[1]}x{gray.shape[0]}, reference {ref.shape[1]}x"
            f"{ref.shape[0]}",
            method="pair-diff",
            provenance=prov,
        )
    aligned = align_reference(gray, ref, cfg)
    if isinstance(aligned, _Refusal):
        return GridNotFound(aligned.reason, aligned.detail, "pair-diff", prov, aligned.measured)
    ref_aligned, alignment = aligned
    diff = gray - ref_aligned
    results: list[tuple[Literal["image", "reference"], _Fit | _Refusal, NDArray[np.float32]]] = []
    signals: tuple[tuple[Literal["image", "reference"], NDArray[np.float32]], ...] = (
        ("image", 128.0 + diff),
        ("reference", 128.0 - diff),
    )
    for frame, signal in signals:
        sig = signal.astype(np.float32)
        results.append((frame, _fit_lattice(sig, mask, cfg), sig))
    finished = [
        _finish(o, s, mask, cfg, prov, "pair-diff", frame, alignment) for frame, o, s in results
    ]
    found = [f for f in finished if isinstance(f, GridModel)]
    if found:
        return max(found, key=lambda m: m.confidence.points)
    refusals = [f for f in finished if isinstance(f, GridNotFound)]
    return max(refusals, key=lambda r: int(r.measured.get("points", 0)))


def cell_at(model: GridModel, x: float, y: float) -> tuple[int, int]:
    """The cell (u, v) containing image point (x, y): floor of the inverse-mapped coordinates."""
    hinv = np.linalg.inv(np.asarray(model.homography, dtype=np.float64))
    u, v = lattice.apply_homography(hinv, np.array([[x, y]], dtype=np.float64))[0]
    return int(np.floor(u)), int(np.floor(v))


def grid_coordinates(model: GridModel, x: float, y: float) -> tuple[float, float]:
    """Continuous grid coordinates of image point (x, y)."""
    hinv = np.linalg.inv(np.asarray(model.homography, dtype=np.float64))
    u, v = lattice.apply_homography(hinv, np.array([[x, y]], dtype=np.float64))[0]
    return float(u), float(v)


def cell_polygon(model: GridModel, u: int, v: int) -> tuple[tuple[float, float], ...]:
    """The four image corners of cell (u, v): (u, v), (u+1, v), (u+1, v+1), (u, v+1)."""
    h = np.asarray(model.homography, dtype=np.float64)
    corners = np.array([[u, v], [u + 1, v], [u + 1, v + 1], [u, v + 1]], dtype=np.float64)
    return tuple((float(x), float(y)) for x, y in lattice.apply_homography(h, corners))


def search_mask(shape: tuple[int, ...], cfg: GridDetectionConfig) -> NDArray[np.bool_]:
    h, w = shape[:2]
    m = np.zeros((h, w), dtype=bool)
    m[
        cfg.margin_top : max(h - cfg.margin_bottom, cfg.margin_top),
        cfg.margin_left : max(w - cfg.margin_right, cfg.margin_left),
    ] = True
    return m


def align_reference(
    gray: NDArray[np.float32], ref: NDArray[np.float32], cfg: GridDetectionConfig
) -> tuple[NDArray[np.float32], Alignment] | _Refusal:
    """Check that ``ref`` shows the same view, and correct a small pure translation.

    Phase correlation gives one global shift. A camera pan in a perspective view is not exactly a
    translation, so only shifts up to ``max_shift_px`` are corrected; beyond that, or when the
    correlation peak is weak (a different view), the pair is refused.
    """
    dx, dy, response = filters.phase_shift(ref, gray)
    shift = float(np.hypot(dx, dy))
    measured = {"dx": round(dx, 3), "dy": round(dy, 3), "response": round(response, 4)}
    log.info(
        "pair alignment dx=%.2f dy=%.2f response=%.3f",
        dx,
        dy,
        response,
        extra={"event": "grid_pair_alignment", **measured},
    )
    if response < cfg.min_alignment_response:
        return _Refusal(
            "not-same-view",
            f"phase-correlation peak {response:.3f} < {cfg.min_alignment_response}: the frames do "
            "not show the same view",
            measured,
        )
    if shift > cfg.max_shift_px:
        return _Refusal(
            "camera-moved",
            f"camera moved {shift:.2f} px between the frames (limit {cfg.max_shift_px})",
            measured,
        )
    if shift > cfg.align_min_shift_px:
        return filters.translate(ref, dx, dy), Alignment(dx, dy, response, corrected=True)
    return ref, Alignment(dx, dy, response, corrected=False)


# --- internals ----------------------------------------------------------------------------


def _input(role: Literal["image", "reference"], image: ImageArray, path: Path | None) -> InputImage:
    rgb = image if image.ndim == 3 else np.repeat(image[:, :, None], 3, axis=2)
    return InputImage(
        role=role,
        content_hash=filters.content_hash(np.asarray(rgb, dtype=np.uint8)),
        width=int(image.shape[1]),
        height=int(image.shape[0]),
        path=None if path is None else str(path),
    )


@dataclass(frozen=True)
class CrossingScore:
    """Steps 2-4 of the pipeline: the crossing-score image and the two line directions.

    ``score`` is high where both line families' smoothed dark-ridge strengths are high (the
    grid's crossings) and zero outside the search mask. ``level`` is its 99.5th percentile
    inside the mask, the reference that candidate thresholds are a fraction of.
    """

    score: NDArray[np.float32]
    theta_u_deg: float
    theta_v_deg: float
    family_share: tuple[float, float]
    level: float


def crossing_score(
    signal: NDArray[np.float32], mask: NDArray[np.bool_], cfg: GridDetectionConfig
) -> CrossingScore | None:
    """The crossing score of a grey signal image (lines dark), or None without two line
    families. `detect_grid` takes its candidates from it; `terrain` searches it for the game's
    crossings near predicted vertices."""
    strength, direction = filters.dark_ridges(signal, cfg.ridge_sigma)
    # Clip the weights so a few strong edges (HUD panels, occluders) cannot outvote the many
    # faint grid-line pixels.
    weights = strength[mask]
    cap = float(np.percentile(weights, cfg.orientation_weight_percentile)) if weights.size else 0.0
    fam = lattice.orientation_families(
        direction[mask], np.minimum(weights, cap), cfg.min_family_separation_deg
    )
    if fam is None:
        return None
    t1, t2, s1, s2 = fam
    theta_u, theta_v = lattice.canonical_axes(t1, t2)
    smoothed = []
    for theta in (theta_u, theta_v):
        d = np.abs(direction - (theta % 180.0))
        d = np.minimum(d, 180.0 - d)
        weight = np.exp(-((d / cfg.family_tolerance_deg) ** 2)).astype(np.float32)
        smoothed.append(filters.smooth_along(strength * weight, theta, cfg.along_line_length))
    crossing = filters.gaussian(np.sqrt(np.maximum(smoothed[0] * smoothed[1], 0.0)), 1.0)
    crossing[~mask] = 0.0
    level = float(np.percentile(crossing[mask], 99.5)) if mask.any() else 0.0
    return CrossingScore(crossing, theta_u, theta_v, (s1, s2), level)


def _candidates(
    signal: NDArray[np.float32], mask: NDArray[np.bool_], cfg: GridDetectionConfig
) -> tuple[lattice.Points, tuple[float, float], dict[str, Any]] | _Refusal:
    cs = crossing_score(signal, mask, cfg)
    if cs is None:
        return _Refusal("no-line-families", "no two line directions found", {})
    theta_u, theta_v = cs.theta_u_deg, cs.theta_v_deg
    measured: dict[str, Any] = {
        "theta_u_deg": round(theta_u, 2),
        "theta_v_deg": round(theta_v, 2),
        "family_share": [round(cs.family_share[0], 4), round(cs.family_share[1], 4)],
    }
    crossing = cs.score
    peaks = filters.local_maxima(crossing, cfg.nms_radius)
    ys, xs = np.nonzero(peaks & (crossing > cfg.candidate_rel_threshold * cs.level))
    scores = crossing[ys, xs]
    order = np.argsort(scores)[::-1][: cfg.max_candidates]
    xs, ys = xs[order], ys[order]
    pts = _subpixel(crossing, xs, ys)
    measured["candidates"] = len(pts)
    return pts, (theta_u, theta_v), measured


def _subpixel(score: NDArray[np.float32], xs: NDArray[Any], ys: NDArray[Any]) -> lattice.Points:
    """Refine integer maxima with a 1-D parabola fit in x and in y."""
    h, w = score.shape
    out = np.empty((len(xs), 2), dtype=np.float64)
    for k, (x, y) in enumerate(zip(xs, ys, strict=True)):
        fx = fy = 0.0
        if 0 < x < w - 1:
            a, b, c = score[y, x - 1], score[y, x], score[y, x + 1]
            den = a - 2 * b + c
            fx = 0.5 * (a - c) / den if den < 0 else 0.0
        if 0 < y < h - 1:
            a, b, c = score[y - 1, x], score[y, x], score[y + 1, x]
            den = a - 2 * b + c
            fy = 0.5 * (a - c) / den if den < 0 else 0.0
        out[k] = (x + np.clip(fx, -0.5, 0.5), y + np.clip(fy, -0.5, 0.5))
    return out


def _fit_lattice(
    signal: NDArray[np.float32], mask: NDArray[np.bool_], cfg: GridDetectionConfig
) -> _Fit | _Refusal:
    cand = _candidates(signal, mask, cfg)
    if isinstance(cand, _Refusal):
        return cand
    pts, (theta_u, theta_v), measured = cand
    if len(pts) < cfg.min_points:
        return _Refusal(
            "too-few-candidates", f"{len(pts)} intersection candidates < {cfg.min_points}", measured
        )

    # Spacing near the centre of the search area, where the lattice is least distorted.
    ys, xs = np.nonzero(mask)
    centre = np.array([xs.mean(), ys.mean()])
    near = pts[np.argsort(np.linalg.norm(pts - centre, axis=1))[:600]]
    tol_deg = cfg.family_tolerance_deg / 2
    su = lattice.spacing_along(near, theta_u, tol_deg, cfg.min_spacing_px, cfg.max_spacing_px)
    sv = lattice.spacing_along(near, theta_v, tol_deg, cfg.min_spacing_px, cfg.max_spacing_px)
    measured["spacing_px"] = [
        None if su is None else round(su, 2),
        None if sv is None else round(sv, 2),
    ]
    if su is None or sv is None:
        return _Refusal("no-spacing", "no regular spacing along both line families", measured)
    a = su * lattice.unit(theta_u)
    b = sv * lattice.unit(theta_v)

    index = lattice.PointIndex(pts, bucket=max(min(su, sv) / 2, 2.0))
    seed = _seed(index, near, a, b, cfg)
    if seed is None:
        return _Refusal("no-lattice", "no candidate with all four lattice neighbours", measured)
    assigned = lattice.grow_lattice(index, seed, cfg.match_tolerance)
    measured["grown"] = len(assigned)
    if len(assigned) < 8:
        return _Refusal(
            "no-lattice", f"lattice growth reached only {len(assigned)} points", measured
        )
    idx = np.fromiter(assigned.keys(), dtype=np.int64)
    uv = np.array([assigned[int(i)] for i in idx], dtype=np.int64)
    robust = lattice.ransac_homography(
        uv.astype(np.float64),
        pts[idx],
        cfg.ransac_threshold_px,
        cfg.ransac_iterations,
        cfg.random_seed,
    )
    if robust is None:
        return _Refusal("no-lattice", "no consistent homography for the grown lattice", measured)
    h, inl = robust
    uv, xy = uv[inl], pts[idx][inl]
    h, uv, xy, matched = _refine(h, uv, xy, index, mask, cfg)
    # A step estimated at half the true spacing (texture between the lines can cause it) gives a
    # lattice whose matched points all share one parity on that axis. Double the step and refit.
    halved: list[str] = []
    for _ in range(2):
        fixed = _fix_half_step(h, uv, xy, cfg)
        if fixed is None:
            break
        h, uv, xy, axis = fixed
        halved.append(axis)
        h, uv, xy, matched = _refine(h, uv, xy, index, mask, cfg)
    measured["step_doubled"] = halved

    # Canonical origin: smallest matched u and v become 0.
    umin, vmin = uv.min(axis=0)
    shift = np.array([[1.0, 0.0, float(umin)], [0.0, 1.0, float(vmin)], [0.0, 0.0, 1.0]])
    h = h @ shift
    h = h / h[2, 2]
    uv = uv - np.array([umin, vmin])
    return _Fit(h, uv, xy, assigned=matched, matched=len(uv), measured=measured)


def _refine(
    h: lattice.Matrix,
    uv: NDArray[np.int64],
    xy: lattice.Points,
    index: lattice.PointIndex,
    mask: NDArray[np.bool_],
    cfg: GridDetectionConfig,
) -> tuple[lattice.Matrix, NDArray[np.int64], lattice.Points, int]:
    """Predict lattice points over the matched range plus a margin, match, refit; repeat.

    Returns the homography, the inlier grid coordinates and points, and how many predictions
    found a candidate in the last round (before the residual cut).
    """
    h_img, w_img = mask.shape
    pts = index.points
    matched = len(uv)
    for _ in range(cfg.refine_iterations):
        u0, v0 = uv.min(axis=0) - 2
        u1, v1 = uv.max(axis=0) + 2
        gu, gv = np.meshgrid(np.arange(u0, u1 + 1), np.arange(v0, v1 + 1))
        grid = np.stack([gu.ravel(), gv.ravel()], axis=1).astype(np.int64)
        pred = lattice.apply_homography(h, grid.astype(np.float64))
        inside = (
            (pred[:, 0] >= 0)
            & (pred[:, 0] <= w_img - 1)
            & (pred[:, 1] >= 0)
            & (pred[:, 1] <= h_img - 1)
        )
        grid = grid[inside]
        pi = np.round(pred[inside]).astype(int)
        grid = grid[mask[pi[:, 1], pi[:, 0]]]
        which, cidx = lattice.match_predictions(index, h, grid, cfg.match_tolerance)
        if len(cidx) < 4:
            break
        uv_m, xy_m = grid[which], pts[cidx]
        h_new = lattice.fit_homography(uv_m.astype(np.float64), xy_m)
        if h_new is None:
            break
        keep = lattice.residuals(h_new, uv_m.astype(np.float64), xy_m) < cfg.ransac_threshold_px
        h_fit = lattice.fit_homography(uv_m[keep].astype(np.float64), xy_m[keep])
        if h_fit is None:
            break
        matched = len(uv_m)
        changed = int(keep.sum()) != len(uv)
        h, uv, xy = h_fit, uv_m[keep], xy_m[keep]
        if not changed:
            break
    return h, uv, xy, matched


def _fix_half_step(
    h: lattice.Matrix, uv: NDArray[np.int64], xy: lattice.Points, cfg: GridDetectionConfig
) -> tuple[lattice.Matrix, NDArray[np.int64], lattice.Points, str] | None:
    """If nearly all points share one parity on an axis, re-index with a doubled step."""
    for axis, name in ((0, "u"), (1, "v")):
        even = uv[:, axis] % 2 == 0
        share = float(even.mean())
        if max(share, 1.0 - share) < cfg.parity_ratio:
            continue
        off = 0 if share >= 0.5 else 1
        keep = even if off == 0 else ~even
        uv2 = uv[keep].copy()
        uv2[:, axis] = (uv2[:, axis] - off) // 2
        t = np.eye(3)
        t[axis, axis] = 2.0
        t[axis, 2] = float(off)
        h2 = h @ t
        return h2 / h2[2, 2], uv2, xy[keep], name
    return None


def _seed(
    index: lattice.PointIndex,
    near: lattice.Points,
    a: NDArray[np.float64],
    b: NDArray[np.float64],
    cfg: GridDetectionConfig,
) -> lattice.Seed | None:
    steps = np.stack([a, -a, b, -b])
    tol = cfg.match_tolerance * float(min(np.linalg.norm(a), np.linalg.norm(b)))
    best: tuple[int, int] | None = None
    for p in near[:300]:
        i = index.nearest(float(p[0]), float(p[1]), 0.5)
        if i is None:
            continue
        support = lattice.neighbour_support(index, index.points[i], steps, tol)
        if support == 4:
            return lattice.Seed(i, a, b)
        if best is None or support > best[1]:
            best = (i, support)
    if best is not None and best[1] >= 3:
        return lattice.Seed(best[0], a, b)
    return None


def _bilinear(img: NDArray[np.float32], p: lattice.Points) -> NDArray[np.float64]:
    h, w = img.shape
    x = np.clip(p[:, 0], 0, w - 1.001)
    y = np.clip(p[:, 1], 0, h - 1.001)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    top = img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx
    bot = img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx
    return np.asarray(top * (1 - fy) + bot * fy, dtype=np.float64)


def _line_points(
    h: lattice.Matrix,
    t: NDArray[np.float64],
    fixed: NDArray[np.float64],
    offset: float,
    along_u: bool,
) -> lattice.Points:
    """Image points at parameter ``t`` along lattice lines ``fixed + offset``."""
    f = fixed + offset
    uv = np.stack([t, f], axis=1) if along_u else np.stack([f, t], axis=1)
    return lattice.apply_homography(h, uv)


def line_contrast(
    signal: NDArray[np.float32],
    h: lattice.Matrix,
    uv: NDArray[np.int64],
    region: lattice.Points,
    mask: NDArray[np.bool_],
) -> float:
    """Median over line samples of (mean of the two half-cell offsets) - (value on the line).

    Positive when the lattice lines are darker than the cell interiors beside them. Samples
    near intersections (within 0.2 cells) are left out, so crossing marks do not dominate.
    """
    u0, v0 = uv.min(axis=0)
    u1, v1 = uv.max(axis=0)
    diffs: list[NDArray[np.float64]] = []
    for along_u in (True, False):
        fixed = np.arange(v0, v1 + 1) if along_u else np.arange(u0, u1 + 1)
        lo, hi = (u0, u1) if along_u else (v0, v1)
        t = np.arange(lo, hi, 0.1)
        t = t[np.abs(t - np.round(t)) > 0.2]
        if t.size == 0 or fixed.size == 0:
            continue
        tt, ff = np.meshgrid(t, fixed.astype(np.float64))
        tt, ff = tt.ravel(), ff.ravel()

        on = _line_points(h, tt, ff, 0.0, along_u)
        keep = lattice.inside_polygon(region, on)
        pi = np.clip(np.round(on).astype(int), 0, [mask.shape[1] - 1, mask.shape[0] - 1])
        keep &= mask[pi[:, 1], pi[:, 0]]
        if not keep.any():
            continue
        side = 0.5 * (
            _bilinear(signal, _line_points(h, tt, ff, 0.5, along_u)[keep])
            + _bilinear(signal, _line_points(h, tt, ff, -0.5, along_u)[keep])
        )
        diffs.append(side - _bilinear(signal, on[keep]))
    if not diffs:
        return 0.0
    return float(np.median(np.concatenate(diffs)))


def _finish(
    outcome: _Fit | _Refusal,
    signal: NDArray[np.float32],
    mask: NDArray[np.bool_],
    cfg: GridDetectionConfig,
    prov: Provenance,
    method: Method,
    grid_frame: Literal["image", "reference"],
    alignment: Alignment | None,
) -> GridModel | GridNotFound:
    if isinstance(outcome, _Refusal):
        measured = dict(outcome.measured)
        if alignment is not None:
            measured["alignment"] = {
                "dx": alignment.dx,
                "dy": alignment.dy,
                "response": alignment.response,
            }
        measured["grid_frame"] = grid_frame
        log.info(
            "grid not found: %s",
            outcome.reason,
            extra={"event": "grid_not_found", "reason": outcome.reason},
        )
        return GridNotFound(outcome.reason, outcome.detail, method, prov, measured)

    fit = outcome
    res = lattice.residuals(fit.homography, fit.uv.astype(np.float64), fit.xy)
    rms = float(np.sqrt(np.mean(res**2)))
    region = lattice.convex_hull(fit.xy)
    lines_u = int(sum(np.sum(fit.uv[:, 1] == v) >= 3 for v in np.unique(fit.uv[:, 1])))
    lines_v = int(sum(np.sum(fit.uv[:, 0] == u) >= 3 for u in np.unique(fit.uv[:, 0])))
    contrast = line_contrast(signal, fit.homography, fit.uv, region, mask)
    # Coverage: matched points over lattice points predicted inside the region.
    u0, v0 = fit.uv.min(axis=0)
    u1, v1 = fit.uv.max(axis=0)
    gu, gv = np.meshgrid(np.arange(u0, u1 + 1), np.arange(v0, v1 + 1))
    grid = np.stack([gu.ravel(), gv.ravel()], axis=1).astype(np.float64)
    inside = lattice.inside_polygon(region, lattice.apply_homography(fit.homography, grid))
    # Matched points on the hull's edge may test as outside; count them as predicted.
    matched_keys = {(int(a), int(b)) for a, b in fit.uv}
    on_edge = np.array([(int(a), int(b)) in matched_keys for a, b in grid], dtype=bool)
    predicted = int((inside | on_edge).sum())
    neighbour_cov = neighbour_coverage(fit.uv, inside, cfg.coverage_neighbours)
    axis_error = _axis_angle_error(fit)
    conf = GridConfidence(
        points=len(fit.uv),
        candidates_assigned=fit.assigned,
        inlier_ratio=round(len(fit.uv) / max(fit.assigned, 1), 4),
        rms_px=round(rms, 4),
        lines_u=lines_u,
        lines_v=lines_v,
        line_contrast=round(contrast, 3),
        coverage=round(len(fit.uv) / max(predicted, 1), 4),
        axis_angle_error_deg=round(axis_error, 3),
        neighbour_coverage=round(neighbour_cov, 4),
        step_ratio=round(_step_ratio(fit), 4),
    )
    measured = {**fit.measured, **conf.__dict__, "grid_frame": grid_frame}
    failure = _acceptance(conf, cfg)
    if failure is not None:
        log.info(
            "grid below threshold: %s",
            failure,
            extra={"event": "grid_not_found", "reason": failure},
        )
        return GridNotFound("below-threshold", failure, method, prov, measured)
    log.info(
        "grid found: %d points, rms %.2f px, contrast %.2f",
        conf.points,
        conf.rms_px,
        conf.line_contrast,
        extra={
            "event": "grid_found",
            "method": method,
            "points": conf.points,
            "rms_px": conf.rms_px,
        },
    )
    u_max, v_max = (int(x) for x in fit.uv.max(axis=0))
    return GridModel(
        homography=tuple(tuple(float(c) for c in row) for row in fit.homography),
        region=tuple((round(float(x), 2), round(float(y), 2)) for x, y in region),
        region_uv=(0, u_max, 0, v_max),
        confidence=conf,
        method=method,
        grid_frame=grid_frame,
        alignment=alignment,
        provenance=prov,
    )


def neighbour_coverage(
    uv: NDArray[np.int64], inside: NDArray[np.bool_], min_neighbours: int
) -> float:
    """Matched over predicted lattice points that have at least ``min_neighbours`` of their 8
    lattice neighbours matched.

    ``uv`` are the matched lattice points; ``inside`` flags, for every point of the bounding
    box ``u_min..u_max`` x ``v_min..v_max`` (row-major in v, then u, as `np.meshgrid` gives),
    whether it is predicted inside the board region. Matched points always count as predicted.
    A patch of ground with no visible crossings (a building, a cloud) drops out except at its
    rim, so this does not fall as more of the view is occluded. A lattice at half the true step
    on either axis scores 0 (EXP-006).
    """
    u0, v0 = uv.min(axis=0)
    u1, v1 = uv.max(axis=0)
    w, h = int(u1 - u0 + 1), int(v1 - v0 + 1)
    matched = np.zeros((h + 2, w + 2), dtype=bool)
    matched[uv[:, 1] - v0 + 1, uv[:, 0] - u0 + 1] = True
    count = np.zeros((h, w), dtype=np.int64)
    for dv in (-1, 0, 1):
        for du in (-1, 0, 1):
            if du or dv:
                count += matched[1 + dv : 1 + dv + h, 1 + du : 1 + du + w]
    core = matched[1:-1, 1:-1]
    predicted = (inside.reshape(h, w) | core) & (count >= min_neighbours)
    n = int(predicted.sum())
    return float(core[predicted].sum()) / n if n else 0.0


def _step_ratio(fit: _Fit) -> float:
    """Longer over shorter lattice step (pixels) at the lattice centre: about 1 for the grid's
    own basis, about 1.5 for a basis that mixes the families such as (u + v, v)."""
    c = fit.uv.mean(axis=0)
    p = lattice.apply_homography(fit.homography, np.array([c, c + [1.0, 0.0], c + [0.0, 1.0]]))
    a, b = float(np.linalg.norm(p[1] - p[0])), float(np.linalg.norm(p[2] - p[0]))
    return max(a, b) / max(min(a, b), 1e-9)


def _axis_angle_error(fit: _Fit) -> float:
    """Largest angle (degrees) between the fitted u/v axes at the lattice centre and the
    measured line-family directions. A basis that mixes the families (e.g. u + v) fails here."""
    c = fit.uv.mean(axis=0)
    p = lattice.apply_homography(fit.homography, np.array([c, c + [1.0, 0.0], c + [0.0, 1.0]]))
    worst = 0.0
    for step, key in ((p[1] - p[0], "theta_u_deg"), (p[2] - p[0], "theta_v_deg")):
        ang = float(np.degrees(np.arctan2(step[1], step[0])))
        d = abs(ang - float(fit.measured[key])) % 180.0
        worst = max(worst, min(d, 180.0 - d))
    return worst


def _acceptance(c: GridConfidence, cfg: GridDetectionConfig) -> str | None:
    checks = (
        (c.points >= cfg.min_points, f"points {c.points} < {cfg.min_points}"),
        (
            min(c.lines_u, c.lines_v) >= cfg.min_lines_per_family,
            f"lines per family {c.lines_u}/{c.lines_v} < {cfg.min_lines_per_family}",
        ),
        (
            c.inlier_ratio >= cfg.min_inlier_ratio,
            f"inlier ratio {c.inlier_ratio} < {cfg.min_inlier_ratio}",
        ),
        (c.rms_px <= cfg.max_rms_px, f"rms {c.rms_px} px > {cfg.max_rms_px}"),
        (c.coverage >= cfg.min_coverage, f"coverage {c.coverage} < {cfg.min_coverage}"),
        (
            c.neighbour_coverage >= cfg.min_neighbour_coverage,
            f"neighbour coverage {c.neighbour_coverage} < {cfg.min_neighbour_coverage}",
        ),
        (
            c.axis_angle_error_deg <= cfg.max_axis_angle_error_deg,
            f"axis angle error {c.axis_angle_error_deg} deg > {cfg.max_axis_angle_error_deg}",
        ),
        (
            c.line_contrast >= cfg.min_line_contrast,
            f"line contrast {c.line_contrast} < {cfg.min_line_contrast}",
        ),
        (
            c.step_ratio <= cfg.max_step_ratio,
            f"step ratio {c.step_ratio} > {cfg.max_step_ratio}: the basis mixes the line families",
        ),
    )
    for ok, msg in checks:
        if not ok:
            return msg
    return None
