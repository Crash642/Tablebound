"""B5.2: one small sheet of pieces for what a blow, a shot or a spell looks like on the board.

    python tools/scene/witches_strikes.py <extracted images> [--check]

The pieces are cut out of the accepted paintings of the campaign itself (the fire of the stove, the bunch of herbs, the stones, the shield of
Taras, the feather, the knife, the rings on the water); an arrow is put together of the feather and of worn wood. Only what is a trace and not a
thing (the track of a blade, of claws, dust) is made here, of brushed noise with a fixed seed. Writes `strikes/strikes.webp` and `strikes.json`.
"""
import hashlib, io, json, sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from witches_heroes import webp

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/game/scene/witches/strikes'
W = 640


def cut(im: Image.Image, poly, soft=1.0) -> Image.Image:
    k = Image.new('L', (im.width * 2, im.height * 2))
    ImageDraw.Draw(k).polygon([(x * 2, y * 2) for x, y in poly], fill=255)
    k = k.resize(im.size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(soft))
    a = np.minimum(np.array(im.getchannel('A')), np.array(k))
    out = im.copy()
    out.putalpha(Image.fromarray(a))
    return out.crop(Image.fromarray(a).point(lambda v: 255 if v > 8 else 0).getbbox())


def round_(im, x, y, r):
    t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    return cut(im, [(x + r * np.cos(a), y + r * np.sin(a)) for a in t], 1.4)


def fit(im: Image.Image, w: int, h: int) -> Image.Image:
    k = min(w / im.width, h / im.height)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)


def noise(rng, w, h, sx, sy):
    n = cv2.GaussianBlur(rng.random((h * 2, w * 2)).astype(np.float32), (0, 0), sigmaX=sx, sigmaY=sy)[:h, :w]
    return (n - n.min()) / (n.max() - n.min())


