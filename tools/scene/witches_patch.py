"""B5.2: our own mending of the last hand-over, as a patch to a named revision and not as a hand's work in the client.

    python tools/scene/witches_patch.py            the kept hand-over + the patch = a new revision of its own, whole and marked
    python tools/scene/witches_patch.py --take     the patch written anew from the modules that lie in the client now
    python tools/scene/witches_patch.py --check    is the client drawn by exactly this hand-over with exactly this patch?

The kit itself is never touched: it is opened, its hash is compared, and the revision with the patch is put beside it, into
`<home>/graphics`, with a manifest and a READY of its own. From there it goes the way every hand-over goes: `witches_import.py`.
"""
import difflib, hashlib, json, os, re, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(os.environ.get('TB_B5_HOME') or ROOT.parent)
KEPT = Path(__file__).with_name('stage') / 'witches_spoon/d10_patch'
LIVE = ROOT / 'frontend/src/game/scene/witches/d10'
SAID = json.loads((KEPT / 'base.json').read_text('utf8'))
sha = lambda b: hashlib.sha256(b).hexdigest()


def base() -> dict[str, bytes]:
    f = HOME.parent / SAID['archive']
    if not f.is_file() or sha(f.read_bytes()) != SAID['archive_sha256']:
        raise SystemExit(f'Нет исходной передачи {f} с нужным хешем: патч ложится только на неё.')
    with zipfile.ZipFile(f) as z:
        top = SAID['base'] + '/'
        return {n[len(top):]: z.read(n) for n in z.namelist() if n.startswith(top) and not n.endswith('/')}


def lines(b: bytes) -> list[str]:
    return b.decode('utf8').replace('\r\n', '\n').splitlines(keepends=True)


def diff(name: str, a: bytes, b: bytes) -> str:
    return ''.join(l if l.endswith('\n') else l + '\n\\ No newline at end of file\n' for l in difflib.unified_diff(lines(a), lines(b), 'a/' + name, 'b/' + name))


def lay(name: str, a: bytes, patch: str) -> bytes:
    """The patch on the very text it was taken from: every kept and every taken line has to be there, on its place."""
    old, new, at = lines(a), [], 0
    parts = re.split(r'^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@.*\n', patch, flags=re.M)[1:]
    for first, count, text in zip(parts[::3], parts[1::3], parts[2::3]):
        start = int(first) - (0 if count == '0' else 1)
        new += old[at:start]
        at = start
        rows = re.sub(r'\n\\ No newline at end of file\n', '\0\n', text).splitlines(keepends=True)
        for r in rows:
            mark, r = r[0], r[1:-2] if r.endswith('\0\n') else r[1:]
            if mark in ' -':
                if at >= len(old) or old[at] != r:
                    raise SystemExit(f'{name}: строка {at + 1} не та, на которую рассчитан патч.')
                at += 1
            if mark in ' +':
                new.append(r)
    return ''.join(new + old[at:]).encode('utf8')


def made() -> tuple[dict[str, bytes], bytes, bytes]:
    files = base()
    m = json.loads(files.pop('manifest.json').decode('utf-8-sig'))
    files.pop('READY.json', None)
    for p in sorted(KEPT.glob('*.diff')):
        files[p.stem] = lay(p.stem, files[p.stem], p.read_text('utf8'))
        m['files'][p.stem] = {**m['files'][p.stem], 'sha256': sha(files[p.stem])} if isinstance(m['files'][p.stem], dict) else sha(files[p.stem])
    m['revision'], m['made_from'] = SAID['revision'], {'revision': SAID['base'], 'archive_sha256': SAID['archive_sha256'], 'patched': [p.stem for p in sorted(KEPT.glob('*.diff'))]}
    body = (json.dumps(m, ensure_ascii=False, indent=2) + '\n').encode('utf8')
    return files, body, (json.dumps({'revision': SAID['revision'], 'manifest_sha256': sha(body)}, indent=2) + '\n').encode('utf8')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if '--take' in sys.argv:
        files = base()
        for p in KEPT.glob('*.diff'):
            p.unlink()
        for f in sorted(LIVE.glob('*.mjs')):
            d = diff(f.name, files[f.name], f.read_bytes())
            if d:
                (KEPT / f'{f.name}.diff').write_text(d, 'utf8', newline='\n')
                print(f'{f.name}: +{len(re.findall(r"^[+](?![+][+])", d, re.M))} −{len(re.findall(r"^-(?!--)", d, re.M))}')
        return
    files, body, ready = made()
    if '--check' in sys.argv:
        bad = [f.name for f in sorted(LIVE.glob('*.mjs')) if lines(f.read_bytes()) != lines(files[f.name])]
        mark = re.search(r'MANIFEST: string \| null = "(\w+)"', (LIVE / 'index.ts').read_text('utf8'))
        raise SystemExit(f'В клиенте другое: {bad or "опись"}' if bad or not mark or mark[1] != sha(body) else print(f"{SAID['revision']}: клиент рисует ровно это, опись {sha(body)}"))
    to = HOME / 'graphics' / SAID['revision']
    if (to / 'manifest.json').is_file() and (to / 'manifest.json').read_bytes() != body and '--again' not in sys.argv:
        raise SystemExit(f"{to} уже есть и в ней другое: дайте ревизии новое имя в {KEPT / 'base.json'}")
    shutil.rmtree(to, ignore_errors=True)
    for name, b in {**files, 'manifest.json': body, 'READY.json': ready}.items():
        (to / name).parent.mkdir(parents=True, exist_ok=True)
        (to / name).write_bytes(b)
    pack = to.parent / f"TABLEBOUND_{SAID['revision']}_CLAUDE.zip"
    with zipfile.ZipFile(pack, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p for p in to.rglob('*') if p.is_file()):
            info = zipfile.ZipInfo(f"{SAID['revision']}/{f.relative_to(to).as_posix()}", (2026, 12, 30, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
    print(f"{to}\nопись {sha(body)}\nархив {sha(pack.read_bytes())}")


if __name__ == '__main__':
    main()
