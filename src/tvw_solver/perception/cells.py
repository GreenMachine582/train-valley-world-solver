"""Cell classification: what each board cell looks like, on a calibrated frame.

The calibrated lattice gives every board cell a screen polygon (`FrameCalibration`), so object
and tile detection becomes per-cell classification. For each cell fully inside the frame (HUD
margins excluded):

1. The cell is resampled to a ``patch_size`` square through the board-to-screen homography,
   leaving out an ``inset`` band at the edges so the grid lines and the neighbours do not leak in.
2. Seven colour and texture features are measured on the patch (`FEATURES`): mean L*, a* and b*,
   the spread of L* and of chroma, the mean Sobel gradient of L*, and the 10-90 percentile range
   of L*.
3. A diagonal Gaussian per class (`CellModel`, fitted on labelled cells by `fit_cell_model`)
   scores the features. The class with the highest likelihood wins, with a confidence from the
   tempered posterior over the classes. A cell is reported as ``unknown`` when the confidence is
   below ``min_confidence`` or the cell is further than ``max_distance`` (squared standardised
   distance) from the winning class: no guess is made for a cell that fits no class well.

The classes are named by appearance (EXP-007 in experiments/experiment-log.md); what they mean
in the game is not verified. Every threshold is in `CellClassifierConfig`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field, fields
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from tvw_solver import __version__
from tvw_solver.perception import filters, lattice
from tvw_solver.perception.calibration import FrameCalibration

log = logging.getLogger(__name__)

DETECTOR_VERSION = "cells-1"
CLASSES: tuple[str, ...] = ("plain-ground", "padlock-tile", "red-tile", "dark-terrain", "object")
UNKNOWN = "unknown"
FEATURES: tuple[str, ...] = (
    "l_mean",
    "a_mean",
    "b_mean",
    "l_std",
    "chroma_std",
    "grad_mean",
    "l_spread",
)
UnknownReason = Literal["low-confidence", "far-from-classes"]
FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class CellClassifierConfig:
    """Every threshold the cell classifier uses. Defaults set on the EXP-007 train split."""

    # Resampling: each cell becomes a patch_size x patch_size patch, leaving out `inset` (a
    # fraction of the cell side) at every edge, where the grid lines and the neighbours are.
    patch_size: int = 16
    inset: float = 0.12
    # HUD margins (px) a cell must lie inside to be classified: the GridDetectionConfig defaults,
    # calibration data for the 1440 x 1080 client area.
    margin_top: int = 80
    margin_bottom: int = 80
    margin_left: int = 100
    margin_right: int = 100
    # Cells smaller than this on screen (square root of the polygon area, px) are skipped.
    min_cell_px: float = 10.0
    # Fitting: per-feature floor on each class's standard deviation (in FEATURES order), so a
    # class seen in few frames is not fitted tighter than one frame can show.
    std_floor: tuple[float, ...] = (3.0, 2.0, 2.0, 1.0, 1.0, 3.0, 3.0)
    # Decision: the posterior is softmax(log-likelihood / temperature); the features are
    # correlated, so the untempered posterior is overconfident.
    temperature: float = 4.0
    # A cell is unknown below this confidence, or beyond this squared standardised distance
    # (summed over the features) from the winning class.
    min_confidence: float = 0.6
    max_distance: float = 24.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["std_floor"] = list(self.std_floor)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CellClassifierConfig:
        """Build from a mapping, refusing unknown keys so a typo cannot pass silently."""
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unknown cell classifier config keys: {', '.join(unknown)}")
        d = dict(data)
        if "std_floor" in d:
            d["std_floor"] = tuple(float(x) for x in d["std_floor"])
            if len(d["std_floor"]) != len(FEATURES):
                raise ValueError(f"std_floor needs {len(FEATURES)} values, one per feature")
        return cls(**d)


@dataclass(frozen=True)
class ClassStats:
    """One class of the model: how many cells it was fitted on, feature means and std devs."""

    name: str
    count: int
    mean: tuple[float, ...]
    std: tuple[float, ...]  # with the floor applied


@dataclass(frozen=True)
class CellModel:
    """Per-class diagonal Gaussians over `FEATURES`, and what they were fitted on."""

    detector_version: str
    features: tuple[str, ...]
    classes: tuple[ClassStats, ...]
    std_floor: tuple[float, ...]
    trained_on: tuple[dict[str, Any], ...] = ()  # label files: path, frame id, hash, cells

    @property
    def class_names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.classes)

    @property
    def model_id(self) -> str:
        """``sha256:`` over the model's canonical JSON: names the exact model in provenance."""
        blob = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "tvw-cell-model",
            "schema": 1,
            "detector_version": self.detector_version,
            "features": list(self.features),
            "std_floor": list(self.std_floor),
            "classes": [
                {"name": c.name, "count": c.count, "mean": list(c.mean), "std": list(c.std)}
                for c in self.classes
            ],
            "trained_on": [dict(t) for t in self.trained_on],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CellModel:
        if d.get("kind") != "tvw-cell-model" or d.get("schema") != 1:
            raise ValueError("not a tvw-cell-model schema 1 document")
        features = tuple(str(f) for f in d["features"])
        if features != FEATURES:
            raise ValueError(f"model features {features} differ from this detector's {FEATURES}")
        return cls(
            detector_version=str(d["detector_version"]),
            features=features,
            classes=tuple(
                ClassStats(
                    str(c["name"]),
                    int(c["count"]),
                    tuple(float(x) for x in c["mean"]),
                    tuple(float(x) for x in c["std"]),
                )
                for c in d["classes"]
            ),
            std_floor=tuple(float(x) for x in d["std_floor"]),
            trained_on=tuple(dict(t) for t in d.get("trained_on", [])),
        )

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=1) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> CellModel:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def default_model() -> CellModel:
    """The model shipped with the package: fitted on the EXP-007 train split."""
    text = resources.files("tvw_solver.perception").joinpath("cell_model.json").read_text("utf-8")
    return CellModel.from_dict(json.loads(text))


