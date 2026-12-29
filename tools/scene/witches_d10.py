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


def contract(revision) -> int:
    return 2 if revision and [int(n) for n in re.findall(r'\d+', revision)] >= [10, 2] else 1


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
        for name, v in (('default', s), *s.get('variants', {}).items()):
            entry, size, anchor = v.get('entry', s['entry']), v.get('size', s['size']), v.get('anchor', s['anchor'])
            if entry not in m['files'] or not re.fullmatch(r'[\w-]+\.mjs', entry):
                raise Broken(f'{id}: входа {entry} нет в описи')
            if not all(isinstance(n, (int, float)) for n in (*size, *anchor)) or max(size) > 4096 or min(size) < 1:
                raise Broken(f'{id}: размер {size}')
            for a in v.get('assets', []):
                if a not in m['files'] or not re.fullmatch(r'(?:[\w-]+/)*[\w.-]+\.(?:webp|png|jpe?g)', a):
                    raise Broken(f'{id}/{name}: рисунка {a} нет в описи')
            if v.get('duration_ms', 0) < 0 or v.get('duration_ms', 0) > 20000:
                raise Broken(f"{id}: длина {v.get('duration_ms')}")
        for entry in sorted({v.get('entry', s['entry']) for v in (s, *s.get('variants', {}).values())}):
            code = (src / entry).read_text('utf8')
            if not re.search(r'export\s+(?:function\s+draw|const\s+draw|\{[^}]*\bdraw\b)', code):
                raise Broken(f'{id}: в {entry} нет draw')
            bad = FORBIDDEN.search(code) or IMPORT.search(code)
            if bad:
                raise Broken(f'{id}: {entry} просит больше, чем рисование: {bad[0].strip()!r}')
    return m, sha


def write(to: Path, src: Path | None) -> str:
    m, sha = read(src) if src else ({'revision': None, 'slots': {}}, None)
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    mods, arts, rows = {}, set(), []

    def show(v, s):
        entry = v.get('entry', s['entry'])
        return {'draw': mods.setdefault(entry, re.sub(r'\W', '_', entry[:-4])), 'size': v.get('size', s['size']), 'anchor': v.get('anchor', s['anchor']),
                'ms': v.get('duration_ms', s.get('duration_ms', 0)), 'assets': v.get('assets', s.get('assets', []))}

    details = sorted({k for s in m['slots'].values() for e in {s['entry']} for k in re.findall(r"\bdetail\s*===?\s*['\"](\w+)['\"]", (src / e).read_text('utf8'))}) if src else []

    footing = bool(src and 'hill.ritual' in m['slots'] and re.search(r'\bheroCells\b', (src / m['slots']['hill.ritual']['entry']).read_text('utf8')))

    def said(d):
        return ', '.join(f"{k}: {d[k] if k == 'draw' else json.dumps(d[k])}" for k in d)
    for id, s in sorted(m['slots'].items()):
        base, other = show(s, s), {k: show(v, s) for k, v in sorted(s.get('variants', {}).items())}
        for d in (base, *other.values()):
            arts.update(d['assets'])
        # a variant says only what it has of its own
        own = ', '.join(f"'{k}': {{ {said({x: v[x] for x in v if v[x] != base[x]})} }}".replace('{  }', '{}') for k, v in other.items())
        rows.append(f"  '{id}': {{ {said(base)}, variants: {{ {own} }} }},".replace('{  }', '{}'))
    for e, name in mods.items():
        shutil.copyfile(src / e, to / e)
        (to / (e[:-4] + '.d.mts')).write_text(HEAD + "import type { Draw } from './index';\nexport const draw: Draw;\n", 'utf8', newline='\n')
    for a in sorted(arts):                                     # by its whole path: two pictures of one name stay two
        (to / a).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / a, to / a)
    (to / 'index.ts').write_text(HEAD
        + ''.join(f"import {{ draw as {n} }} from './{e}';\n" for e, n in sorted(mods.items()))
        + '\nexport interface DrawFrame { variant: string; ageMs: number; nowMs: number; still: boolean; assets: Readonly<Record<string, CanvasImageSource>>; visibleIds?: readonly string[]; detail?: string; staticPose?: boolean; control?: boolean; spent?: number; grass?: boolean; heroCells?: readonly (readonly [number, number])[] }\n'
        + '/** What a module may say of the moment it has drawn: points of the field. */\n'
        + 'export interface Drawn { threadAnchor?: readonly number[]; rimCenter?: readonly number[]; arm?: Readonly<Record<string, readonly number[]>> }\n'
        + 'export type Draw = (ctx: CanvasRenderingContext2D, frame: DrawFrame) => unknown;\n'
        + 'export interface Show { draw: Draw; size: number[]; anchor: number[]; ms: number; assets: string[] }\n'
        + 'export interface Slot extends Show { variants: Record<string, Partial<Show>> }\n'
        + f"export const REVISION: string | null = {json.dumps(m['revision'])};\nexport const MANIFEST: string | null = {json.dumps(sha)};\n"
        + '/** 2 = from D10.2 on: a pose to stand still in, the blow by the open ids, the points of the thread. */\n'
        + f"export const CONTRACT: 1 | 2 = {contract(m['revision'])};\n"
        + '/** The foregrounds a module draws on their own when `detail` names them. */\n'
        + f"export const DETAILS: readonly string[] = {json.dumps(details)};\n"
        + '/** The ritual lays a support of its own under the heroes who stand at the pot (`heroCells`). */\n'
        + f"export const FOOTING: boolean = {json.dumps(footing)};\n"
        + 'export const SLOTS: Readonly<Record<string, Slot>> = {\n' + ''.join(r + '\n' for r in rows) + '};\n'
        + ("const FILES = import.meta.glob('./**/*.{webp,png,jpg,jpeg}', { query: '?url', import: 'default', eager: true }) as Record<string, string>;\n" if arts else 'const FILES: Record<string, string> = {};\n')
        + "export const fileOf = (asset: string): string => FILES[`./${asset}`] ?? '';\n", 'utf8', newline='\n')
    return f"{m['revision'] or 'без комплекта'}: постановок {len(m['slots'])}, модулей {len(mods)}, рисунков {len(arts)}"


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
