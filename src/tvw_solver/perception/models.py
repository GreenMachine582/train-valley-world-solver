"""Data contracts for grid detection: configuration, the fitted lattice model and the refusal.

Everything here is plain data: no OpenCV. Coordinates are image pixels of the frame given to
`detect_grid`, x to the right and y down, with (0, 0) at the top-left corner of the top-left
pixel's centre (OpenCV's convention). Grid coordinates (u, v) are defined in `grid.py`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

Method = Literal["pair-diff", "single-frame"]


@dataclass(frozen=True)
class GridDetectionConfig:
    """Every threshold the detector uses. Defaults were set on the EXP-002 frames (EXP-003)."""

    # Screen margins left out of the search (HUD and toolbars), in pixels. Calibration data for
    # the 1440 x 1080 client area seen in EXP-001/EXP-002: the HUD rows and side toolbars.
    margin_top: int = 80
    margin_bottom: int = 80
    margin_left: int = 100
    margin_right: int = 100

    # Pair alignment (pair-diff only). Phase correlation of the two frames.
    max_shift_px: float = 3.0  # refuse above this: the camera moved
    align_min_shift_px: float = 0.25  # below this the shift is ignored, above it is corrected
    min_alignment_response: float = 0.3  # phase-correlation peak below this: not the same view

    # Line filter. Dark thin lines: Hessian of a Gaussian at this scale (pixels).
    ridge_sigma: float = 1.0
    # A line pixel belongs to a family when its orientation is within this many degrees.
    family_tolerance_deg: float = 12.0
    # Smoothing along each family's direction (pixels), before intersections are scored.
    along_line_length: int = 7
    # Orientation histogram weights are the line strengths clipped at this percentile.
    orientation_weight_percentile: float = 90.0
    # Orientation search: the two families must be at least this far apart (degrees).
    min_family_separation_deg: float = 30.0

    # Intersection candidates: local maxima of the crossing score, no closer than this (px).
    nms_radius: int = 5
    # Candidates are local maxima above this fraction of the 99.5th percentile crossing score.
    candidate_rel_threshold: float = 0.15
    max_candidates: int = 6000

    # Lattice spacing search range (pixels between neighbouring intersections along a line).
    min_spacing_px: float = 10.0
    max_spacing_px: float = 120.0
    # Matching tolerance for a predicted lattice point, as a fraction of the local spacing.
    match_tolerance: float = 0.25
    ransac_threshold_px: float = 2.0
    ransac_iterations: int = 500
    refine_iterations: int = 4
    # Half-step check: when this share of matched points has one parity on an axis, the step on
    # that axis was half the true spacing; it is doubled and the fit repeated.
    parity_ratio: float = 0.85
    random_seed: int = 0

    # Acceptance: below any of these the result is GridNotFound.
    min_points: int = 100
    min_lines_per_family: int = 4
    min_inlier_ratio: float = 0.7
    max_rms_px: float = 1.2
    # Hull coverage: matched over predicted lattice points inside the region. Not gated by
    # default since EXP-006: it also counts crossings hidden by buildings, hills, clouds and
    # locked ground, so it fell to 0.48-0.58 on correct wide-zoom lattices, while a half-step
    # lattice can still reach 0.53. Kept so an older profile's config reproduces its results.
    min_coverage: float = 0.0
    # Neighbour coverage: matched over predicted lattice points inside the region that have at
    # least `coverage_neighbours` of their 8 lattice neighbours matched. Occluded patches drop
    # out; a lattice at half the true step on either axis scores 0, because its matched points
    # never have more than 2 matched neighbours and its unmatched in-between points have 4-6.
    min_neighbour_coverage: float = 0.6
    coverage_neighbours: int = 4
    # Longer over shorter lattice step at the lattice centre. The grid's two steps were within
    # 1.07x of each other on every accepted frame in EXP-003 to EXP-006; a basis that mixes the
    # families, such as (u + v, v), has the same crossings but one step about 1.5x the other
    # (EXP-006, pan-004 over locked ground). No coverage measure can see that, so it is checked.
    max_step_ratio: float = 1.25
    # The fitted u and v axes must run along the measured line families (degrees).
    max_axis_angle_error_deg: float = 6.0
    # Mean darkening on the lattice lines relative to cell interiors (grey levels of 255).
    min_line_contrast: float = 0.6

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GridDetectionConfig:
        """Build from a mapping, refusing unknown keys so a typo cannot pass silently."""
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unknown grid detection config keys: {', '.join(unknown)}")
        return cls(**data)


@dataclass(frozen=True)
class InputImage:
    """Where an input image came from: a path if it was read from disk, and its content hash.

    The hash is the capture sidecar's: ``sha256:`` over ``"<w>x<h>:"`` and the RGB bytes, so a
    saved frame can be matched to its ``tvw-recon`` sidecar.
    """

    role: Literal["image", "reference"]
    content_hash: str
    width: int
    height: int
    path: str | None = None


@dataclass(frozen=True)
class Provenance:
    inputs: tuple[InputImage, ...]
    config: GridDetectionConfig
    solver_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "inputs": [asdict(i) for i in self.inputs],
            "config": self.config.to_dict(),
            "solver_version": self.solver_version,
        }


@dataclass(frozen=True)
class Alignment:
    """Global translation between image and reference, from phase correlation."""

    dx: float
    dy: float
    response: float
    corrected: bool

    @property
    def shift(self) -> float:
        return float((self.dx**2 + self.dy**2) ** 0.5)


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


@dataclass(frozen=True)
class GridModel:
    """A projective lattice fitted to the grid lines the game draws in build modes.

    ``homography`` maps grid coordinates (u, v, 1) to image pixels (x, y, w): integer (u, v)
    are line intersections, and cell (u, v) is the square [u, u+1] x [v, v+1]. The lattice is
    only defined up to an integer shift and the symmetries of a square grid; the canonical
    choice is documented in `grid.py`. No claim is made about which board cell is which in the
    game's own terms.
    """

    homography: tuple[tuple[float, ...], ...]
    region: tuple[tuple[float, float], ...]  # convex hull of the matched points (image px)
    region_uv: tuple[int, int, int, int]  # u_min, u_max, v_min, v_max of matched points
    confidence: GridConfidence
    method: Method
    grid_frame: Literal["image", "reference"]  # which input showed the grid lines
    alignment: Alignment | None
    provenance: Provenance
    found: Literal[True] = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "found": True,
            "method": self.method,
            "grid_frame": self.grid_frame,
            "homography": [list(r) for r in self.homography],
            "region": [list(p) for p in self.region],
            "region_uv": list(self.region_uv),
            "confidence": asdict(self.confidence),
            "alignment": None if self.alignment is None else asdict(self.alignment),
            "provenance": self.provenance.to_dict(),
        }


Reason = Literal[
    "camera-moved",
    "not-same-view",
    "size-mismatch",
    "no-line-families",
    "too-few-candidates",
    "no-spacing",
    "no-lattice",
    "below-threshold",
]


@dataclass(frozen=True)
class GridNotFound:
    """Detection refused. ``reason`` is the first test that failed; ``measured`` has the values."""

    reason: Reason
    detail: str
    method: Method
    provenance: Provenance
    measured: dict[str, Any] = field(default_factory=dict)
    found: Literal[False] = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "found": False,
            "reason": self.reason,
            "detail": self.detail,
            "method": self.method,
            "measured": self.measured,
            "provenance": self.provenance.to_dict(),
        }