@dataclass(frozen=True)
class CellObservation:
    """One classified cell. ``label`` is a class name or ``unknown``; ``best_class`` is the
    class that scored highest either way, so an unknown still says what it was closest to."""

    u: int
    v: int
    label: str
    best_class: str
    confidence: float
    distance: float
    polygon: tuple[tuple[float, float], ...]
    unknown_reason: UnknownReason | None = None
    features: tuple[float, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "u": self.u,
            "v": self.v,
            "label": self.label,
            "best_class": self.best_class,
            "confidence": round(self.confidence, 4),
            "distance": round(self.distance, 3),
            "unknown_reason": self.unknown_reason,
            "polygon": [[round(x, 2), round(y, 2)] for x, y in self.polygon],
            "features": dict(zip(FEATURES, (round(f, 3) for f in self.features), strict=True)),
        }


@dataclass(frozen=True)
class CellProvenance:
    frame_id: str
    image_path: str | None
    content_hash: str
    calibration: dict[str, Any]
    detector_version: str
    model_id: str
    features: tuple[str, ...]
    config: CellClassifierConfig
    solver_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "image_path": self.image_path,
            "content_hash": self.content_hash,
            "calibration": self.calibration,
            "detector_version": self.detector_version,
            "model_id": self.model_id,
            "features": list(self.features),
            "config": self.config.to_dict(),
            "solver_version": self.solver_version,
        }


@dataclass(frozen=True)
class CellClassification:
    observations: tuple[CellObservation, ...]
    provenance: CellProvenance
    counts: dict[str, int] = field(default_factory=dict)

    def get(self, u: int, v: int) -> CellObservation | None:
        for o in self.observations:
            if o.u == u and o.v == v:
                return o
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "tvw-cell-observations",
            "schema": 1,
            "counts": dict(self.counts),
            "provenance": self.provenance.to_dict(),
            "observations": [o.to_dict() for o in self.observations],
        }


