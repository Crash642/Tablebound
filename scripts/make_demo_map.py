"""Generate the original synthetic demo map: assets/demo/crypt.png.

2100×1400 px, 70 px per cell (30×20 cells). Deterministic (fixed seed), drawn
procedurally with Pillow — no third-party artwork. Keep the size in sync with
_demo_state() in backend/app/main.py.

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


if __name__ == "__main__":
    main()
