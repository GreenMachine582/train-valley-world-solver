"""The grid detector as one file, to experiment on (see ../../README.md).

A copy of the solver's single-frame build-mode grid detector (``tvw_solver.perception``: grid.py,
lattice.py, filters.py, models.py), taken on 2026-12-23. It imports nothing from the solver, so
changing it changes nothing else. The pair-difference mode (a grid-off reference frame) is left
out: a pipeline gets one frame at a time.

Read it from the bottom up: the pipeline, then ``detect``, then the steps it calls.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, ClassVar

import cv2
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from vision_workbench.contracts import (
    CONTRACT_MAJOR,
    Frame,
    Observation,
    Refusal,
    Result,
    ShowStage,
    Space,
)

FloatImage = NDArray[np.float32]
Points = NDArray[np.float64]  # shape (n, 2)
Matrix = NDArray[np.float64]  # shape (3, 3)

# --- settings -------------------------------------------------------------------------------


class Config(BaseModel):
    """Every threshold the detector uses (defaults: EXP-002/003 frames, 1440 x 1080)."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    margin_top: int = 80
    """Screen margins left out of the search (HUD and toolbars), in pixels. Calibration data
    for the 1440 x 1080 client area seen in EXP-001/EXP-002: the HUD rows and side
    toolbars."""
    margin_bottom: int = 80
    """Screen margins left out of the search (HUD and toolbars), in pixels. Calibration data
    for the 1440 x 1080 client area seen in EXP-001/EXP-002: the HUD rows and side
    toolbars."""
    margin_left: int = 100
    """Screen margins left out of the search (HUD and toolbars), in pixels. Calibration data
    for the 1440 x 1080 client area seen in EXP-001/EXP-002: the HUD rows and side
    toolbars."""
    margin_right: int = 100
    """Screen margins left out of the search (HUD and toolbars), in pixels. Calibration data
    for the 1440 x 1080 client area seen in EXP-001/EXP-002: the HUD rows and side
    toolbars."""
    max_shift_px: float = 3.0  # refuse above this: the camera moved
    """Pair alignment (pair-diff only). Phase correlation of the two frames."""
    align_min_shift_px: float = 0.25  # below this the shift is ignored, above it is corrected
    """Pair alignment (pair-diff only). Phase correlation of the two frames."""
    min_alignment_response: float = 0.3  # phase-correlation peak below this: not the same view
    """Pair alignment (pair-diff only). Phase correlation of the two frames."""
    ridge_sigma: float = 1.0
    """Line filter. Dark thin lines: Hessian of a Gaussian at this scale (pixels)."""
    family_tolerance_deg: float = 12.0
    """A line pixel belongs to a family when its orientation is within this many degrees."""
    along_line_length: int = 7
    """Smoothing along each family's direction (pixels), before intersections are scored."""
    orientation_weight_percentile: float = 90.0
    """Orientation histogram weights are the line strengths clipped at this percentile."""
    min_family_separation_deg: float = 30.0
    """Orientation search: the two families must be at least this far apart (degrees)."""
    nms_radius: int = 5
    """Intersection candidates: local maxima of the crossing score, no closer than this (px)."""
    candidate_rel_threshold: float = 0.15
    """Candidates are local maxima above this fraction of the 99.5th percentile crossing
    score."""
    max_candidates: int = 6000
    """Candidates are local maxima above this fraction of the 99.5th percentile crossing
    score."""
    min_spacing_px: float = 10.0
    """Lattice spacing search range (pixels between neighbouring intersections along a line)."""
    max_spacing_px: float = 120.0
    """Lattice spacing search range (pixels between neighbouring intersections along a line)."""
    match_tolerance: float = 0.25
    """Matching tolerance for a predicted lattice point, as a fraction of the local spacing."""
    ransac_threshold_px: float = 2.0
    """Matching tolerance for a predicted lattice point, as a fraction of the local spacing."""
    ransac_iterations: int = 500
    """Matching tolerance for a predicted lattice point, as a fraction of the local spacing."""
    refine_iterations: int = 4
    """Matching tolerance for a predicted lattice point, as a fraction of the local spacing."""
    parity_ratio: float = 0.85
    """Half-step check: when this share of matched points has one parity on an axis, the step
    on that axis was half the true spacing; it is doubled and the fit repeated."""
    random_seed: int = 0
    """Half-step check: when this share of matched points has one parity on an axis, the step
    on that axis was half the true spacing; it is doubled and the fit repeated."""
    min_points: int = 100
    """Acceptance: below any of these the result is GridNotFound."""
    min_lines_per_family: int = 4
    """Acceptance: below any of these the result is GridNotFound."""
    min_inlier_ratio: float = 0.7
    """Acceptance: below any of these the result is GridNotFound."""
    max_rms_px: float = 1.2
    """Acceptance: below any of these the result is GridNotFound."""
    min_coverage: float = 0.0
    """Hull coverage: matched over predicted lattice points inside the region. Not gated by
    default since EXP-006: it also counts crossings hidden by buildings, hills, clouds and
    locked ground, so it fell to 0.48-0.58 on correct wide-zoom lattices, while a half-step
    lattice can still reach 0.53. Kept so an older profile's config reproduces its results."""
    min_neighbour_coverage: float = 0.6
    """Neighbour coverage: matched over predicted lattice points inside the region that have
    at least `coverage_neighbours` of their 8 lattice neighbours matched. Occluded patches
    drop out; a lattice at half the true step on either axis scores 0, because its matched
    points never have more than 2 matched neighbours and its unmatched in-between points
    have 4-6."""
    coverage_neighbours: int = 4
    """Neighbour coverage: matched over predicted lattice points inside the region that have
    at least `coverage_neighbours` of their 8 lattice neighbours matched. Occluded patches
    drop out; a lattice at half the true step on either axis scores 0, because its matched
    points never have more than 2 matched neighbours and its unmatched in-between points
    have 4-6."""
    max_step_ratio: float = 1.25
    """Longer over shorter lattice step at the lattice centre. The grid's two steps were
    within 1.07x of each other on every accepted frame in EXP-003 to EXP-006; a basis that
    mixes the families, such as (u + v, v), has the same crossings but one step about 1.5x
    the other (EXP-006, pan-004 over locked ground). No coverage measure can see that, so
    it is checked."""
    max_axis_angle_error_deg: float = 6.0
    """The fitted u and v axes must run along the measured line families (degrees)."""
    min_line_contrast: float = 0.6
    """Mean darkening on the lattice lines relative to cell interiors (grey levels of 255)."""


