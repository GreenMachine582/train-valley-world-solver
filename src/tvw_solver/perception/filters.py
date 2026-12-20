"""Image filters for grid detection. Every OpenCV call in the perception package lives here.

Images are numpy arrays: RGB ``uint8`` of shape (h, w, 3) as read, and ``float32`` grey
levels (0..255) of shape (h, w) for processing.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

FloatImage = NDArray[np.float32]
RgbArray = NDArray[np.uint8]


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
