"""Pure-numpy geometry for lattice fitting: homographies, orientation families, spacing,
lattice growing and point matching. No OpenCV, so all of it is testable on plain arrays."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

Points = NDArray[np.float64]  # shape (n, 2)
Matrix = NDArray[np.float64]  # shape (3, 3)


# --- homographies -------------------------------------------------------------------------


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


# --- orientation families -----------------------------------------------------------------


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


# --- spacing ------------------------------------------------------------------------------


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


# --- point lookup -------------------------------------------------------------------------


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


# --- lattice growing ----------------------------------------------------------------------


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
    it, so the growth follows a slowly varying (perspective) lattice. A point already assigned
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


# --- polygons -----------------------------------------------------------------------------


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
