"""B5: the pictures of the accepted scenes, each once, by the hash of its bytes.

    python tools/scene/witches_art.py <frozen sources> <extracted images> [--all]

Writes `frontend/src/game/scene/witches/art/<id>.<ext>` and `art.json`: for every engine the names it asks for. With
`witches_use.json` beside this file (the names the engines really asked for over every show and every look of every map,
recorded by the viewer page of the build) only those are taken; `--all` takes the whole banks to record it again.
A turn told by a row of numbered pictures (the lid of the casket `Kcap00..72`, the key in its lock `Kbit00..24`) is taken as a
whole row: a recording made at chosen moments meets only some of them, the game at its own pace asks for any.
"""
import hashlib, json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/game/scene/witches/art'
USE = Path(__file__).with_name('witches_use.json')
DEC = json.JSONDecoder()


def rows(names: list, bank: dict) -> list:
    """The names with every row of numbered pictures made whole."""
    heads = {k[:-2] for k in names if k[-2:].isdigit()}
    return sorted({*names, *(k for k in bank if k[-2:].isdigit() and k[:-2] in heads)})


def packs(src: Path) -> dict:
    d = (src / 'engine/data.js').read_text('utf8')
    return DEC.raw_decode(d, re.search(r'pack\s*=\s*', d).end())[0]


def main():
    src, img = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    p = packs(src)
    six = json.loads((src / 'engine/before_pack.json').read_text('utf8'))['o6']
    pick = lambda bank, names: {k: bank[k] for k in names.split()}
    banks = {
        'field': {**p['field9'], **p['field'], **p['d8']},
        'rooms': {**pick(p['d8'], 'mother worried blossom sedge'), **p['rooms'], **p['locks']},
        'grove': {**p['trees'], **pick(p['new'], 'ostap breadDish'), **pick(p['rooms'], 'bootSolo sabre chest feather'), **pick(p['field'], 'wolf'), **p['flux']},
        'fair': {**pick(p['rooms'], 'LlooseFed LstepKat Lgate Lshop Lplank Lcossack Lrubaka Lleaf gate cup barrel lamp whistle bootSolo ser curled grasp'), **pick(p['d8'], 'mother worried blossom sedge'), **p['new']},
        'six': six,
    }
    ids = json.loads((img / 'ids.json').read_text('utf8'))
    files = {}
    OUT.mkdir(parents=True, exist_ok=True)
    own = {f.stem: f for f in [*sorted((src / 'layers').glob('*.webp')), *sorted((src / 'still').glob('*.webp'))]}

    def own_id(f: Path) -> str:
        k = hashlib.sha256(f.read_bytes()).hexdigest()[:14]
        files[k] = f
        return k

    banks['own'] = {k: own_id(f) for k, f in own.items()}
    banks['rooms']['roof'] = banks['own'].pop('x_roof')     # the roofs of the corrected flight, not those of D9
    banks['rooms']['admitDawn'] = banks['own'].pop('x_admitDawn')     # witches_dawnsky.py: the same two people at sunrise
    for bank in banks.values():
        for k in bank.values():
            files.setdefault(k, img / ids[k] if k in ids else None)
    use = {}
    if '--all' not in sys.argv and USE.is_file():
        use = {g: rows(ks, banks[g.split('/')[0]]) for g, ks in json.loads(USE.read_text('utf8')).items()}
        for name, bank in banks.items():
            want = {k for g, ks in use.items() if g.split('/')[0] == name for k in ks}
            lost = want - set(bank)
            if lost:
                raise SystemExit(f'{name}: no such pictures {sorted(lost)}')
            if name != 'own':
                banks[name] = {k: v for k, v in bank.items() if k in want}
    took = {k for b in banks.values() for k in b.values()}
    lost = sorted(k for k in took if not files.get(k) or not files[k].is_file())
    if lost:
        raise SystemExit(f'{len(lost)} pictures are not there: {lost[:8]}')
    for f in OUT.iterdir():
        if f.stem not in took:
            f.unlink()
    for k in sorted(took):
        to = OUT / (k + files[k].suffix)
        if not to.is_file():
            shutil.copyfile(files[k], to)
    (OUT.parent / 'art.json').write_text(json.dumps({'banks': {k: dict(sorted(b.items())) for k, b in banks.items()}, 'use': use}, indent=0) + '\n', 'utf8', newline='\n')
    print({k: len(b) for k, b in banks.items()}, len(took), 'files', round(sum((OUT / (k + files[k].suffix)).stat().st_size for k in took) / 1e6, 1), 'MB')


if __name__ == '__main__':
    main()
