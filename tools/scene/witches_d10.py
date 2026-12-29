"""B5: takes a finished hand-over of D10 into the client, as code of the client: static imports, no loading by a name.

    python tools/scene/witches_d10.py <out/D10.x> [--to <directory>]    the revision named by READY.json
    python tools/scene/witches_d10.py --none       [--to <directory>]    no revision: the client draws with its own pictures

Writes `frontend/src/game/scene/witches/d10/` anew: the modules as they are, the pictures they ask for and `index.ts`.
Nothing is written unless the whole package fits: the marks of `READY.json`, every hash, every slot the client knows.
"""
import hashlib, json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / 'frontend/src/game/scene/witches/d10'
KNOWN = ('fair.sunset', 'court.fedor', 'hill.kat', 'hill.ritual', 'dawn.cast', 'house.sparks', 'house.awake', 'mill.keys.first', 'mill.keys.direct', 'mill.keys.via', 'mill.door')
# a module draws: it asks nobody, loads nothing, keeps no clock and touches nothing of the page
FORBIDDEN = re.compile(r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|importScripts|import\s*\(|eval|Function\s*\(|setTimeout|setInterval|requestAnimationFrame|localStorage|sessionStorage|indexedDB|postMessage|BroadcastChannel|navigator|location|Date\.now|performance\.now|Math\.random)\b')
IMPORT = re.compile(r'^\s*(?:import\b|export\s+.*\bfrom\b)', re.M)
HEAD = "/** Made by `tools/scene/witches_d10.py`: do not edit. */\n"


class Broken(Exception):
    pass


def read(src: Path) -> tuple[dict, str]:
    """The whole package checked; what is said by it and the mark of its manifest."""
    ready, body = src / 'READY.json', src / 'manifest.json'
    if not ready.is_file() or not body.is_file():
        raise Broken('нет READY.json или manifest.json: передача не закончена')
    mark, sha = json.loads(ready.read_text('utf8')), hashlib.sha256(body.read_bytes()).hexdigest()
    m = json.loads(body.read_text('utf8'))
    if m.get('format') != 'tb.d10.1':
        raise Broken(f"формат {m.get('format')!r}, ожидался tb.d10.1")
    if mark.get('manifest_sha256') != sha or mark.get('revision') != m.get('revision') or not re.fullmatch(r'D10(\.\d+){1,2}', str(m.get('revision'))):
        raise Broken('READY.json говорит о другом комплекте')
    for name, info in m['files'].items():
        f = (src / name).resolve()
        if src.resolve() not in f.parents or not f.is_file():
            raise Broken(f'нет файла {name}')
        want = info if isinstance(info, str) else info.get('sha256')
        if hashlib.sha256(f.read_bytes()).hexdigest() != want:
            raise Broken(f'файл {name} изменён после передачи')
    strange = sorted(set(m['slots']) - set(KNOWN))
    if strange:
        raise Broken(f'клиент не знает постановок {strange}')
    for id, s in m['slots'].items():
        for v in (s, *s.get('variants', {}).values()):
            entry, size, anchor = v.get('entry', s['entry']), v.get('size', s['size']), v.get('anchor', s['anchor'])
            if entry not in m['files'] or not re.fullmatch(r'[\w-]+\.mjs', entry):
                raise Broken(f'{id}: входа {entry} нет в описи')
            if not all(isinstance(n, (int, float)) for n in (*size, *anchor)) or max(size) > 4096 or min(size) < 1:
                raise Broken(f'{id}: размер {size}')
            if v.get('duration_ms', 0) < 0 or v.get('duration_ms', 0) > 20000:
                raise Broken(f"{id}: длина {v.get('duration_ms')}")
        for a in s.get('assets', []):
            if a not in m['files']:
                raise Broken(f'{id}: рисунка {a} нет в описи')
        code = (src / s['entry']).read_text('utf8')
        if not re.search(r'export\s+(?:function\s+draw|const\s+draw|\{[^}]*\bdraw\b)', code):
            raise Broken(f"{id}: в {s['entry']} нет draw")
        bad = FORBIDDEN.search(code) or IMPORT.search(code)
        if bad:
            raise Broken(f"{id}: {s['entry']} просит больше, чем рисование: {bad[0].strip()!r}")
    return m, sha


def write(to: Path, src: Path | None) -> str:
    m, sha = read(src) if src else ({'revision': None, 'slots': {}}, None)
    shutil.rmtree(to, ignore_errors=True)
    (to / 'art').mkdir(parents=True)
    mods, arts, rows = {}, set(), []
    for id, s in sorted(m['slots'].items()):
        name = mods.setdefault(s['entry'], re.sub(r'\W', '_', s['entry'][:-4]))
        arts.update(s.get('assets', []))
        base = [s['size'], s['anchor'], s.get('duration_ms', 0)]
        other = {k: v for k, v in s.get('variants', {}).items()}
        for v in other.values():
            if v.get('entry', s['entry']) != s['entry']:
                raise Broken(f'{id}: у варианта свой вход')
        lone = {k: v['duration_ms'] for k, v in other.items() if v.get('duration_ms', base[2]) != base[2]}
        for k, v in other.items():
            if [v.get('size', base[0]), v.get('anchor', base[1])] != base[:2]:
                raise Broken(f'{id}: у варианта {k} свой размер')
        rows.append(f"  '{id}': {{ draw: {name}, size: {json.dumps(base[0])}, anchor: {json.dumps(base[1])}, ms: {base[2]}, variants: {json.dumps(sorted(other))}, lone: {json.dumps(lone)}, assets: {json.dumps(s.get('assets', []))} }},")
    for e, name in mods.items():
        shutil.copyfile(src / e, to / e)
        (to / (e[:-4] + '.d.mts')).write_text(HEAD + "import type { Draw } from './index';\nexport const draw: Draw;\n", 'utf8', newline='\n')
    names = {}
    for a in sorted(arts):
        shutil.copyfile(src / a, to / 'art' / Path(a).name)
        names[a] = Path(a).name
    if len(set(names.values())) != len(names):
        raise Broken('два рисунка с одним именем')
    (to / 'index.ts').write_text(HEAD
        + ''.join(f"import {{ draw as {n} }} from './{e}';\n" for e, n in sorted(mods.items()))
        + '\nexport interface DrawFrame { variant: string; ageMs: number; nowMs: number; still: boolean; assets: Readonly<Record<string, CanvasImageSource>> }\n'
        + 'export type Draw = (ctx: CanvasRenderingContext2D, frame: DrawFrame) => void;\n'
        + 'export interface Slot { draw: Draw; size: number[]; anchor: number[]; ms: number; variants: string[]; lone: Record<string, number>; assets: string[] }\n'
        + f"export const REVISION: string | null = {json.dumps(m['revision'])};\nexport const MANIFEST: string | null = {json.dumps(sha)};\n"
        + 'export const SLOTS: Readonly<Record<string, Slot>> = {\n' + ''.join(r + '\n' for r in rows) + '};\n'
        + ("const FILES = import.meta.glob('./art/*', { query: '?url', import: 'default', eager: true }) as Record<string, string>;\n" if names else 'const FILES: Record<string, string> = {};\n')
        + "export const fileOf = (asset: string): string => FILES[`./${asset}`] ?? '';\n", 'utf8', newline='\n')
    if not names:
        (to / 'art').rmdir()
    return f"{m['revision'] or 'без комплекта'}: постановок {len(m['slots'])}, модулей {len(mods)}, рисунков {len(names)}"


def main():
    args = sys.argv[1:]
    to = Path(args[args.index('--to') + 1]).resolve() if '--to' in args else HOME
    try:
        print(write(to, None if '--none' in args else Path(args[0]).resolve()))
    except Broken as e:
        raise SystemExit(f'Комплект не взят: {e}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
