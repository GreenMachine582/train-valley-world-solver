from __future__ import annotations

import struct
import zlib

import pytest
from capture_fakes import gradient

from tvw_solver.capture import Rect, RgbImage, WindowGeometry
from tvw_solver.capture.png import PNG_SIGNATURE, encode_png


def test_rect_size() -> None:
    r = Rect(-10, 5, 30, 25)
    assert (r.width, r.height) == (40, 20)
    assert not r.is_empty
    assert Rect(0, 0, 0, 10).is_empty


def test_geometry_scale() -> None:
    assert WindowGeometry(Rect(0, 0, 1, 1), None, 144).scale == 1.5
    assert WindowGeometry(Rect(0, 0, 1, 1), None, None).scale is None


def test_rgb_image_validates_length() -> None:
    with pytest.raises(ValueError, match="bytes"):
        RgbImage(width=2, height=2, pixels=b"\x00" * 11)
    with pytest.raises(ValueError, match="positive"):
        RgbImage(width=0, height=2, pixels=b"")


def test_uniform_and_hash() -> None:
    flat = RgbImage(width=2, height=1, pixels=b"\x01\x02\x03" * 2)
    assert flat.is_uniform
    assert not gradient(4, 4).is_uniform
    assert gradient(4, 4).content_hash() == gradient(4, 4).content_hash()
    assert gradient(4, 4).content_hash() != gradient(4, 4, seed=1).content_hash()
    # Same bytes, different shape: different hash.
    assert gradient(4, 2).content_hash() != RgbImage(2, 4, gradient(4, 2).pixels).content_hash()


def test_png_round_trip() -> None:
    image = gradient(5, 3)
    data = encode_png(image)
    assert data.startswith(PNG_SIGNATURE)
    width, height, depth, colour = struct.unpack(">IIBB", data[16:26])
    assert (width, height, depth, colour) == (5, 3, 8, 2)
    idat_len = struct.unpack(">I", data[33:37])[0]
    assert data[37:41] == b"IDAT"
    raw = zlib.decompress(data[41 : 41 + idat_len])
    rows = [raw[i * 16 + 1 : (i + 1) * 16] for i in range(3)]
    assert b"".join(rows) == image.pixels
    assert data.endswith(b"IEND\xaeB`\x82")