# -- geometry ----------------------------------------------------------------------------------


def candidate_cells(
    frame: FrameCalibration, config: CellClassifierConfig | None = None
) -> list[tuple[int, int]]:
    """Board cells whose whole polygon lies inside the frame minus the HUD margins and whose
    size on screen is at least ``min_cell_px``, in (u, v) order."""
    cfg = config or CellClassifierConfig()
    x0, x1 = float(cfg.margin_left), float(frame.width - cfg.margin_right)
    y0, y1 = float(cfg.margin_top), float(frame.height - cfg.margin_bottom)
    if x1 <= x0 or y1 <= y0:
        return []
    h = frame.board_to_screen_matrix
    corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)
    uv = lattice.apply_homography(np.linalg.inv(h), corners)
    u_lo, v_lo = np.floor(uv.min(axis=0)).astype(int) - 1
    u_hi, v_hi = np.ceil(uv.max(axis=0)).astype(int) + 1
    us, vs = np.meshgrid(np.arange(u_lo, u_hi + 1), np.arange(v_lo, v_hi + 1), indexing="ij")
    cells = np.stack([us.ravel(), vs.ravel()], axis=1)
    offs = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
    pts = lattice.apply_homography(h, (cells[:, None, :] + offs[None]).reshape(-1, 2))
    poly = pts.reshape(-1, 4, 2)
    inside = (
        (poly[..., 0] >= x0) & (poly[..., 0] <= x1) & (poly[..., 1] >= y0) & (poly[..., 1] <= y1)
    ).all(axis=1)
    px, py = poly[..., 0], poly[..., 1]
    area = 0.5 * np.abs(
        (px * np.roll(py, -1, axis=1)).sum(axis=1) - (py * np.roll(px, -1, axis=1)).sum(axis=1)
    )
    keep = inside & (np.sqrt(area) >= cfg.min_cell_px)
    return [(int(u), int(v)) for u, v in cells[keep]]


def cell_patches(
    image: filters.RgbArray,
    board_to_screen: lattice.Matrix,
    cells: list[tuple[int, int]],
    config: CellClassifierConfig | None = None,
) -> NDArray[np.float32]:
    """Each cell resampled to a square patch: float32 RGB 0..1, shape (n, size, size, 3).

    Patch pixel (i, j) (row i, column j) samples board point
    (u + t_j, v + t_i) with t running from ``inset`` to 1 - ``inset``.
    """
    cfg = config or CellClassifierConfig()
    n = cfg.patch_size
    if not cells:
        return np.zeros((0, n, n, 3), np.float32)
    t = cfg.inset + (np.arange(n) + 0.5) / n * (1.0 - 2.0 * cfg.inset)
    tu, tv = np.meshgrid(t, t, indexing="xy")  # tu varies along columns, tv along rows
    c = np.asarray(cells, dtype=np.float64)
    bu = c[:, 0, None, None] + tu[None]
    bv = c[:, 1, None, None] + tv[None]
    xy = lattice.apply_homography(board_to_screen, np.stack([bu.ravel(), bv.ravel()], axis=1))
    map_x = xy[:, 0].reshape(len(cells) * n, n).astype(np.float32)
    map_y = xy[:, 1].reshape(len(cells) * n, n).astype(np.float32)
    rgb = filters.sample_at(image, map_x, map_y)
    return rgb.reshape(len(cells), n, n, 3)


# -- features --------------------------------------------------------------------------------