# --- image filters (all the OpenCV calls) ---------------------------------------------------


def to_gray(image: NDArray[np.generic]) -> FloatImage:
    """Grey levels as float32. RGB input uses Rec. 601 luma, as OpenCV does."""
    if image.ndim == 2:
        return image.astype(np.float32)
    rgb = image.astype(np.float32)
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    return np.asarray(gray, dtype=np.float32)


def dark_ridges(gray: FloatImage, sigma: float) -> tuple[FloatImage, FloatImage]:
    """Dark thin-line strength and line direction (degrees, 0..180, image axes, y down).

    From the Hessian of a Gaussian: across a dark line the larger eigenvalue is positive. The
    strength is that eigenvalue, scaled by sigma^2 so it reads in grey levels.
    """
    blur = cv2.GaussianBlur(gray, (0, 0), sigma)
    ixx = cv2.Sobel(blur, cv2.CV_32F, 2, 0, ksize=3) / 4.0
    iyy = cv2.Sobel(blur, cv2.CV_32F, 0, 2, ksize=3) / 4.0
    ixy = cv2.Sobel(blur, cv2.CV_32F, 1, 1, ksize=3) / 4.0
    half_diff = (ixx - iyy) / 2.0
    disc = np.sqrt(half_diff**2 + ixy**2)
    l1 = (ixx + iyy) / 2.0 + disc
    strength = np.clip(l1, 0.0, None) * (sigma**2)
    normal = 0.5 * np.arctan2(2.0 * ixy, ixx - iyy)
    direction = (np.degrees(normal) + 90.0) % 180.0
    return strength.astype(np.float32), direction.astype(np.float32)


def line_kernel(angle_deg: float, length: int) -> FloatImage:
    """A normalised, anti-aliased line of ``length`` pixels through the kernel centre."""
    size = length if length % 2 == 1 else length + 1
    k = np.zeros((size, size), dtype=np.float64)
    c = size // 2
    t = np.linspace(-(length - 1) / 2, (length - 1) / 2, 8 * length)
    xs = c + t * np.cos(np.radians(angle_deg))
    ys = c + t * np.sin(np.radians(angle_deg))
    x0 = np.floor(xs).astype(int)
    y0 = np.floor(ys).astype(int)
    fx = xs - x0
    fy = ys - y0
    for dx, dy, wt in (
        (0, 0, (1 - fx) * (1 - fy)),
        (1, 0, fx * (1 - fy)),
        (0, 1, (1 - fx) * fy),
        (1, 1, fx * fy),
    ):
        xi = np.clip(x0 + dx, 0, size - 1)
        yi = np.clip(y0 + dy, 0, size - 1)
        np.add.at(k, (yi, xi), wt)
    return (k / k.sum()).astype(np.float32)


def smooth_along(image: FloatImage, angle_deg: float, length: int) -> FloatImage:
    out = cv2.filter2D(image, cv2.CV_32F, line_kernel(angle_deg, length))
    return np.asarray(out, dtype=np.float32)


def gaussian(image: FloatImage, sigma: float) -> FloatImage:
    return np.asarray(cv2.GaussianBlur(image, (0, 0), sigma), dtype=np.float32)


