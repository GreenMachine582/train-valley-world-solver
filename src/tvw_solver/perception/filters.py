"""Image filters for grid detection, frame registration and cell sampling. Every OpenCV call in the
perception package lives here (drawing apart, which is in `overlay.py`).

Images are numpy arrays: RGB ``uint8`` of shape (h, w, 3) as read, and ``float32`` grey
levels (0..255) of shape (h, w) for processing.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

FloatImage = NDArray[np.float32]
RgbArray = NDArray[np.uint8]
ImageLike = NDArray[Any]  # RGB uint8 (h, w, 3) or grey (h, w)


def load_rgb(path: Path) -> RgbArray:
    """Read an image file as RGB ``uint8``. Raises ``FileNotFoundError`` or ``ValueError``."""
    if not path.is_file():
        raise FileNotFoundError(f"no image at {path}")
    data = np.fromfile(str(path), dtype=np.uint8)  # cv2.imread cannot open non-ASCII paths
    bgr = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError(f"cannot decode image {path}")
    return np.ascontiguousarray(bgr[:, :, ::-1])


def save_rgb(path: Path, image: RgbArray) -> None:
    ok, buf = cv2.imencode(path.suffix or ".png", np.ascontiguousarray(image[:, :, ::-1]))
    if not ok:
        raise ValueError(f"cannot encode image for {path}")
    path.write_bytes(buf.tobytes())


def encode_png(image: RgbArray) -> bytes:
    """The PNG file bytes of an RGB ``uint8`` image."""
    ok, buf = cv2.imencode(".png", np.ascontiguousarray(image[:, :, ::-1]))
    if not ok:
        raise ValueError("cannot encode image as PNG")
    return bytes(buf.tobytes())


def resize_rgb(image: RgbArray, width: int, height: int) -> RgbArray:
    """``image`` resampled to ``width`` x ``height`` (area averaging down, bilinear up)."""
    shrink = width < image.shape[1] or height < image.shape[0]
    flag = cv2.INTER_AREA if shrink else cv2.INTER_LINEAR
    return np.ascontiguousarray(cv2.resize(image, (width, height), interpolation=flag))


def content_hash(image: RgbArray) -> str:
    """The capture sidecar's hash: sha256 over ``"<w>x<h>:"`` and the packed RGB bytes."""
    h, w = image.shape[:2]
    digest = hashlib.sha256(f"{w}x{h}:".encode())
    digest.update(np.ascontiguousarray(image, dtype=np.uint8).tobytes())
    return f"sha256:{digest.hexdigest()}"


def to_gray(image: NDArray[np.generic]) -> FloatImage:
    """Grey levels as float32. RGB input uses Rec. 601 luma, as OpenCV does."""
    if image.ndim == 2:
        return image.astype(np.float32)
    rgb = image.astype(np.float32)
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    return np.asarray(gray, dtype=np.float32)


def phase_shift(a: FloatImage, b: FloatImage) -> tuple[float, float, float]:
    """Translation (dx, dy) that moves ``a`` onto ``b``, and the phase-correlation peak (0..1)."""
    h, w = a.shape
    window = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(a, b, window)
    return float(dx), float(dy), float(response)


