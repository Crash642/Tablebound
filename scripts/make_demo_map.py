"""Generate the original synthetic demo maps in assets/demo/:

- crypt.png  2100×1400 px (30×20 cells)
- ruins.png  1680×1120 px (24×16 cells)
- tower_hall.png, archive.png, beacon.png  1680×1120 px (24×16 cells) — G1 adventure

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


def _rooms(name: str, seed: int, floors: list[tuple[int, int, int, int]], base: tuple[int, int, int],
           floor: tuple[int, int, int], wall: tuple[int, int, int], decorate) -> None:
    """Shared room-and-wall drawing for the G1 adventure maps (24×16 cells)."""
    rnd = random.Random(seed)
    w, h = 24, 16
    img = Image.new("RGB", (w * CELL, h * CELL), base)
    d = ImageDraw.Draw(img)
    for _ in range(12000):
        x, y = rnd.randrange(w * CELL), rnd.randrange(h * CELL)
        g = rnd.randrange(-8, 8)
        d.point((x, y), fill=(base[0] + 10 + g, base[1] + 10 + g, base[2] + 10 + g))
    mask = [[False] * h for _ in range(w)]
    for x0, y0, x1, y1 in floors:
        for cx in range(x0, x1):
            for cy in range(y0, y1):
                mask[cx][cy] = True
                t = rnd.randrange(-9, 9)
                px, py = cx * CELL, cy * CELL
                d.rectangle((px, py, px + CELL - 1, py + CELL - 1), fill=(floor[0] + t, floor[1] + t, floor[2] + t))
                d.line((px, py + rnd.randrange(8, 62), px + CELL, py + rnd.randrange(8, 62)),
                       fill=(floor[0] - 18 + t, floor[1] - 18 + t, floor[2] - 18 + t), width=2)
    for cx in range(w):
        for cy in range(h):
            if not mask[cx][cy]:
                continue
            px, py = cx * CELL, cy * CELL
            if cx == 0 or not mask[cx - 1][cy]:
                d.rectangle((px - 8, py - 8, px + 6, py + CELL + 8), fill=wall)
            if cx == w - 1 or not mask[cx + 1][cy]:
                d.rectangle((px + CELL - 6, py - 8, px + CELL + 8, py + CELL + 8), fill=wall)
            if cy == 0 or not mask[cx][cy - 1]:
                d.rectangle((px - 8, py - 8, px + CELL + 8, py + 6), fill=wall)
            if cy == h - 1 or not mask[cx][cy + 1]:
                d.rectangle((px - 8, py + CELL - 6, px + CELL + 8, py + CELL + 8), fill=wall)
    decorate(img, d, rnd)
    out = OUT.parent / f"{name}.png"
    img.save(out, optimize=True)
    print(f"wrote {out} {img.size}")


def _gear(d, cx: float, cy: float, r: float, teeth: int, color, outline) -> None:
    import math
    pts = []
    for k in range(teeth * 2):
        a = math.pi * k / teeth
        rr = r if k % 2 == 0 else r * 0.82
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=color, outline=outline, width=3)
    d.ellipse((cx - r * 0.25, cy - r * 0.25, cx + r * 0.25, cy + r * 0.25), fill=outline)


def tower_hall() -> None:
    def deco(img, d, rnd):
        for cx, cy, r in [(5, 6, 1.6), (7.6, 7.4, 1.0), (19, 9, 1.8), (16.6, 10.6, 0.9)]:
            _gear(d, cx * CELL, cy * CELL, r * CELL, 12, (120, 96, 52), (66, 50, 26))
        d.rectangle((6 * CELL, 10 * CELL, 7 * CELL, 11 * CELL), fill=(20, 18, 16), outline=(90, 80, 60), width=5)  # hatch
        for i in range(6):  # broken spiral stairs (top right)
            x = (17 + i * 0.8) * CELL
            d.rectangle((x, (3.4 - i * 0.5) * CELL, x + 0.7 * CELL, (3.9 - i * 0.5) * CELL), fill=(96, 92, 100))
        d.ellipse((11.3 * CELL, 6.3 * CELL, 12.7 * CELL, 7.7 * CELL), outline=(150, 150, 170), width=4)  # guardian plinth
    _rooms("tower_hall", 2201, [(2, 4, 22, 13), (10, 13, 14, 16), (16, 0, 22, 4)],
           (24, 22, 28), (92, 88, 96), (44, 40, 48), deco)


def archive() -> None:
    def deco(img, d, rnd):
        for x in range(7, 17, 2):  # shelves
            for y0, y1 in [(3, 7), (9, 13)]:
                d.rectangle((x * CELL + 10, y0 * CELL, x * CELL + 50, y1 * CELL), fill=(84, 58, 34), outline=(48, 32, 18), width=3)
                for k in range(y0 * CELL + 8, y1 * CELL, 14):
                    d.line((x * CELL + 14, k, x * CELL + 46, k), fill=(190, 170, 130), width=4)
        d.ellipse((2 * CELL, 10.5 * CELL, 5 * CELL, 13 * CELL), fill=(36, 58, 76))  # flooded niche
        cx, cy = 21 * CELL, 8 * CELL  # lamp glow by the keeper's desk
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((cx - 130, cy - 130, cx + 130, cy + 130), fill=(255, 200, 110, 70))
        img.paste(glow, (0, 0), glow)
        d.rectangle((19.4 * CELL, 8.5 * CELL, 22.6 * CELL, 9.6 * CELL), fill=(96, 66, 40), outline=(50, 34, 20), width=3)
    _rooms("archive", 2202, [(1, 6, 6, 10), (2, 10, 5, 13), (6, 2, 18, 14), (18, 5, 23, 11)],
           (18, 20, 22), (104, 96, 82), (48, 44, 40), deco)


def beacon() -> None:
    def deco(img, d, rnd):
        cx, cy = 14 * CELL, 7.5 * CELL
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        for r, a in [(260, 40), (180, 70), (110, 120)]:
            g.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(90, 170, 240, a))
        img.paste(glow.filter(ImageFilter.GaussianBlur(6)), (0, 0), glow.filter(ImageFilter.GaussianBlur(6)))
        d.ellipse((cx - 75, cy - 75, cx + 75, cy + 75), fill=(170, 220, 250), outline=(60, 90, 120), width=8)  # lens
        d.line((cx - 2 * CELL, cy + 2.5 * CELL, cx + 2 * CELL, cy + 2.5 * CELL), fill=(70, 64, 60), width=16)  # cracked brace
        d.line((cx - 10, cy + 2.2 * CELL, cx + 12, cy + 2.8 * CELL), fill=(20, 18, 16), width=5)
        for k in range(8):  # arrow slits
            x = (7 + k * 2) * CELL
            d.rectangle((x, 2 * CELL - 6, x + 14, 2 * CELL + 10), fill=(10, 12, 20))
    _rooms("beacon", 2203, [(6, 2, 22, 14), (2, 10, 8, 15)], (14, 16, 26), (84, 84, 96), (36, 36, 46), deco)


if __name__ == "__main__":
    main()
    ruins()
    tower_hall()
    archive()
    beacon()