def local_maxima(score: FloatImage, radius: int) -> NDArray[np.bool_]:
    """True where a pixel is the maximum of its (2r+1)^2 neighbourhood."""
    kernel = np.ones((2 * radius + 1, 2 * radius + 1), np.uint8)
    dilated = cv2.dilate(score, kernel)
    return np.asarray((score >= dilated) & (score > 0), dtype=np.bool_)


# --- lattice geometry (numpy only) ----------------------------------------------------------


def _normaliser(p: Points) -> Matrix:
    centre = p.mean(axis=0)
    scale = np.sqrt(2.0) / max(float(np.mean(np.linalg.norm(p - centre, axis=1))), 1e-12)
    return np.array(
        [[scale, 0.0, -scale * centre[0]], [0.0, scale, -scale * centre[1]], [0.0, 0.0, 1.0]]
    )


def fit_homography(src: Points, dst: Points) -> Matrix | None:
    """Least-squares homography src -> dst by the normalised DLT. None if degenerate."""
    if len(src) < 4:
        return None
    ts, td = _normaliser(src), _normaliser(dst)
    s = apply_homography(ts, src)
    d = apply_homography(td, dst)
    n = len(s)
    # At least 9 rows (zero padding for 4 points), so the thin SVD still has the null vector.
    a = np.zeros((max(2 * n, 9), 9))
    a[0 : 2 * n : 2, 0:2] = s
    a[0 : 2 * n : 2, 2] = 1
    a[0 : 2 * n : 2, 6:8] = -d[:, :1] * s
    a[0 : 2 * n : 2, 8] = -d[:, 0]
    a[1 : 2 * n : 2, 3:5] = s
    a[1 : 2 * n : 2, 5] = 1
    a[1 : 2 * n : 2, 6:8] = -d[:, 1:] * s
    a[1 : 2 * n : 2, 8] = -d[:, 1]
    _, sv, vt = np.linalg.svd(a, full_matrices=False)
    if sv.size >= 8 and sv[7] < 1e-10 * max(sv[0], 1e-300):
        return None
    h = vt[-1].reshape(3, 3)
    h = np.linalg.inv(td) @ h @ ts
    if abs(h[2, 2]) < 1e-12:
        return None
    return np.asarray(h / h[2, 2], dtype=np.float64)


def apply_homography(h: Matrix, p: Points) -> Points:
    p = np.asarray(p, dtype=np.float64).reshape(-1, 2)
    q = p @ h[:, :2].T + h[:, 2]
    w = q[:, 2:3]
    w = np.where(np.abs(w) < 1e-12, 1e-12, w)
    return np.asarray(q[:, :2] / w, dtype=np.float64)


def residuals(h: Matrix, src: Points, dst: Points) -> NDArray[np.float64]:
    return np.asarray(np.linalg.norm(apply_homography(h, src) - dst, axis=1), dtype=np.float64)


def ransac_homography(
    src: Points, dst: Points, threshold: float, iterations: int, seed: int
) -> tuple[Matrix, NDArray[np.bool_]] | None:
    """Robust homography by RANSAC on 4-point samples, refitted on the best inlier set."""
    n = len(src)
    if n < 4:
        return None
    rng = np.random.default_rng(seed)
    best: NDArray[np.bool_] | None = None
    best_count = 0
    for _ in range(iterations):
        idx = rng.choice(n, 4, replace=False)
        h = fit_homography(src[idx], dst[idx])
        if h is None:
            continue
        inl = residuals(h, src, dst) < threshold
        c = int(inl.sum())
        if c > best_count:
            best, best_count = inl, c
            if c == n:
                break
    if best is None or best_count < 4:
        return None
    h = fit_homography(src[best], dst[best])
    if h is None:
        return None
    for _ in range(3):  # re-collect inliers under the refit
        inl = residuals(h, src, dst) < threshold
        if inl.sum() < 4:
            break
        h2 = fit_homography(src[inl], dst[inl])
        if h2 is None:
            break
        h, best = h2, inl
    return h, np.asarray(best, dtype=np.bool_)


def orientation_families(
    angles_deg: NDArray[np.floating], weights: NDArray[np.floating], min_separation: float
) -> tuple[float, float, float, float] | None:
    """The two dominant line directions (degrees, 0..180) from a weighted histogram.

    Returns (theta1, theta2, share1, share2): each share is the fraction of total weight
    within +-5 degrees of the peak, compared with 10/180 for a uniform distribution.
    """
    hist, _ = np.histogram(angles_deg % 180.0, bins=180, range=(0.0, 180.0), weights=weights)
    total = float(hist.sum())
    if total <= 0:
        return None
    wrapped = np.concatenate([hist[-5:], hist, hist[:5]])
    smooth = np.convolve(wrapped, np.ones(11), mode="valid")  # +-5 degree window
    first = int(np.argmax(smooth))

    def dist(a: int, b: int) -> int:
        d = abs(a - b) % 180
        return min(d, 180 - d)

    order = np.argsort(smooth)[::-1]
    second = next((int(i) for i in order if dist(int(i), first) >= min_separation), None)
    if second is None:
        return None
    t1 = _peak_centre(hist, first)
    t2 = _peak_centre(hist, second)
    return t1, t2, float(smooth[first]) / total, float(smooth[second]) / total


