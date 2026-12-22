"""Terrain offsets: where the game's grid crossings sit against a frame's flat board homography.

A frame's ``board_to_screen`` homography (calibration.py) maps one board plane to pixels. The
game draws its grid on 3-D terrain, so on raised or lowered ground the crossings are off that
plane's prediction (EXP-008 in experiments/experiment-log.md). The tools:

- `fit_camera` reads a pinhole camera out of the homography. With square pixels and a given
  principal point, the board's u and v axes must be orthogonal in camera space, which fixes the
  focal length. The camera then projects board points with a height (`CameraFit.project`),
  heights in board-cell lengths, positive towards the camera.
- `crossing_points` lists the crossing-score maxima (`grid.crossing_score`) of a frame.
- `plane_patches` groups crossings into patches that share one lattice phase: crossings one
  board step apart whose fractional board coordinates agree. A patch is a stretch of grid drawn
  on one plane parallel to the board.
- `fit_patch_height` finds the integer relabelling and the height that put a patch's crossings
  on the camera's lattice at that height, with the residual of the best and the runner-up
  relabelling. A screen offset alone is ambiguous: raising a vertex by about two cells moves it
  onto another vertex's flat position. Perspective makes that period change across the screen,
  so over a patch of some size the wrong relabellings leave large residuals.

Nothing here decides what a height means in the game: the offsets are measurements.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from tvw_solver.perception import filters, lattice

Matrix = NDArray[np.float64]


@dataclass(frozen=True)
class CameraFit:
    """A pinhole camera consistent with one board homography.

    ``projection`` is 3 x 4 and maps board (u, v, z, 1) to homogeneous pixels: its columns 0, 1
    and 3 are the homography, column 2 is the image of one cell length of height. ``up_camera``
    is the board's up direction in camera axes (x right, y down, z forward).
    """

    focal_px: float
    principal_point: tuple[float, float]
    elevation_deg: float  # angle of the optical axis below the horizon (90 = straight down)
    distance_cells: float  # camera centre to the board point on the optical axis
    projection: Matrix
    up_camera: tuple[float, float, float]
    axis_ratio: float  # |u axis| / |v axis| in camera space (1 for a square grid)

    def project(self, u: float, v: float, z: float = 0.0) -> tuple[float, float]:
        q = self.projection @ np.array([u, v, z, 1.0])
        return float(q[0] / q[2]), float(q[1] / q[2])

    def project_many(self, uvz: NDArray[np.float64]) -> NDArray[np.float64]:
        """Pixels of board points given as rows (u, v, z)."""
        p = np.asarray(uvz, dtype=np.float64).reshape(-1, 3)
        q = np.column_stack([p, np.ones(len(p))]) @ self.projection.T
        return np.asarray(q[:, :2] / q[:, 2:3], dtype=np.float64)

    def height_direction(self, u: float, v: float) -> tuple[float, float]:
        """Unit screen vector along which a small rise at (u, v) moves the vertex."""
        x0, y0 = self.project(u, v, 0.0)
        x1, y1 = self.project(u, v, 1e-3)
        d = np.array([x1 - x0, y1 - y0])
        n = float(np.linalg.norm(d))
        return float(d[0] / n), float(d[1] / n)

    def height_for(
        self, u: float, v: float, x: float, y: float, z_max: float = 20.0
    ) -> tuple[float, float]:
        """The height z whose projection at (u, v) is nearest pixel (x, y), and the remaining
        distance (pixels) from (x, y) to that projected vertical."""
        z = 0.0
        target = np.array([x, y])
        for _ in range(8):  # Gauss-Newton on a nearly linear 1-D problem
            p0 = np.array(self.project(u, v, z))
            j = (np.array(self.project(u, v, z + 1e-3)) - p0) / 1e-3
            z += float(j @ (target - p0) / max(float(j @ j), 1e-12))
            z = float(np.clip(z, -z_max, z_max))
        return z, float(np.linalg.norm(np.array(self.project(u, v, z)) - target))


def fit_camera(homography: Matrix, principal_point: tuple[float, float]) -> CameraFit | None:
    """The pinhole camera behind a board homography, or None when the homography has no
    usable perspective (an affine map fixes no focal length).

    Assumes square pixels, no skew and the given principal point. With the principal point
    removed, the u and v columns h1, h2 must satisfy h1' w h2 = 0 for w = diag(1, 1, f^2), which
    gives f. The equal-length condition is not used to fit, because a grid near 45 degrees to
    the screen leaves it ill-conditioned; ``axis_ratio`` reports it as a check.
    """
    cx, cy = principal_point
    h = np.asarray(homography, dtype=np.float64)
    shift = np.array([[1.0, 0.0, -cx], [0.0, 1.0, -cy], [0.0, 0.0, 1.0]])
    g = shift @ h
    g1, g2 = g[:, 0], g[:, 1]
    den = g1[2] * g2[2]
    if abs(den) < 1e-15:
        return None
    f2 = -(g1[0] * g2[0] + g1[1] * g2[1]) / den
    if not np.isfinite(f2) or f2 <= 0:
        return None
    f = float(np.sqrt(f2))
    k = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]])
    m = np.linalg.inv(k) @ h
    # Visible board points have w > 0 in the stored homography (H[2,2] = 1), so m maps to
    # camera space with positive depth and needs no sign flip.
    n1, n2 = float(np.linalg.norm(m[:, 0])), float(np.linalg.norm(m[:, 1]))
    s = float(np.sqrt(n1 * n2))
    up = np.cross(m[:, 0], m[:, 1]) / (n1 * n2)
    if float(up @ m[:, 2]) > 0:  # up points from the board towards the camera
        up = -up
    projection = np.column_stack([h[:, 0], h[:, 1], k @ (up * s), h[:, 2]])
    elevation = float(np.degrees(np.arcsin(min(abs(float(up[2])), 1.0))))
    uv = np.linalg.solve(m[:2, :2], -m[:2, 2])  # board point on the optical axis
    depth = float(m[2, 0] * uv[0] + m[2, 1] * uv[1] + m[2, 2])
    return CameraFit(
        focal_px=f,
        principal_point=(float(cx), float(cy)),
        elevation_deg=elevation,
        distance_cells=depth / s,
        projection=projection,
        up_camera=(float(up[0]), float(up[1]), float(up[2])),
        axis_ratio=n1 / n2,
    )


def local_pitch(homography: Matrix, u: float, v: float) -> float:
    """Mean screen length (pixels) of the four lattice edges that meet at (u, v)."""
    p = lattice.apply_homography(
        homography,
        np.array([[u, v], [u + 1, v], [u - 1, v], [u, v + 1], [u, v - 1]], dtype=np.float64),
    )
    return float(np.mean(np.linalg.norm(p[1:] - p[0], axis=1)))


def crossing_points(
    score: NDArray[np.float32], level: float, *, min_score: float = 0.15, nms_radius: int = 5
) -> tuple[lattice.Points, NDArray[np.float64]]:
    """Sub-pixel crossing-score maxima above ``min_score`` x ``level``, and their scores."""
    peaks = filters.local_maxima(score, nms_radius)
    ys, xs = np.nonzero(peaks & (score > min_score * level))
    h, w = score.shape
    keep = (xs > 0) & (ys > 0) & (xs < w - 1) & (ys < h - 1)
    xs, ys = xs[keep], ys[keep]
    pts = np.empty((len(xs), 2), dtype=np.float64)
    for k, (x, y) in enumerate(zip(xs, ys, strict=True)):
        pts[k] = _subpixel_peak(score, int(x), int(y))
    return pts, score[ys, xs].astype(np.float64)


def _subpixel_peak(score: NDArray[np.float32], x: int, y: int) -> tuple[float, float]:
    def vertex(a: float, b: float, c: float) -> float:
        den = a - 2 * b + c
        return float(np.clip(0.5 * (a - c) / den, -0.5, 0.5)) if den < 0 else 0.0

    fx = vertex(float(score[y, x - 1]), float(score[y, x]), float(score[y, x + 1]))
    fy = vertex(float(score[y - 1, x]), float(score[y, x]), float(score[y + 1, x]))
    return x + fx, y + fy


@dataclass(frozen=True)
class PlanePatch:
    """Crossings that share one lattice phase against the flat homography.

    ``labels`` are integer board coordinates relative to the patch's own phase: crossing i sits
    at about board (labels[i] + phase) on the flat plane. ``phase`` is the weighted circular
    mean of the fractional board coordinates, in (-0.5, 0.5].
    """

    points: lattice.Points
    weights: NDArray[np.float64]
    labels: NDArray[np.int64]
    phase: tuple[float, float]
    spread: float  # RMS distance (board units) of the crossings from labels + phase


def plane_patches(
    points: lattice.Points,
    weights: NDArray[np.float64],
    homography: Matrix,
    *,
    tolerance: float = 0.12,
    min_points: int = 12,
) -> list[PlanePatch]:
    """Group crossings into patches of one lattice phase, largest first.

    Two crossings are linked when their board positions (through ``homography``) differ by one
    unit step along u or v within ``tolerance`` board units. Connected groups of at least
    ``min_points`` crossings are patches. A slope links too, with a phase that drifts along
    it: `fit_patch_height` then leaves a large residual and a spread of per-crossing heights.
    """
    if len(points) == 0:
        return []
    uv = lattice.apply_homography(np.linalg.inv(np.asarray(homography, np.float64)), points)
    index = lattice.PointIndex(uv, bucket=0.5)
    parent = list(range(len(uv)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (u, v) in enumerate(uv):
        for du, dv in ((1.0, 0.0), (0.0, 1.0)):
            j = index.nearest(u + du, v + dv, tolerance)
            if j is not None:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b
    groups: dict[int, list[int]] = {}
    for i in range(len(uv)):
        groups.setdefault(find(i), []).append(i)
    patches = []
    for members in groups.values():
        if len(members) < min_points:
            continue
        idx = np.array(members, dtype=np.int64)
        w = weights[idx]
        q = uv[idx]
        phase = tuple(
            float(np.angle(np.sum(w * np.exp(2j * np.pi * q[:, k]))) / (2 * np.pi)) for k in (0, 1)
        )
        labels = np.round(q - np.array(phase)).astype(np.int64)
        spread = float(np.sqrt(np.mean(np.sum((q - labels - np.array(phase)) ** 2, axis=1))))
        patches.append(PlanePatch(points[idx], w, labels, (phase[0], phase[1]), spread))
    return sorted(patches, key=lambda p: len(p.points), reverse=True)


@dataclass(frozen=True)
class PatchHeight:
    """The plane that best explains a patch: crossing i is board vertex labels[i] + shift at
    height ``z``. ``alias_rms_px`` is the residual of the best other shift (its own best z)."""

    shift: tuple[int, int]
    z: float
    rms_px: float
    alias_shift: tuple[int, int]
    alias_z: float
    alias_rms_px: float


def fit_patch_height(
    patch: PlanePatch, camera: CameraFit, *, max_shift: int = 6
) -> PatchHeight | None:
    """Try every integer shift (a, b) with |a|, |b| <= ``max_shift``, fit one height for each
    by least squares, and return the best and the runner-up. None for fewer than 3 points."""
    if len(patch.points) < 3:
        return None
    fits: list[tuple[float, int, int, float]] = []
    for a in range(-max_shift, max_shift + 1):
        for b in range(-max_shift, max_shift + 1):
            z = _fit_height(patch, camera, a, b)
            fits.append((_rms(patch, camera, a, b, z), a, b, z))
    fits.sort()
    best, alias = fits[0], fits[1]
    return PatchHeight(
        shift=(best[1], best[2]),
        z=best[3],
        rms_px=best[0],
        alias_shift=(alias[1], alias[2]),
        alias_z=alias[3],
        alias_rms_px=alias[0],
    )


def vertex_heights(
    patch: PlanePatch, camera: CameraFit, shift: tuple[int, int]
) -> tuple[NDArray[np.int64], NDArray[np.float64], NDArray[np.float64]]:
    """Each crossing's own board vertex (labels + shift), the height that best explains its
    pixel, and the distance left from that pixel to the projected vertical."""
    verts = patch.labels + np.array(shift, dtype=np.int64)
    zs = np.empty(len(verts))
    rest = np.empty(len(verts))
    for i, ((u, v), (x, y)) in enumerate(zip(verts, patch.points, strict=True)):
        zs[i], rest[i] = camera.height_for(float(u), float(v), float(x), float(y))
    return verts, zs, rest


def _uvz(patch: PlanePatch, a: int, b: int, z: float) -> NDArray[np.float64]:
    n = len(patch.labels)
    return np.column_stack([patch.labels[:, 0] + a, patch.labels[:, 1] + b, np.full(n, z)]).astype(
        np.float64
    )


def _rms(patch: PlanePatch, camera: CameraFit, a: int, b: int, z: float) -> float:
    d = camera.project_many(_uvz(patch, a, b, z)) - patch.points
    return float(np.sqrt(np.mean(np.sum(d**2, axis=1))))


def _fit_height(patch: PlanePatch, camera: CameraFit, a: int, b: int) -> float:
    z = 0.0
    for _ in range(8):
        r = (camera.project_many(_uvz(patch, a, b, z)) - patch.points).ravel()
        j = ((camera.project_many(_uvz(patch, a, b, z + 1e-3)) - patch.points).ravel() - r) / 1e-3
        z -= float(j @ r) / max(float(j @ j), 1e-12)
        z = float(np.clip(z, -40.0, 40.0))
    return z