def translate(image: FloatImage, dx: float, dy: float) -> FloatImage:
    """Shift ``image`` by (dx, dy) pixels, bilinear, replicating the border."""
    m = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float64)
    h, w = image.shape
    out = cv2.warpAffine(image, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.asarray(out, dtype=np.float32)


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


# --- feature matching (frame registration) ------------------------------------------------


def orb_features(
    gray: FloatImage,
    mask: NDArray[np.bool_],
    n_features: int,
    scale_factor: float,
    levels: int,
    fast_threshold: int,
) -> tuple[NDArray[np.float64], NDArray[np.uint8]]:
    """ORB keypoints inside ``mask``: pixel positions (n, 2) and binary descriptors (n, 32)."""
    img = np.clip(np.round(gray), 0, 255).astype(np.uint8)
    orb = cv2.ORB.create(
        nfeatures=n_features,
        scaleFactor=scale_factor,
        nlevels=levels,
        fastThreshold=fast_threshold,
    )
    keypoints, descriptors = orb.detectAndCompute(img, mask.astype(np.uint8) * 255)
    if descriptors is None or not keypoints:
        return np.zeros((0, 2), np.float64), np.zeros((0, 32), np.uint8)
    pts = np.array([k.pt for k in keypoints], dtype=np.float64)
    return pts, np.asarray(descriptors, dtype=np.uint8)


def match_descriptors(
    a: NDArray[np.uint8], b: NDArray[np.uint8], ratio: float
) -> NDArray[np.int64]:
    """Index pairs (i in a, j in b) that pass Lowe's ratio test (Hamming distance).

    A repeating texture gives each descriptor several near-equal matches, and the ratio test
    drops them: that is what keeps a periodic pattern such as the grid's crossing marks from
    voting for a wrong lattice offset.
    """
    if len(a) < 2 or len(b) < 2:
        return np.zeros((0, 2), np.int64)
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(a, b, k=2)
    kept = [
        (p[0].queryIdx, p[0].trainIdx)
        for p in pairs
        if len(p) == 2 and p[0].distance < ratio * p[1].distance
    ]
    return np.array(kept, dtype=np.int64).reshape(-1, 2)


def ransac_homography(
    src: NDArray[np.float64],
    dst: NDArray[np.float64],
    threshold_px: float,
    iterations: int,
    confidence: float,
    seed: int,
) -> tuple[NDArray[np.float64], NDArray[np.bool_]] | None:
    """OpenCV RANSAC homography src -> dst, seeded so it repeats. None if no model was found."""
    if len(src) < 4:
        return None
    cv2.setRNGSeed(seed)
    h, inliers = cv2.findHomography(
        src.astype(np.float64),
        dst.astype(np.float64),
        cv2.RANSAC,
        threshold_px,
        maxIters=iterations,
        confidence=confidence,
    )
    if h is None or inliers is None:
        return None
    return np.asarray(h, dtype=np.float64), inliers.ravel().astype(bool)


# --- cell sampling (cell classification) ----------------------------------------------------


def sample_at(image: RgbArray, map_x: FloatImage, map_y: FloatImage) -> NDArray[np.float32]:
    """Bilinear samples of an RGB ``uint8`` image at pixel positions, as float32 RGB in 0..1.

    ``map_x`` and ``map_y`` (same shape) hold the x and y of each output pixel in ``image``;
    positions outside the image read as black (they are not used: cells are checked to lie
    inside the frame first). Maps of more rows than OpenCV's remap takes (below 32767) are
    sampled in row chunks: a zoomed-out frame has thousands of cell patches stacked.
    """
    mx = np.asarray(map_x, dtype=np.float32)
    my = np.asarray(map_y, dtype=np.float32)

    def remap(x: FloatImage, y: FloatImage) -> NDArray[np.uint8]:
        out = cv2.remap(
            image, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
        )
        return np.asarray(out, dtype=np.uint8)

    rows = _REMAP_MAX_ROWS
    if len(mx) <= rows:
        out = remap(mx, my)
    else:
        out = np.concatenate(
            [remap(mx[i : i + rows], my[i : i + rows]) for i in range(0, len(mx), rows)], axis=0
        )
    return np.asarray(out, dtype=np.float32) / 255.0


_REMAP_MAX_ROWS = 32000


def rgb_to_lab(rgb: NDArray[np.float32]) -> NDArray[np.float32]:
    """CIE L*a*b* of float32 RGB in 0..1 (sRGB, D65): L in 0..100, a and b about -128..127."""
    return np.asarray(cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2Lab), np.float32)


def gradient_magnitude(gray: NDArray[np.float32]) -> NDArray[np.float32]:
    """3 x 3 Sobel gradient magnitude of a float32 image."""
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    return np.asarray(np.hypot(gx, gy), dtype=np.float32)
