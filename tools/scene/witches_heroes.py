"""B5.2: the ten heroes of «The Seventh Spoon» as they stand on the board and in the cards.

    python tools/scene/witches_heroes.py <frozen sources> <extracted images> [--check]

Takes the accepted pictures of the package (bank `rooms`), trims the clear margins and writes
`frontend/src/game/scene/witches/heroes/<role>.webp` and `<role>.face.webp` with `heroes.json`: the size and the source of each. Two of them are
mended from their own whole paintings (`<frozen>/heroes/<role>.png`), nothing is drawn anew:

* plastun: the chest was cut out with the dark ground, the board showed through it; the cloth comes back from the painting;
* lovchiy: the dark ground stayed between the bow and its string; it is taken out.
"""
import hashlib, io, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/game/scene/witches/heroes'
ROLES = 'cossack shield vityaz rubaka lovchiy chumak volhv znahar kobzar plastun'.split()
SHIFT = {'plastun': (1.0, 96, 100), 'lovchiy': (.93, 76, 48)}       # where the cut lies in its painting
CHEST = [(150, 205), (300, 150), (440, 200), (462, 250), (440, 300), (437, 335), (330, 410), (170, 330), (205, 262)]


def packs(src: Path) -> dict:
    d = (src / 'engine/data.js').read_text('utf8')
    return json.JSONDecoder().raw_decode(d, re.search(r'pack\s*=\s*', d).end())[0]


def painting(src: Path, role: str, size: tuple[int, int]) -> np.ndarray:
    s, x, y = SHIFT[role]
    m = cv2.imread(str(src / f'heroes/{role}.png')) if str(src).isascii() else cv2.imdecode(np.fromfile(src / f'heroes/{role}.png', np.uint8), 1)
    m = cv2.cvtColor(m, cv2.COLOR_BGR2RGB)
    if s != 1:
        m = cv2.resize(m, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return m[y:y + size[1], x:x + size[0]].astype(np.float32)


def mend_plastun(a: np.ndarray, src: Path) -> np.ndarray:
    raw = painting(src, 'plastun', (a.shape[1], a.shape[0]))
    al, solid = a[..., 3:] / 255, a[..., 3] > 250
    # the cut was graded a little: the same grade for the cloth that comes back
    g = [np.polyfit(raw[solid][:, i], a[solid][:, i], 1) for i in range(3)]
    cloth = np.dstack([raw[..., i] * g[i][0] + g[i][1] for i in range(3)]).clip(0, 255)
    zone = np.zeros(a.shape[:2], np.uint8)
    cv2.fillPoly(zone, [np.array(CHEST)], 255)
    zone = cv2.GaussianBlur(zone, (0, 0), 1.2).astype(np.float32)[..., None] / 255
    out = np.maximum(al, zone)
    rgb = a[..., :3] * al + cloth * (1 - al)            # a premultiplied edge of the old cut closes over the cloth
    return np.dstack([np.where(zone > 0, rgb * zone + a[..., :3] * (1 - zone), a[..., :3]), out * 255])


def mend_lovchiy(a: np.ndarray, src: Path) -> np.ndarray:
    zone = np.zeros(a.shape[:2], np.uint8)
    cv2.fillPoly(zone, [np.array(BOW_IN)], 255)
    soft = cv2.GaussianBlur(a[..., :3], (0, 0), 1.1)
    # the ground of the painting is a cold black, the folds of the cloak are a warm one
    dark = ((soft.max(2) < 46) & (soft[..., 2] > soft[..., 1] + .6) & (soft[..., 2] > soft[..., 0] + 2) & (zone > 0)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=4)
    big = np.isin(lab, [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] > 260]).astype(np.uint8)
    k = cv2.GaussianBlur(cv2.dilate(big, np.ones((2, 2), np.uint8)) * 255, (0, 0), .7).astype(np.float32) / 255
    return np.dstack([a[..., :3], a[..., 3] * (1 - k)])


# between the wood of the bow and its string, in the pixels of the cut
BOW_IN = [(38, 160), (52, 172), (205, 400), (330, 632), (300, 600), (200, 535), (150, 480), (100, 400), (62, 330), (40, 250)]
# the face for the small places of the cards: the middle and the side of a square in the trimmed picture
FACE = {'cossack': (184, 118, 236), 'shield': (300, 122, 244), 'vityaz': (270, 130, 260), 'rubaka': (292, 146, 292), 'lovchiy': (290, 134, 236),
        'chumak': (184, 190, 210), 'volhv': (330, 212, 270), 'znahar': (232, 96, 192), 'kobzar': (190, 118, 236), 'plastun': (310, 138, 262)}
MEND = {'plastun': mend_plastun, 'lovchiy': mend_lovchiy}


def webp(m: Image.Image) -> bytes:
    b = io.BytesIO()
    m.save(b, 'WEBP', quality=90, method=6, exact=True)
    return b.getvalue()


def main():
    src, img = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    bank, ids = packs(src)['rooms'], json.loads((img / 'ids.json').read_text('utf8'))
    files, info = {}, {}

    def one(role: str):
        raw = (img / ids[bank[role]]).read_bytes()
        a = np.array(Image.open(io.BytesIO(raw)).convert('RGBA')).astype(np.float32)
        if role in MEND:
            a = MEND[role](a, src)
        a = a.clip(0, 255).round().astype(np.uint8)
        m = Image.fromarray(a)
        m = m.crop(m.getchannel('A').point(lambda v: 255 if v > 24 else 0).getbbox())
        x, y, side = FACE[role]
        face = m.crop((x - side // 2, y - side // 2, x - side // 2 + side, y - side // 2 + side)).resize((144, 144), Image.LANCZOS)
        return role, m, {role: webp(m), role + '.face': webp(face)}

    with ThreadPoolExecutor(5) as pool:
        made = list(pool.map(one, ROLES))
    for role, m, got in made:
        files.update(got)
        info[f'sp.hero.{role}'] = {'file': role, 'w': m.width, 'h': m.height, 'source': bank[role], 'mended': role in MEND,
                                   'sha256': hashlib.sha256(files[role]).hexdigest()[:16]}
    text = json.dumps(info, indent=1) + '\n'
    if '--check' in sys.argv:
        bad = [r for r in files if not (OUT / f'{r}.webp').is_file() or (OUT / f'{r}.webp').read_bytes() != files[r]]
        raise SystemExit(f'not the same: {bad}' if bad or (OUT / 'heroes.json').read_text('utf8') != text else print('ten heroes, the same') or 0)
    OUT.mkdir(parents=True, exist_ok=True)
    for r, b in files.items():
        (OUT / f'{r}.webp').write_bytes(b)
    (OUT / 'heroes.json').write_text(text, 'utf8', newline='\n')
    print({r: (info[f'sp.hero.{r}']['w'], info[f'sp.hero.{r}']['h'], len(files[r]) // 1024) for r in ROLES}, sum(map(len, files.values())) // 1024, 'KB')


if __name__ == '__main__':
    main()