def _peak_centre(hist: NDArray[np.floating], peak: int) -> float:
    """Weighted mean angle within +-5 bins of ``peak`` (bin centres at k + 0.5)."""
    offs = np.arange(-5, 6)
    w = hist[(peak + offs) % 180]
    if w.sum() <= 0:
        return float(peak + 0.5)
    return float((peak + 0.5 + (offs * w).sum() / w.sum()) % 180.0)


def unit(angle_deg: float) -> NDArray[np.float64]:
    r = np.radians(angle_deg)
    return np.array([np.cos(r), np.sin(r)])


def canonical_axes(theta1: float, theta2: float) -> tuple[float, float]:
    """Order two line directions as (u, v) and point each towards screen +x.

    The u axis is the family that runs down-right on screen (larger y step per x step); v runs
    up-right. Angles are returned in (-90, 90], image axes with y down.
    """

    def to_right(t: float) -> float:
        t = t % 180.0
        return t - 180.0 if t > 90.0 else t

    a, b = to_right(theta1), to_right(theta2)
    return (a, b) if np.sin(np.radians(a)) >= np.sin(np.radians(b)) else (b, a)


def spacing_along(
    points: Points,
    direction_deg: float,
    angle_tolerance_deg: float,
    min_spacing: float,
    max_spacing: float,
) -> float | None:
    """Most common distance between points lying along ``direction_deg`` from each other.

    The histogram of pairwise distances along the direction peaks at the lattice step and its
    multiples. The step is the first peak whose count is at least half the strongest peak.
    """
    if len(points) < 3:
        return None
    d = points[None, :, :] - points[:, None, :]
    dist = np.linalg.norm(d, axis=2)
    ang = np.degrees(np.arctan2(d[..., 1], d[..., 0])) % 180.0
    diff = np.abs(ang - (direction_deg % 180.0))
    diff = np.minimum(diff, 180.0 - diff)
    sel = (diff < angle_tolerance_deg) & (dist >= min_spacing * 0.6) & (dist <= max_spacing * 2.2)
    vals = dist[sel]
    if vals.size < 6:
        return None
    hist, edges = np.histogram(vals, bins=np.arange(0.0, max_spacing * 2.2 + 1.0, 1.0))
    smooth = np.convolve(hist, np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 9.0, mode="same")
    lo = int(np.floor(min_spacing))
    hi = int(np.ceil(max_spacing))
    window = smooth[lo : hi + 1]
    if window.size == 0 or window.max() <= 0:
        return None
    strongest = float(window.max())
    for i in range(1, window.size - 1):
        v = window[i]
        if v >= 0.5 * strongest and v >= window[i - 1] and v >= window[i + 1]:
            j = lo + i
            seg = slice(max(j - 2, 0), j + 3)
            centres = (edges[:-1] + 0.5)[seg]
            w = hist[seg].astype(np.float64)
            return float((centres * w).sum() / w.sum()) if w.sum() > 0 else float(j + 0.5)
    return None


class PointIndex:
    """Bucketed nearest-neighbour lookup for 2-D points."""

    def __init__(self, points: Points, bucket: float) -> None:
        self.points = points
        self.bucket = max(bucket, 1.0)
        self._cells: dict[tuple[int, int], list[int]] = {}
        for i, (x, y) in enumerate(points):
            self._cells.setdefault(self._key(x, y), []).append(i)

    def _key(self, x: float, y: float) -> tuple[int, int]:
        return int(np.floor(x / self.bucket)), int(np.floor(y / self.bucket))

    def nearest(self, x: float, y: float, radius: float) -> int | None:
        kx, ky = self._key(x, y)
        r = int(np.ceil(radius / self.bucket))
        best, best_d = None, radius
        for i in range(kx - r, kx + r + 1):
            for j in range(ky - r, ky + r + 1):
                for idx in self._cells.get((i, j), ()):
                    px, py = self.points[idx]
                    dd = float(np.hypot(px - x, py - y))
                    if dd <= best_d:
                        best, best_d = idx, dd
        return best


@dataclass(frozen=True)
class Seed:
    index: int
    a: NDArray[np.float64]  # step to (u + 1, v) in pixels
    b: NDArray[np.float64]  # step to (u, v + 1)


def neighbour_support(index: PointIndex, p: NDArray[np.float64], a: Points, tol: float) -> int:
    return sum(index.nearest(float(q[0]), float(q[1]), tol) is not None for q in p + a)


