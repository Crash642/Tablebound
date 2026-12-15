"""Fog of War mask in MAP space (independent of any viewport).

A mask is a greyscale PNG: 0 = hidden, 255 = revealed. Its size is the map size
scaled down to at most MAX_MASK px on the long side; all inputs are in map px and
converted here, so callers never see mask pixels.
"""

from __future__ import annotations

import io
from typing import Literal, Sequence

from PIL import Image, ImageDraw

MAX_MASK = 2048
Mode = Literal["reveal", "hide"]


def mask_scale(map_w: int, map_h: int) -> float:
    return min(1.0, MAX_MASK / max(map_w, map_h))


def _size(map_w: int, map_h: int) -> tuple[int, int]:
    s = mask_scale(map_w, map_h)
    return max(1, round(map_w * s)), max(1, round(map_h * s))


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _open(png: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png))
    img.load()
    return img.convert("L")


def new_mask(map_w: int, map_h: int, revealed: bool = False) -> bytes:
    return _png(Image.new("L", _size(map_w, map_h), 255 if revealed else 0))


def paint(png: bytes, map_w: int, map_h: int, mode: Mode, points: Sequence[tuple[float, float]], radius_map_px: float) -> bytes:
    """Brush stroke: circles at points joined by thick lines (a batch of one drag)."""
    img = _open(png)
    s = mask_scale(map_w, map_h)
    d = ImageDraw.Draw(img)
    v = 255 if mode == "reveal" else 0
    r = max(0.5, radius_map_px * s)
    pts = [(x * s, y * s) for x, y in points]
    for i, (x, y) in enumerate(pts):
        d.ellipse((x - r, y - r, x + r, y + r), fill=v)
        if i:
            d.line((pts[i - 1], (x, y)), fill=v, width=max(1, round(2 * r)))
    return _png(img)


def rect(png: bytes, map_w: int, map_h: int, mode: Mode, x: float, y: float, w: float, h: float) -> bytes:
    img = _open(png)
    s = mask_scale(map_w, map_h)
    ImageDraw.Draw(img).rectangle((x * s, y * s, (x + w) * s - 1, (y + h) * s - 1), fill=255 if mode == "reveal" else 0)
    return _png(img)


def revealed_at(png: bytes, map_w: int, map_h: int, x: float, y: float) -> bool:
    """Test helper and future rule hook: is map point (x, y) revealed?"""
    img = _open(png)
    s = mask_scale(map_w, map_h)
    px, py = int(x * s), int(y * s)
    if not (0 <= px < img.width and 0 <= py < img.height):
        return False
    return img.getpixel((px, py)) >= 128


def to_rgba_overlay(png: bytes) -> bytes:
    """Black overlay whose alpha = hidden-ness; what renderers draw over the map."""
    m = _open(png)
    black = Image.new("RGBA", m.size, (0, 0, 0, 255))
    black.putalpha(m.point(lambda v: 255 - v))
    return _png(black)
