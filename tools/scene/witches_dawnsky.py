"""B5: the talk of the two at the gate after the seventh blow is told at sunrise; the accepted picture of them has a night sky.

    python tools/scene/witches_dawnsky.py <frozen sources> <extracted images>

Takes the picture `admit` of the accepted set, turns only the sky, the moon and the light around them into the same
sunrise the other pictures of that ending have, and writes `<frozen sources>/still/x_admitDawn.webp`. The people are not
painted over: a pixel of theirs changes by the light only."""
import json, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ADMIT = '78f7bc72f8b259'      # the picture `admit` of the accepted set


def main():
    src = Path(sys.argv[1]).resolve()
    img = Path(sys.argv[2]).resolve()
    im = Image.open(img / json.loads((img / 'ids.json').read_text('utf8'))[ADMIT]).convert('RGBA')
    a = np.asarray(im).astype(float) / 255
    rgb, alpha = a[..., :3], a[..., 3:]
    h, w = alpha.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(float)
    body = Image.new('L', (w, h), 255)                      # his waistcoat is as blue as the night: kept out by hand
    ImageDraw.Draw(body).polygon([(480, 398), (508, 372), (556, 334), (566, 314), (684, 240), (716, 276), (792, 320), (864, 350), (864, 864), (440, 864), (474, 560)], fill=0)
    body = np.asarray(body.filter(ImageFilter.GaussianBlur(1))).astype(float) / 255
    blue = np.clip((rgb[..., 2] - rgb[..., 0] + .02) / .05, 0, 1)
    lum = rgb @ np.array([.3, .59, .11])
    moon = np.clip((62 - np.hypot(x - 171, y - 98)) / 5, 0, 1)
    sky = np.maximum(blue, moon) * body * np.clip((600 - y) / 120, 0, 1)
    sky = np.asarray(Image.fromarray((sky * 255).astype('uint8')).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.1))).astype(float) / 255
    down = np.clip(y / 470, 0, 1)[..., None]
    base = np.array([.70, .47, .27]) * (1 - down) + np.array([.97, .74, .40]) * down
    glow = np.exp(-(((x - 171) / 250) ** 2 + ((y - 98) / 210) ** 2))[..., None]
    light = base * (.60 + 1.15 * lum[..., None]) + glow * np.array([.34, .25, .10])
    sun = np.array([1., .93, .70]) * (.93 + .07 * lum[..., None])
    light = light * (1 - moon[..., None]) + sun * moon[..., None]
    warm = np.clip(rgb * np.array([1.10, 1.01, .84]) + np.array([.030, .018, 0]), 0, 1)
    out = np.clip(warm * (1 - sky[..., None]) + light * sky[..., None], 0, 1)
    to = src / 'still/x_admitDawn.webp'
    Image.fromarray((np.concatenate([out, alpha], -1) * 255).round().astype('uint8')).save(to, quality=92, method=6)
    print(to, to.stat().st_size)


if __name__ == '__main__':
    main()