def grow_lattice(index: PointIndex, seed: Seed, tolerance: float) -> dict[int, tuple[int, int]]:
    """Assign integer grid coordinates by breadth-first growth from the seed.

    Each accepted point carries its own local step vectors, updated from the step that reached
    it, so the growth follows a slowly varying (perspective)  A point already assigned
    is not reassigned.
    """
    pts = index.points
    assigned: dict[int, tuple[int, int]] = {seed.index: (0, 0)}
    taken: dict[tuple[int, int], int] = {(0, 0): seed.index}
    queue: deque[tuple[int, NDArray[np.float64], NDArray[np.float64]]] = deque(
        [(seed.index, seed.a, seed.b)]
    )
    while queue:
        i, a, b = queue.popleft()
        u, v = assigned[i]
        p = pts[i]
        for du, dv in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            key = (u + du, v + dv)
            if key in taken:
                continue
            step = du * a + dv * b
            tol = tolerance * float(np.linalg.norm(step))
            target = p + step
            j = index.nearest(float(target[0]), float(target[1]), tol)
            if j is None or j in assigned:
                continue
            assigned[j] = key
            taken[key] = j
            actual = pts[j] - p
            na = actual * du if du else a
            nb = actual * dv if dv else b
            queue.append((j, na, nb))
    return assigned


def match_predictions(
    index: PointIndex, h: Matrix, uv: NDArray[np.int64], tolerance: float
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """Match each predicted lattice point to the nearest candidate within a local tolerance.

    The tolerance is a fraction of the local step size, measured from the homography. A
    candidate claimed by two predictions keeps only the closer one.
    """
    pred = apply_homography(h, uv.astype(np.float64))
    pu = apply_homography(h, uv.astype(np.float64) + [1.0, 0.0])
    pv = apply_homography(h, uv.astype(np.float64) + [0.0, 1.0])
    local = np.minimum(np.linalg.norm(pu - pred, axis=1), np.linalg.norm(pv - pred, axis=1))
    owner: dict[int, tuple[int, float]] = {}
    for k, (x, y) in enumerate(pred):
        r = tolerance * float(local[k])
        j = index.nearest(float(x), float(y), r)
        if j is None:
            continue
        d = float(np.hypot(index.points[j][0] - x, index.points[j][1] - y))
        if j not in owner or d < owner[j][1]:
            owner[j] = (k, d)
    cand = np.array(sorted(owner), dtype=np.int64)
    which = np.array([owner[int(j)][0] for j in cand], dtype=np.int64)
    return which, cand


def convex_hull(points: Points) -> Points:
    """Counter-clockwise convex hull (Andrew's monotone chain), in image axes."""
    pts = sorted({(float(x), float(y)) for x, y in points})
    if len(pts) < 3:
        return np.asarray(pts, dtype=np.float64).reshape(-1, 2)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=np.float64)


def inside_polygon(poly: Points, p: Points) -> NDArray[np.bool_]:
    """Even-odd point-in-polygon test for many points."""
    x, y = p[:, 0], p[:, 1]
    inside = np.zeros(len(p), dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        crosses = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        inside ^= crosses & (x < xi)
    return inside


# --- detection steps ------------------------------------------------------------------------


@dataclass(frozen=True)
class _Fit:
    """Intermediate result of the lattice fit on one signal image."""

    homography: Matrix
    uv: NDArray[np.int64]
    xy: Points
    assigned: int
    matched: int
    measured: dict[str, Any]


@dataclass(frozen=True)
class _Refusal:
    reason: str
    detail: str
    measured: dict[str, Any]


def search_mask(shape: tuple[int, ...], cfg: Config) -> NDArray[np.bool_]:
    h, w = shape[:2]
    m = np.zeros((h, w), dtype=bool)
    m[
        cfg.margin_top : max(h - cfg.margin_bottom, cfg.margin_top),
        cfg.margin_left : max(w - cfg.margin_right, cfg.margin_left),
    ] = True
    return m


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
    signal: NDArray[np.float32],
    mask: NDArray[np.bool_],
    cfg: Config,
    show: ShowStage | None = None,
) -> CrossingScore | None:
    """The crossing score of a grey signal image (lines dark), or None without two line
    families. `detect_grid` takes its candidates from it; `terrain` searches it for the game's
    crossings near predicted vertices."""
    strength, direction = dark_ridges(signal, cfg.ridge_sigma)
    if show:
        show("ridges", _grey(strength))
    # Clip the weights so a few strong edges (HUD panels, occluders) cannot outvote the many
    # faint grid-line pixels.
    weights = strength[mask]
    cap = float(np.percentile(weights, cfg.orientation_weight_percentile)) if weights.size else 0.0
    fam = orientation_families(
        direction[mask], np.minimum(weights, cap), cfg.min_family_separation_deg
    )
    if fam is None:
        return None
    t1, t2, s1, s2 = fam
    theta_u, theta_v = canonical_axes(t1, t2)
    smoothed = []
    for theta in (theta_u, theta_v):
        d = np.abs(direction - (theta % 180.0))
        d = np.minimum(d, 180.0 - d)
        weight = np.exp(-((d / cfg.family_tolerance_deg) ** 2)).astype(np.float32)
        smoothed.append(smooth_along(strength * weight, theta, cfg.along_line_length))
    crossing = gaussian(np.sqrt(np.maximum(smoothed[0] * smoothed[1], 0.0)), 1.0)
    crossing[~mask] = 0.0
    if show:
        show("crossings", _grey(crossing))
    level = float(np.percentile(crossing[mask], 99.5)) if mask.any() else 0.0
    return CrossingScore(crossing, theta_u, theta_v, (s1, s2), level)


