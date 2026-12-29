"""B5.1: the three accepted sets of dice, for the ordinary card of an open roll.

    python tools/scene/witches_dice.py <folder with the frozen sources>

Three materials, 25 moments each (one every 25 ms), as they were rendered and accepted; the files are laid down byte for byte.
A sheet is six faces across and two dice down: the column is the face the die ends on, the row is which of the two it is.
`dice.json` keeps of the source only what the page needs to put them where they stood: the height of a die at every moment.
What is up at the end is not written down there: the tool works it out from the turn of the die and stops when a column does
not end on its own number.
"""
import base64, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/game/dice'
SETS = ('bone', 'wood', 'magic')
FRAMES = 25
DEC = json.JSONDecoder()


def up(table: dict, q: list) -> int:
    """The number on the side that looks at the sky when the die is turned by `q`."""
    w, x, y, z = q[:4]
    high = [2 * (x * z - w * y) * a + 2 * (y * z + w * x) * b + (1 - 2 * x * x - 2 * y * y) * c for a, b, c in (s['normal'] for s in table['map'])]
    best = high.index(max(high))
    if high[best] < .9999:
        raise SystemExit('a die does not lie flat at the end')
    return len(table['map'][best]['centres'])


def main():
    src = Path(sys.argv[1]).resolve() / 'engine'
    code, data = (src / 'fixed.js').read_text('utf8'), (src / 'data.js').read_text('utf8')
    bank = DEC.raw_decode(data, re.search(r'pack\s*=\s*', data).end())[0]
    ids = {f'i{bank[k][f"{k}{f}"]}': f'{k}{f:02d}' for k in SETS for f in range(FRAMES)}
    sets = {}
    for k in SETS:
        t = DEC.raw_decode(code, code.index(f'DICE.{k}=') + len(k) + 6)[0]
        if len(t['poses']) != FRAMES or [up(t, q) for q in t['poses'][-1]] != [1, 2, 3, 4, 5, 6] * 2:
            raise SystemExit(f'{k}: the columns do not end on their own numbers')
        sets[k] = {'cell': t['cell'], 'pitch': t['pitch'], 'tilt': t['tilt'], 'height': [[q[4] for q in row] for row in t['poses']]}
    art = OUT / 'art'
    art.mkdir(parents=True, exist_ok=True)
    took = 0
    with open(src / 'TABLEBOUND_D9.html', encoding='utf8') as page:
        for line in page:
            m = re.match(r'<script id="(i[0-9a-f]{14})" type="x/webp">data:image/webp;base64,([^<]+)', line)
            if m and m[1] in ids:
                (art / f'{ids[m[1]]}.webp').write_bytes(base64.b64decode(m[2]))
                took += 1
    if took != len(ids):
        raise SystemExit(f'{took} sheets of {len(ids)}')
    (OUT / 'dice.json').write_text(json.dumps(sets, separators=(',', ':')) + '\n', 'utf8', newline='\n')
    print(took, 'sheets', round(sum(f.stat().st_size for f in art.iterdir()) / 1e6, 1), 'MB')


main()
