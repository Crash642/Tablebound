"""Generate the original synthetic demo maps in assets/demo/:

- crypt.png  2100×1400 px (30×20 cells)
- ruins.png  1680×1120 px (24×16 cells)

70 px per cell. Deterministic (fixed seeds), drawn procedurally with Pillow — no
third-party artwork. Keep sizes in sync with DEMO_MAPS in backend/app/demo.py.

Run: backend/.venv/Scripts/python scripts/make_demo_map.py
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

CELL = 70
W, H = 30, 20
OUT = Path(__file__).resolve().parents[1] / "assets" / "demo" / "crypt.png"

# Rooms/corridors in cell coordinates: (x0, y0, x1, y1), end-exclusive.
FLOORS = [
    (2, 2, 9, 8),      # entry hall
    (9, 4, 15, 6),     # corridor east
    (15, 2, 24, 10),   # main crypt
    (5, 8, 7, 13),     # corridor south
    (3, 13, 11, 18),   # side chamber
    (19, 10, 21, 14),  # corridor to vault
    (16, 14, 27, 18),  # vault
]
PILLARS = [(17, 4), (22, 4), (17, 8), (22, 8)]
SARCOPHAGI = [(19, 5, 21, 7)]


def main() -> None:
    rnd = random.Random(1215)
    img = Image.new("RGB", (W * CELL, H * CELL), (22, 20, 24))
    d = ImageDraw.Draw(img)

    for _ in range(9000):  # rough rock texture
        x, y = rnd.randrange(W * CELL), rnd.randrange(H * CELL)
        g = rnd.randrange(26, 46)
        d.point((x, y), fill=(g, g - 2, g + 2))

    for x0, y0, x1, y1 in FLOORS:  # flagstones with tone variation
        for cx in range(x0, x1):
            for cy in range(y0, y1):
                t = rnd.randrange(-10, 10)
                px, py = cx * CELL, cy * CELL
                d.rectangle((px, py, px + CELL - 1, py + CELL - 1), fill=(118 + t, 110 + t, 98 + t))
                d.line((px + rnd.randrange(10, 60), py, px + rnd.randrange(10, 60), py + CELL),
                       fill=(96 + t, 88 + t, 78 + t), width=2)

    mask = [[False] * H for _ in range(W)]
    for x0, y0, x1, y1 in FLOORS:
        for cx in range(x0, x1):
            for cy in range(y0, y1):
                mask[cx][cy] = True
    wall = (52, 46, 44)
    for cx in range(W):
        for cy in range(H):
            if not mask[cx][cy]:
                continue
            px, py = cx * CELL, cy * CELL
            if cx == 0 or not mask[cx - 1][cy]:
                d.rectangle((px - 8, py - 8, px + 6, py + CELL + 8), fill=wall)
            if cx == W - 1 or not mask[cx + 1][cy]:
                d.rectangle((px + CELL - 6, py - 8, px + CELL + 8, py + CELL + 8), fill=wall)
            if cy == 0 or not mask[cx][cy - 1]:
                d.rectangle((px - 8, py - 8, px + CELL + 8, py + 6), fill=wall)
            if cy == H - 1 or not mask[cx][cy + 1]:
                d.rectangle((px - 8, py + CELL - 6, px + CELL + 8, py + CELL + 8), fill=wall)

    for cx, cy in PILLARS:
        c = (cx * CELL + CELL // 2, cy * CELL + CELL // 2)
        d.ellipse((c[0] - 24, c[1] - 24, c[0] + 24, c[1] + 24), fill=(70, 64, 60), outline=(40, 36, 34), width=4)
    for x0, y0, x1, y1 in SARCOPHAGI:
        d.rectangle((x0 * CELL + 8, y0 * CELL + 14, x1 * CELL - 8, y1 * CELL - 14),
                    fill=(84, 80, 92), outline=(44, 40, 50), width=5)

    cx, cy = 21.5 * CELL, 16 * CELL  # faint rune circle in the vault (story hook)
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((cx - 110, cy - 110, cx + 110, cy + 110), outline=(90, 200, 230, 200), width=8)
    gd.ellipse((cx - 70, cy - 70, cx + 70, cy + 70), outline=(90, 200, 230, 140), width=4)
    blurred = glow.filter(ImageFilter.GaussianBlur(3))
    img.paste(blurred, (0, 0), blurred)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, optimize=True)
    print(f"wrote {OUT} {img.size}")


def ruins() -> None:
    """Overgrown courtyard with broken walls and the stump of a black tower (G1 foreshadowing)."""
    rnd = random.Random(1216)
    w, h = 24, 16
    img = Image.new("RGB", (w * CELL, h * CELL), (58, 82, 46))
    d = ImageDraw.Draw(img)
    for _ in range(26000):  # grass
        x, y = rnd.randrange(w * CELL), rnd.randrange(h * CELL)
        g = rnd.randrange(-14, 14)
        d.line((x, y, x + rnd.randrange(-2, 3), y - rnd.randrange(2, 6)), fill=(62 + g, 92 + g, 48 + g))
    # dirt path to the tower
    for i in range(40):
        t = i / 39
        cx, cy = (2 + 16 * t) * CELL, (13 - 6 * t) * CELL
        r = rnd.randrange(38, 52)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(112 + rnd.randrange(-8, 8), 96, 70))
    # broken courtyard walls (gaps are intentional)
    stone = (128, 124, 116)
    for x0, y0, x1, y1 in [(1, 1, 7, 1), (9, 1, 15, 1), (1, 1, 1, 6), (1, 9, 1, 15), (1, 15, 6, 15), (10, 15, 15, 15), (15, 1, 15, 4)]:
        d.rectangle((x0 * CELL - 9, y0 * CELL - 9, x1 * CELL + 9, y1 * CELL + 9), fill=stone, outline=(80, 76, 70), width=3)
    for _ in range(30):  # rubble
        x, y = rnd.randrange(2, 22) * CELL + rnd.randrange(70), rnd.randrange(2, 15) * CELL + rnd.randrange(70)
        r = rnd.randrange(6, 16)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(110, 106, 98), outline=(70, 66, 60))
    # tower base: dark octagon
    cx, cy, R = 19 * CELL, 7.5 * CELL, 3.6 * CELL
    import math
    pts = [(cx + R * math.cos(math.pi / 8 + k * math.pi / 4), cy + R * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)]
    d.polygon(pts, fill=(34, 32, 40), outline=(14, 12, 18), width=8)
    inner = [(cx + (x - cx) * 0.72, cy + (y - cy) * 0.72) for x, y in pts]
    d.polygon(inner, fill=(52, 48, 60))
    d.rectangle((cx - 0.5 * CELL, cy + 2.4 * CELL, cx + 0.5 * CELL, cy + 3.2 * CELL), fill=(52, 48, 60))  # doorway
    out = OUT.parent / "ruins.png"
    img.save(out, optimize=True)
    print(f"wrote {out} {img.size}")


if __name__ == "__main__":
    main()
    ruins()