def _candidates(
    signal: NDArray[np.float32], mask: NDArray[np.bool_], cfg: Config, show: ShowStage | None = None
) -> tuple[Points, tuple[float, float], dict[str, Any]] | _Refusal:
    cs = crossing_score(signal, mask, cfg, show)
    if cs is None:
        return _Refusal("no-line-families", "no two line directions found", {})
    theta_u, theta_v = cs.theta_u_deg, cs.theta_v_deg
    measured: dict[str, Any] = {
        "theta_u_deg": round(theta_u, 2),
        "theta_v_deg": round(theta_v, 2),
        "family_share": [round(cs.family_share[0], 4), round(cs.family_share[1], 4)],
    }
    crossing = cs.score
    peaks = local_maxima(crossing, cfg.nms_radius)
    ys, xs = np.nonzero(peaks & (crossing > cfg.candidate_rel_threshold * cs.level))
    scores = crossing[ys, xs]
    order = np.argsort(scores)[::-1][: cfg.max_candidates]
    xs, ys = xs[order], ys[order]
    pts = _subpixel(crossing, xs, ys)
    measured["candidates"] = len(pts)
    if show:
        show("candidates", _dots(signal, pts))
    return pts, (theta_u, theta_v), measured


def _subpixel(score: NDArray[np.float32], xs: NDArray[Any], ys: NDArray[Any]) -> Points:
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
    signal: NDArray[np.float32], mask: NDArray[np.bool_], cfg: Config, show: ShowStage | None = None
) -> _Fit | _Refusal:
    cand = _candidates(signal, mask, cfg, show)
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
    su = spacing_along(near, theta_u, tol_deg, cfg.min_spacing_px, cfg.max_spacing_px)
    sv = spacing_along(near, theta_v, tol_deg, cfg.min_spacing_px, cfg.max_spacing_px)
    measured["spacing_px"] = [
        None if su is None else round(su, 2),
        None if sv is None else round(sv, 2),
    ]
    if su is None or sv is None:
        return _Refusal("no-spacing", "no regular spacing along both line families", measured)
    a = su * unit(theta_u)
    b = sv * unit(theta_v)

    index = PointIndex(pts, bucket=max(min(su, sv) / 2, 2.0))
    seed = _seed(index, near, a, b, cfg)
    if seed is None:
        return _Refusal("no-lattice", "no candidate with all four lattice neighbours", measured)
    assigned = grow_lattice(index, seed, cfg.match_tolerance)
    measured["grown"] = len(assigned)
    if len(assigned) < 8:
        return _Refusal(
            "no-lattice", f"lattice growth reached only {len(assigned)} points", measured
        )
    idx = np.fromiter(assigned.keys(), dtype=np.int64)
    uv = np.array([assigned[int(i)] for i in idx], dtype=np.int64)
    robust = ransac_homography(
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
    h: Matrix,
    uv: NDArray[np.int64],
    xy: Points,
    index: PointIndex,
    mask: NDArray[np.bool_],
    cfg: Config,
) -> tuple[Matrix, NDArray[np.int64], Points, int]:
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
        pred = apply_homography(h, grid.astype(np.float64))
        inside = (
            (pred[:, 0] >= 0)
            & (pred[:, 0] <= w_img - 1)
            & (pred[:, 1] >= 0)
            & (pred[:, 1] <= h_img - 1)
        )
        grid = grid[inside]
        pi = np.round(pred[inside]).astype(int)
        grid = grid[mask[pi[:, 1], pi[:, 0]]]
        which, cidx = match_predictions(index, h, grid, cfg.match_tolerance)
        if len(cidx) < 4:
            break
        uv_m, xy_m = grid[which], pts[cidx]
        h_new = fit_homography(uv_m.astype(np.float64), xy_m)
        if h_new is None:
            break
        keep = residuals(h_new, uv_m.astype(np.float64), xy_m) < cfg.ransac_threshold_px
        h_fit = fit_homography(uv_m[keep].astype(np.float64), xy_m[keep])
        if h_fit is None:
            break
        matched = len(uv_m)
        changed = int(keep.sum()) != len(uv)
        h, uv, xy = h_fit, uv_m[keep], xy_m[keep]
        if not changed:
            break
    return h, uv, xy, matched