def track(rng, size, r0, r1, a0, a1, colour, edge):
    """The track of a blade: hairs of a dry brush along an arc, sharp outside, torn inside, thin at both ends."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    dx, dy = x - size / 2, y - size / 2
    r, a = np.hypot(dx, dy) / (size / 2), np.arctan2(dy, dx)
    t = (a - a0) / (a1 - a0)                                  # along the stroke
    mid, half = (r0 + r1) / 2, (r1 - r0) / 2 * np.sin(np.clip(t, 0, 1) * np.pi).clip(0) ** .6
    v = (r - mid) / np.maximum(half, 1e-3)                     # across it, -1..1
    hairs = noise(rng, 256, 256, 14, .7)
    u = hairs[(np.clip(v * .5 + .5, 0, .999) * 255).astype(int), (np.clip(t, 0, .999) * 255).astype(int)]
    body = np.clip((1 - np.abs(v)) * 3, 0, 1) * np.clip(t * 6, 0, 1) * (t > 0) * (t < 1)
    k = body * np.clip((u - .24 + .6 * np.clip(v, -1, 1)) * 3.2, 0, 1) * np.clip(t * 1.3, .15, 1)
    lit = np.clip((v - .3) * 1.6, 0, 1)[..., None]
    rgb = np.array(colour, np.float32) * (1 - lit) + np.array(edge, np.float32) * lit
    return Image.fromarray(np.dstack([rgb * (.78 + .22 * u[..., None]), k * 255]).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.6))


def claws(rng, size):
    """Three torn tracks: a dark cut with ragged sides, the light only on one lip of it."""
    out = np.zeros((size, size, 4), np.float32)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size - .5
    c, s = np.cos(.5), np.sin(.5)
    along, across = -x * s + y * c, x * c + y * s
    for off, ln in ((-.27, .74), (-.02, .94), (.23, .7)):
        t = along / ln + .5
        rag = noise(rng, size, size, 1.6, 1.6) - .5
        u = across - off * .8 - .07 * np.sin(along * 3.2) + rag * .045
        w = .042 * np.sin(np.clip(t, 0, 1) * np.pi).clip(0) ** .7 + 1e-4
        k = np.clip((1 - np.abs(u) / w) * 2, 0, 1) * (t > 0) * (t < 1) * np.clip(.55 + 1.1 * noise(rng, size, size, 1, 10), 0, 1)
        lip = np.clip(1 - np.abs(u / w - .62) / .34, 0, 1)[..., None] * (.55 + .45 * noise(rng, size, size, 2, 5)[..., None])
        rgb = np.array([58, 8, 8], np.float32) * (1 - lip) + np.array([232, 176, 150], np.float32) * lip
        a = k[..., None]
        out[..., :3] = out[..., :3] * (1 - a) + rgb * a
        out[..., 3:] = np.maximum(out[..., 3:], a * 255)
    return Image.fromarray(out.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.5))


def ice(im: Image.Image) -> Image.Image:
    """The same stone as clear ice: its own light and cracks, a cold colour, lighter where it is thin."""
    a = np.array(im).astype(np.float32)
    v = a[..., :3].mean(2, keepdims=True) / 255
    v = np.clip((v - .18) * 1.55, 0, 1)
    rgb = np.array([62, 122, 168], np.float32) * (1 - v) + np.array([240, 251, 255], np.float32) * v
    return Image.fromarray(np.dstack([rgb, a[..., 3] * (.72 + .28 * v[..., 0])]).clip(0, 255).astype(np.uint8))


def puff(rng, size, colour, power):
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size - .5
    n = .55 * noise(rng, size, size, 11, 11) + .3 * noise(rng, size, size, 5, 5) + .15 * noise(rng, size, size, 2, 2)
    k = np.clip((1 - np.hypot(x, y) / .47) * 1.7, 0, 1) * np.clip((n - .3) * 2.3, 0, 1)
    rgb = np.array(colour, np.float32) * (.72 + .5 * n[..., None])
    return Image.fromarray(np.dstack([rgb, k * power]).clip(0, 255).astype(np.uint8))


def arrow(feather: Image.Image, wood: Image.Image) -> Image.Image:
    im = Image.new('RGBA', (384, 60))
    bark = wood.convert('RGB').resize((300, 11), Image.LANCZOS)
    im.paste(bark, (50, 25))
    d = ImageDraw.Draw(im)
    d.line([(50, 25), (350, 25)], fill=(214, 180, 128, 150), width=2)
    d.line([(50, 35), (350, 35)], fill=(38, 24, 14, 200), width=2)
    d.polygon([(340, 17), (383, 30), (340, 44), (350, 30)], fill=(150, 158, 166, 255))
    d.polygon([(340, 17), (383, 30), (350, 30)], fill=(222, 228, 232, 255))
    vane = feather.rotate(-45, expand=True, resample=Image.BICUBIC)
    vane = vane.crop(vane.getchannel('A').getbbox())
    vane = vane.rotate(90, expand=True) if vane.height > vane.width else vane
    vane = vane.resize((112, 24), Image.LANCZOS)
    im.alpha_composite(vane, (8, 4))
    im.alpha_composite(vane.transpose(Image.FLIP_TOP_BOTTOM), (8, 32))
    return im


def main():
    img = Path(sys.argv[1]).resolve()
    bank, ids = json.loads((OUT.parent / 'art.json').read_text('utf8'))['banks'], json.loads((img / 'ids.json').read_text('utf8'))
    rooms, field = bank['rooms'], bank['field']
    pic = lambda key: Image.open(io.BytesIO((img / ids[key]).read_bytes())).convert('RGBA')
    herbs, stones, feather = pic(rooms['blossom']), pic(field['grit']), pic(rooms['feather'])
    rng = np.random.default_rng(1230)
    got: dict[str, Image.Image] = {}
    fire = pic(rooms['fire'])
    for n in range(24):
        got[f'fire{n}'] = fire.crop((n % 6 * 128, n // 6 * 160, n % 6 * 128 + 128, n // 6 * 160 + 160)).resize((64, 80), Image.LANCZOS)
    got['leaf0'] = fit(cut(herbs, [(213, 8), (232, 14), (250, 40), (250, 66), (236, 78), (222, 78), (202, 62), (196, 38)]), 44, 60)
    got['leaf1'] = fit(cut(herbs, [(634, 186), (656, 168), (690, 166), (727, 187), (700, 204), (664, 209), (640, 200)]), 60, 36)
    got['leaf2'] = fit(cut(herbs, [(4, 326), (30, 306), (70, 300), (98, 312), (90, 326), (62, 344), (24, 350)]), 60, 36)
    for n, (x, y, r) in enumerate([(302, 221, 19), (425, 163, 18), (455, 348, 19), (437, 124, 17), (367, 206, 17), (520, 48, 15)]):
        got[f'flower{n}'] = fit(round_(herbs, x, y, r), 40, 40)
    for n, p in enumerate([[(62, 78), (100, 40), (170, 18), (245, 30), (254, 60), (180, 112), (90, 112)], [(50, 240), (62, 196), (105, 162), (138, 196), (158, 234), (104, 268)],
                           [(158, 490), (196, 440), (290, 424), (410, 440), (440, 470), (300, 548), (230, 528)]]):
        got[f'chip{n}'] = fit(cut(stones, p), 56, 56)
        got[f'ice{n}'] = ice(got[f'chip{n}'])
    got['shield'] = fit(cut(pic(rooms['shield']), [(363, 190), (508, 98), (518, 106), (580, 545), (470, 636), (456, 620)]), 110, 150)
    got['charm'], got['knife'] = fit(pic(rooms['charm']), 120, 120), fit(pic(rooms['knife']).rotate(-90, expand=True), 120, 40)
    got['feather'], got['twig'] = fit(feather, 90, 90), fit(pic(rooms['twig']), 90, 114)
    got['ripple'] = fit(pic(rooms['caustic']), 170, 160)
    got['rime'] = ice(got['ripple'])
    got['arrow'] = arrow(feather, pic(rooms['twig']).crop((225, 330, 262, 620)).rotate(90, expand=True)).resize((192, 30), Image.LANCZOS)
    got['blade'] = track(rng, 200, .52, .98, -2.5, .35, (150, 176, 196), (250, 252, 246))
    got['maul'] = track(rng, 200, .34, .96, -2.3, .1, (150, 118, 78), (252, 232, 190))
    got['claws'], got['dust'], got['smoke'] = claws(rng, 160), puff(rng, 110, (176, 156, 128), 210), puff(rng, 110, (92, 90, 98), 200)
    # shelves, the tallest first
    place, x, y, row = {}, 0, 0, 0
    for name, im in sorted(got.items(), key=lambda kv: (-kv[1].height, kv[0])):
        if x + im.width + 2 > W:
            x, y, row = 0, y + row + 2, 0
        place[name] = [x, y, im.width, im.height]
        x, row = x + im.width + 2, max(row, im.height)
    sheet = Image.new('RGBA', (W, y + row))
    for name, (px, py, _, _) in place.items():
        sheet.paste(got[name], (px, py))
    data = webp(sheet)
    text = json.dumps({'sha256': hashlib.sha256(data).hexdigest()[:16], 'size': list(sheet.size), 'from': {k: v for k, v in {'fire': rooms['fire'], 'herbs': rooms['blossom'], 'stones': field['grit'],
                       'shield': rooms['shield'], 'charm': rooms['charm'], 'knife': rooms['knife'], 'feather': rooms['feather'], 'twig': rooms['twig'], 'ripple': rooms['caustic']}.items()},
                       'at': dict(sorted(place.items()))}, separators=(',', ':')) + '\n'
    if '--check' in sys.argv:
        same = (OUT / 'strikes.webp').read_bytes() == data and (OUT / 'strikes.json').read_text('utf8') == text
        raise SystemExit(0 if same and not print('the sheet of strikes, the same') else 'not the same')
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'strikes.webp').write_bytes(data)
    (OUT / 'strikes.json').write_text(text, 'utf8', newline='\n')
    print(sheet.size, len(data) // 1024, 'KB', len(place))


if __name__ == '__main__':
    main()