def patch_features(patches: NDArray[np.float32]) -> FloatArray:
    """`FEATURES` for each patch: shape (n, 7)."""
    if len(patches) == 0:
        return np.zeros((0, len(FEATURES)), np.float64)
    n, s = patches.shape[0], patches.shape[1]
    lab = filters.rgb_to_lab(patches.reshape(n * s, s, 3)).reshape(n, s, s, 3)
    lum, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    grad = filters.gradient_magnitude(lum.reshape(n * s, s)).reshape(n, s, s)
    # The Sobel response at a patch's first and last rows/columns mixes in its neighbour in the
    # stacked image (or the border): use the interior only.
    grad = grad[:, 1:-1, 1:-1]
    flat = lum.reshape(n, -1).astype(np.float64)
    p10, p90 = np.percentile(flat, [10, 90], axis=1)
    chroma = np.hypot(a, b).reshape(n, -1)
    return np.stack(
        [
            flat.mean(axis=1),
            a.reshape(n, -1).mean(axis=1),
            b.reshape(n, -1).mean(axis=1),
            flat.std(axis=1),
            chroma.std(axis=1),
            grad.reshape(n, -1).mean(axis=1),
            p90 - p10,
        ],
        axis=1,
    ).astype(np.float64)


def cell_features(
    image: filters.RgbArray,
    frame: FrameCalibration,
    cells: list[tuple[int, int]],
    config: CellClassifierConfig | None = None,
) -> FloatArray:
    """`FEATURES` for the given board cells of a calibrated frame: shape (n, 7)."""
    return patch_features(cell_patches(image, frame.board_to_screen_matrix, cells, config))


# -- model -----------------------------------------------------------------------------------


def fit_cell_model(
    features: FloatArray,
    labels: list[str],
    config: CellClassifierConfig | None = None,
    trained_on: tuple[dict[str, Any], ...] = (),
) -> CellModel:
    """Per-class means and floored standard deviations. Labels outside `CLASSES` are ignored
    (``other`` marks cells that should come out unknown, not a class to learn)."""
    cfg = config or CellClassifierConfig()
    x = np.asarray(features, dtype=np.float64)
    y = np.asarray(labels)
    floor = np.asarray(cfg.std_floor, dtype=np.float64)
    stats = []
    for name in CLASSES:
        m = y == name
        if not m.any():
            continue
        mean = x[m].mean(axis=0)
        std = np.sqrt(x[m].var(axis=0) + floor**2)
        stats.append(
            ClassStats(
                name, int(m.sum()), tuple(float(f) for f in mean), tuple(float(f) for f in std)
            )
        )
    if not stats:
        raise ValueError("no labelled cells of any known class to fit")
    return CellModel(DETECTOR_VERSION, FEATURES, tuple(stats), tuple(cfg.std_floor), trained_on)


@dataclass(frozen=True)
class Scores:
    best: NDArray[np.int64]  # index into the model's classes
    confidence: FloatArray
    distance: FloatArray  # squared standardised distance to the best class