def _fix_half_step(
    h: Matrix, uv: NDArray[np.int64], xy: Points, cfg: Config
) -> tuple[Matrix, NDArray[np.int64], Points, str] | None:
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
    index: PointIndex,
    near: Points,
    a: NDArray[np.float64],
    b: NDArray[np.float64],
    cfg: Config,
) -> Seed | None:
    steps = np.stack([a, -a, b, -b])
    tol = cfg.match_tolerance * float(min(np.linalg.norm(a), np.linalg.norm(b)))
    best: tuple[int, int] | None = None
    for p in near[:300]:
        i = index.nearest(float(p[0]), float(p[1]), 0.5)
        if i is None:
            continue
        support = neighbour_support(index, index.points[i], steps, tol)
        if support == 4:
            return Seed(i, a, b)
        if best is None or support > best[1]:
            best = (i, support)
    if best is not None and best[1] >= 3:
        return Seed(best[0], a, b)
    return None


def _bilinear(img: NDArray[np.float32], p: Points) -> NDArray[np.float64]:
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
    h: Matrix,
    t: NDArray[np.float64],
    fixed: NDArray[np.float64],
    offset: float,
    along_u: bool,
) -> Points:
    """Image points at parameter ``t`` along lattice lines ``fixed + offset``."""
    f = fixed + offset
    uv = np.stack([t, f], axis=1) if along_u else np.stack([f, t], axis=1)
    return apply_homography(h, uv)


