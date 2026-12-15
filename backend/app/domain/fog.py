"""Fog of War mask in MAP space (independent of any viewport).

A mask is a greyscale PNG: 0 = hidden, 255 = revealed. Its size is the map size
scaled down to at most MAX_MASK px on the long side; all inputs are in map px and
converted here, so callers never see mask pixels.
"""

from __future__ import annotations

import io
import math
from typing import Literal, Sequence

from PIL import Image, ImageDraw

MAX_MASK = 2048
Mode = Literal["reveal", "hide"]


def mask_scale(map_w: int, map_h: int) -> float:
    return min(1.0, MAX_MASK / max(map_w, map_h))


def _size(map_w: int, map_h: int) -> tuple[int, int]:
    s = mask_scale(map_w, map_h)
    return max(1, round(map_w * s)), max(1, round(map_h * s))


def _axes(img: Image.Image, map_w: int, map_h: int) -> tuple[float, float]:
    """Per-axis map->mask scale. Renderers stretch the mask over the whole map
    (drawImage(mask, 0, 0, map_w, map_h)), so map edges must land on mask edges even
    when rounding made the mask aspect differ slightly from the map's."""
    return img.width / map_w, img.height / map_h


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
    sx, sy = _axes(img, map_w, map_h)
    d = ImageDraw.Draw(img)
    v = 255 if mode == "reveal" else 0
    rx, ry = max(0.5, radius_map_px * sx), max(0.5, radius_map_px * sy)
    pts = [(x * sx, y * sy) for x, y in points]
    for i, (x, y) in enumerate(pts):
        d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=v)
        if i:
            d.line((pts[i - 1], (x, y)), fill=v, width=max(1, round(rx + ry)))
    return _png(img)


def rect_mask_px(mask_w: int, mask_h: int, sx: float, sy: float,
                 x: float, y: float, w: float, h: float) -> tuple[int, int, int, int] | None:
    """Map-px rectangle -> inclusive mask-px bounds, or None if it misses the mask.

    Semantics: every mask pixel the rectangle touches is covered, so any non-empty
    intersection with the map changes at least one pixel (a 1x1 map-px rectangle on a
    12000 px map is smaller than one mask pixel). Raises ValueError on non-finite input.
    """
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        raise ValueError("rectangle must be finite with positive size")
    x0, y0 = math.floor(x * sx), math.floor(y * sy)
    x1, y1 = math.ceil((x + w) * sx) - 1, math.ceil((y + h) * sy) - 1
    x1, y1 = max(x1, x0), max(y1, y0)
    if x1 < 0 or y1 < 0 or x0 >= mask_w or y0 >= mask_h:
        return None
    return max(x0, 0), max(y0, 0), min(x1, mask_w - 1), min(y1, mask_h - 1)


def rect(png: bytes, map_w: int, map_h: int, mode: Mode, x: float, y: float, w: float, h: float) -> bytes:
    img = _open(png)
    box = rect_mask_px(img.width, img.height, *_axes(img, map_w, map_h), x, y, w, h)
    if box is None:
        return png  # entirely outside the map: nothing to change
    ImageDraw.Draw(img).rectangle(box, fill=255 if mode == "reveal" else 0)
    return _png(img)


def revealed_at(png: bytes, map_w: int, map_h: int, x: float, y: float) -> bool:
    """Test helper and future rule hook: is map point (x, y) revealed?"""
    img = _open(png)
    sx, sy = _axes(img, map_w, map_h)
    if not (0 <= x < map_w and 0 <= y < map_h):
        return False
    px, py = min(int(x * sx), img.width - 1), min(int(y * sy), img.height - 1)
    return img.getpixel((px, py)) >= 128


def to_rgba_overlay(png: bytes) -> bytes:
    """Black overlay whose alpha = hidden-ness; what renderers draw over the map."""
    m = _open(png)
    black = Image.new("RGBA", m.size, (0, 0, 0, 255))
    black.putalpha(m.point(lambda v: 255 - v))
    return _png(black)