def score(model: CellModel, features: FloatArray, temperature: float) -> Scores:
    """Diagonal-Gaussian log-likelihoods per class, tempered posterior and distances."""
    x = np.asarray(features, dtype=np.float64)
    mu = np.array([c.mean for c in model.classes], dtype=np.float64)  # (k, d)
    sd = np.array([c.std for c in model.classes], dtype=np.float64)
    z2 = (((x[:, None, :] - mu[None]) / sd[None]) ** 2).sum(axis=2)  # (n, k)
    ll = -0.5 * z2 - np.log(sd).sum(axis=1)[None]
    t = ll / max(temperature, 1e-9)
    p = np.exp(t - t.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    best = ll.argmax(axis=1)
    idx = np.arange(len(x))
    return Scores(best.astype(np.int64), p[idx, best], z2[idx, best])


@dataclass(frozen=True)
class ClassScores:
    """Every class's score for each feature row, columns in the model's class order."""

    posterior: FloatArray  # (n, k) tempered posterior, rows sum to 1
    distance: FloatArray  # (n, k) squared standardised distance


def class_scores(model: CellModel, features: FloatArray, temperature: float) -> ClassScores:
    """The per-class posterior and distance behind `score` (which keeps only the best class)."""
    x = np.asarray(features, dtype=np.float64)
    mu = np.array([c.mean for c in model.classes], dtype=np.float64)
    sd = np.array([c.std for c in model.classes], dtype=np.float64)
    z2 = (((x[:, None, :] - mu[None]) / sd[None]) ** 2).sum(axis=2)
    ll = -0.5 * z2 - np.log(sd).sum(axis=1)[None]
    t = ll / max(temperature, 1e-9)
    p = np.exp(t - t.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    return ClassScores(p, z2)


def decide(
    model: CellModel, features: FloatArray, config: CellClassifierConfig | None = None
) -> list[tuple[str, str, float, float, UnknownReason | None]]:
    """(label, best class, confidence, distance, unknown reason) for each feature row."""
    cfg = config or CellClassifierConfig()
    if len(features) == 0:
        return []
    s = score(model, features, cfg.temperature)
    names = model.class_names
    out: list[tuple[str, str, float, float, UnknownReason | None]] = []
    for k, conf, dist in zip(s.best, s.confidence, s.distance, strict=True):
        best = names[int(k)]
        reason: UnknownReason | None = None
        if dist > cfg.max_distance:
            reason = "far-from-classes"
        elif conf < cfg.min_confidence:
            reason = "low-confidence"
        out.append((UNKNOWN if reason else best, best, float(conf), float(dist), reason))
    return out


# -- classification --------------------------------------------------------------------------


def classify_cells(
    image: filters.RgbArray,
    frame: FrameCalibration,
    model: CellModel | None = None,
    config: CellClassifierConfig | None = None,
    *,
    cells: list[tuple[int, int]] | None = None,
    calibration_ref: dict[str, Any] | None = None,
    image_path: Path | None = None,
) -> CellClassification:
    """Classify board cells of a calibrated frame (all candidate cells unless ``cells`` given).

    ``image`` must be the frame that ``frame`` was calibrated on: its content hash is checked.
    ``calibration_ref`` (for example the profile path) goes into the provenance with the
    frame's offset and registration anchor.
    """
    cfg = config or CellClassifierConfig()
    mdl = model or default_model()
    if image.shape[0] != frame.height or image.shape[1] != frame.width:
        raise ValueError(
            f"image is {image.shape[1]}x{image.shape[0]}, calibration says "
            f"{frame.width}x{frame.height}"
        )
    digest = filters.content_hash(image)
    if digest != frame.content_hash:
        raise ValueError(f"image content hash {digest} differs from the calibrated frame's")
    todo = candidate_cells(frame, cfg) if cells is None else list(cells)
    feats = cell_features(image, frame, todo, cfg)
    decisions = decide(mdl, feats, cfg)
    observations = tuple(
        CellObservation(
            u,
            v,
            label,
            best,
            conf,
            dist,
            frame.board_cell_polygon(u, v),
            reason,
            tuple(float(f) for f in row),
        )
        for (u, v), (label, best, conf, dist, reason), row in zip(
            todo, decisions, feats, strict=True
        )
    )
    counts: dict[str, int] = {}
    for o in observations:
        counts[o.label] = counts.get(o.label, 0) + 1
    calib = {
        **(calibration_ref or {}),
        "frame_id": frame.frame_id,
        "offset": list(frame.offset),
        "registered_against": frame.registered_against,
    }
    prov = CellProvenance(
        frame_id=frame.frame_id,
        image_path=None if image_path is None else str(image_path),
        content_hash=digest,
        calibration=calib,
        detector_version=DETECTOR_VERSION,
        model_id=mdl.model_id,
        features=FEATURES,
        config=cfg,
        solver_version=__version__,
    )
    log.info(
        "cells classified: %d cells, %s",
        len(observations),
        counts,
        extra={"event": "cells_classified", "frame_id": frame.frame_id, "counts": counts},
    )
    return CellClassification(observations, prov, counts)