def line_contrast(
    signal: NDArray[np.float32],
    h: Matrix,
    uv: NDArray[np.int64],
    region: Points,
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
        keep = inside_polygon(region, on)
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
    p = apply_homography(fit.homography, np.array([c, c + [1.0, 0.0], c + [0.0, 1.0]]))
    a, b = float(np.linalg.norm(p[1] - p[0])), float(np.linalg.norm(p[2] - p[0]))
    return max(a, b) / max(min(a, b), 1e-9)


def _axis_angle_error(fit: _Fit) -> float:
    """Largest angle (degrees) between the fitted u/v axes at the lattice centre and the
    measured line-family directions. A basis that mixes the families (e.g. u + v) fails here."""
    c = fit.uv.mean(axis=0)
    p = apply_homography(fit.homography, np.array([c, c + [1.0, 0.0], c + [0.0, 1.0]]))
    worst = 0.0
    for step, key in ((p[1] - p[0], "theta_u_deg"), (p[2] - p[0], "theta_v_deg")):
        ang = float(np.degrees(np.arctan2(step[1], step[0])))
        d = abs(ang - float(fit.measured[key])) % 180.0
        worst = max(worst, min(d, 180.0 - d))
    return worst


@dataclass(frozen=True)
class GridConfidence:
    """The measurements behind a detection, all kept so a caller can apply its own policy."""

    points: int  # lattice intersections matched and used in the final fit
    candidates_assigned: int  # intersections given grid coordinates before the robust fit
    inlier_ratio: float  # points / candidates_assigned
    rms_px: float  # reprojection RMS of the points under the homography
    lines_u: int  # distinct lattice lines of each family with at least 3 supporting points
    lines_v: int
    line_contrast: float  # grey levels: mean(cell interiors) - mean(on lattice lines)
    coverage: float  # matched / predicted lattice points inside the board region
    axis_angle_error_deg: float  # largest angle between a fitted axis and its line family
    # matched / predicted points inside the region with enough matched lattice neighbours
    neighbour_coverage: float = 0.0
    step_ratio: float = 1.0  # longer / shorter lattice step at the lattice centre


def _acceptance(c: GridConfidence, cfg: Config) -> str | None:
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


# --- detection ------------------------------------------------------------------------------


def _grey(image: FloatImage) -> NDArray[np.uint8]:
    """A float image scaled to 0..255, to show as a stage."""
    top = float(image.max()) or 1.0
    return np.asarray(np.clip(image * (255.0 / top), 0, 255), dtype=np.uint8)


def _dots(gray: FloatImage, points: Points) -> NDArray[np.uint8]:
    """The frame in grey with a 3 x 3 red dot at each point, to show as a stage."""
    grey = np.asarray(np.clip(gray, 0, 255), dtype=np.uint8)
    out = np.asarray(cv2.cvtColor(grey, cv2.COLOR_GRAY2RGB), dtype=np.uint8)
    h, w = gray.shape
    for x, y in points:
        col, row = int(x + 0.5), int(y + 0.5)
        out[max(row - 1, 0) : min(row + 2, h), max(col - 1, 0) : min(col + 2, w)] = (255, 0, 0)
    return out


@dataclass(frozen=True)
class Grid:
    """An accepted lattice."""

    homography: Matrix  # grid (u, v, 1) to image pixels
    region: Points  # convex hull of the matched crossings, image pixels
    region_uv: tuple[int, int, int, int]  # u_min, u_max, v_min, v_max
    matched: Points  # the crossings the lattice was fitted to
    confidence: GridConfidence


def detect(image: NDArray[np.uint8], cfg: Config, show: ShowStage | None = None) -> Grid | _Refusal:
    """Find the build-mode grid in an RGB frame, or say which test failed. No fallback guess."""
    gray = to_gray(image)
    mask = search_mask(gray.shape, cfg)
    fit = _fit_lattice(gray, mask, cfg, show)
    if isinstance(fit, _Refusal):
        return fit
    res = residuals(fit.homography, fit.uv.astype(np.float64), fit.xy)
    rms = float(np.sqrt(np.mean(res**2)))
    region = convex_hull(fit.xy)
    lines_u = int(sum(np.sum(fit.uv[:, 1] == v) >= 3 for v in np.unique(fit.uv[:, 1])))
    lines_v = int(sum(np.sum(fit.uv[:, 0] == u) >= 3 for u in np.unique(fit.uv[:, 0])))
    contrast = line_contrast(gray, fit.homography, fit.uv, region, mask)
    # Coverage: matched points over lattice points predicted inside the region.
    u0, v0 = fit.uv.min(axis=0)
    u1, v1 = fit.uv.max(axis=0)
    gu, gv = np.meshgrid(np.arange(u0, u1 + 1), np.arange(v0, v1 + 1))
    grid = np.stack([gu.ravel(), gv.ravel()], axis=1).astype(np.float64)
    inside = inside_polygon(region, apply_homography(fit.homography, grid))
    # Matched points on the hull's edge may test as outside; count them as predicted.
    matched_keys = {(int(a), int(b)) for a, b in fit.uv}
    on_edge = np.array([(int(a), int(b)) in matched_keys for a, b in grid], dtype=bool)
    predicted = int((inside | on_edge).sum())
    conf = GridConfidence(
        points=len(fit.uv),
        candidates_assigned=fit.assigned,
        inlier_ratio=round(len(fit.uv) / max(fit.assigned, 1), 4),
        rms_px=round(rms, 4),
        lines_u=lines_u,
        lines_v=lines_v,
        line_contrast=round(contrast, 3),
        coverage=round(len(fit.uv) / max(predicted, 1), 4),
        axis_angle_error_deg=round(_axis_angle_error(fit), 3),
        neighbour_coverage=round(neighbour_coverage(fit.uv, inside, cfg.coverage_neighbours), 4),
        step_ratio=round(_step_ratio(fit), 4),
    )
    failure = _acceptance(conf, cfg)
    if failure is not None:
        return _Refusal("below-threshold", failure, {**fit.measured, **conf.__dict__})
    u_max, v_max = (int(x) for x in fit.uv.max(axis=0))
    return Grid(fit.homography, region, (0, u_max, 0, v_max), fit.xy, conf)


# --- the pipeline ---------------------------------------------------------------------------


class Data(BaseModel):
    """The measurements behind the detection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    region_uv: tuple[int, int, int, int]
    points: int
    inlier_ratio: float
    rms_px: float
    line_contrast: float
    coverage: float
    neighbour_coverage: float
    step_ratio: float


class Pipeline:
    contract: ClassVar[int] = CONTRACT_MAJOR
    stages: ClassVar[tuple[str, ...]] = ("ridges", "crossings", "candidates", "lattice")
    labels: ClassVar[Collection[str]] = ("grid",)
    data_model: ClassVar[type[BaseModel]] = Data
    config_model: ClassVar[type[BaseModel]] = Config

    def open(self, config: Config | None = None) -> Session:
        return Session(config or Config())


class Session:
    def __init__(self, config: Config) -> None:
        self.config = config

    def process(self, frame: Frame) -> Result:
        return self.process_stages(frame, None)

    def process_stages(self, frame: Frame, show: ShowStage | None) -> Result:
        grid = detect(frame.pixels, self.config, show)
        if isinstance(grid, _Refusal):
            refusal = Refusal(code=grid.reason, detail=grid.detail)
            return Result(frame_id=frame.frame_id, status="refused", refusal=refusal)
        if show:
            show("lattice", _dots(to_gray(frame.pixels), grid.matched))
        c = grid.confidence
        seen = Observation(
            key="grid",
            kind="grid",
            label="grid",
            polygon=tuple((round(float(x), 2), round(float(y), 2)) for x, y in grid.region),
            data=Data(
                region_uv=grid.region_uv,
                points=c.points,
                inlier_ratio=c.inlier_ratio,
                rms_px=c.rms_px,
                line_contrast=c.line_contrast,
                coverage=c.coverage,
                neighbour_coverage=c.neighbour_coverage,
                step_ratio=c.step_ratio,
            ).model_dump(),
        )
        (a, b, c_), (d, e, f), (g, h, i) = grid.homography.tolist()
        space = Space(name="grid", to_image=((a, b, c_), (d, e, f), (g, h, i)))
        return Result(frame_id=frame.frame_id, status="ok", spaces=(space,), observations=(seen,))

    def close(self) -> None:
        pass


pipeline = Pipeline()
