"""B5: connects a finished hand-over of D10 to the client that is launched, whole or not at all.

    python tools/scene/witches_import.py [<directory or name of a revision>]   no name = the newest finished one
    python tools/scene/witches_import.py --back        the build that stood before the last change
    python tools/scene/witches_import.py --rebuild     the same hand-over, the client built anew

The package is checked by the kit's own checker and by `witches_d10.py`, every show is drawn once without a page, the client and the
viewer are built in a copy. Only then the three folders change places: the hand-over in the sources, the build of the client, the viewer.
Whatever fails before that leaves everything as it was. The same revision a second time changes nothing.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import witches_d10 as d10

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(os.environ.get('TB_B5_HOME') or ROOT.parent)            # WITCHES_B5: the viewer, the previous build and temp files
OUT = Path(os.environ.get('TB_D10_OUT') or HOME.parent / 'WITCHES_D10/out')
CHECK = HOME.parent / 'TABLEBOUND_B5_D10/checks/verify_handoff.py'
LIVE = {'d10': d10.HOME, 'dist': ROOT / 'frontend/dist', 'viewer': HOME / 'viewer'}
PREV, WORK = HOME / 'run/previous', HOME / 'run/tmp/import'
Broken = d10.Broken

# every show at the marks of its length, both ways of stillness, each frame twice: a module that throws or draws one moment in two ways is not taken
DRY = r"""
import { pathToFileURL } from 'node:url';
import { readFileSync } from 'node:fs';
const src = process.argv[2], m = JSON.parse(readFileSync(src + '/manifest.json', 'utf8'));
const page = (told) => { const thing = () => new Proxy(function () {}, { get: (_, k) => k === Symbol.toPrimitive ? () => 1 : k === 'width' || k === 'height' ? 1024 : k === 'data' ? new Uint8ClampedArray(4) : thing(), set: (_, k, v) => (told.push([String(k), typeof v === 'object' || typeof v === 'function' ? '*' : v]), true), apply: (_, __, a) => (told.push(a.map((x) => (typeof x === 'number' || typeof x === 'string' ? x : '*'))), thing()), construct: () => thing() }); return thing(); };
globalThis.document = { createElement: () => ({ width: 300, height: 150, getContext: () => page([]) }) };
globalThis.OffscreenCanvas = class { getContext() { return page([]); } }; globalThis.Path2D = class { constructor() { return page([]); } };
let n = 0;
for (const [id, s] of Object.entries(m.slots)) {
  const { draw } = await import(pathToFileURL(src + '/' + s.entry).href), assets = Object.fromEntries((s.assets ?? []).map((a) => [a, { width: 1024, height: 1024 }]));
  for (const v of ['default', ...Object.keys(s.variants ?? {})]) {
    const ms = s.variants?.[v]?.duration_ms ?? s.duration_ms ?? 0;
    for (let k = 0; k <= 12; k++) for (const still of [false, true]) {
      const f = () => { const told = []; draw(page(told), Object.freeze({ variant: v, ageMs: ms * k / 12, nowMs: 5000 + ms * k / 12, still, assets })); return JSON.stringify(told); };
      const a = f(), b = f(); n++;
      if (a !== b) throw new Error(`${id}/${v}: один и тот же миг рисуется по-разному`);
    }
  }
}
console.log(n);
"""


def tell(*a):
    print(*a, flush=True)


def run(cmd, cwd, what, **kw):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf8', errors='replace', shell=isinstance(cmd, str), **kw)
    if r.returncode:
        raise Broken(f'{what}\n' + (r.stdout + r.stderr).strip()[-1500:])
    return r.stdout.strip()


def said(folder):
    """The revision and the mark of the manifest a folder of the client was made from."""
    t = (folder / 'index.ts').read_text('utf8') if (folder / 'index.ts').is_file() else ''
    return [json.loads(m[1]) if (m := re.search(rf'export const {k}: string \| null = (.*);', t)) else None for k in ('REVISION', 'MANIFEST')]


def now():
    """The hand-over of the client that is launched: its revision, the mark of its manifest, and whether the build carries it."""
    rev, sha = said(LIVE['d10'])
    page, mark = LIVE['dist'] / 'index.html', LIVE['dist'] / 'd10.json'
    built = page.is_file() and mark.is_file() and json.loads(mark.read_text('utf8')).get('manifest') == sha
    return rev, sha, built


def pick(name):
    if name:
        for p in (Path(name), OUT / name):
            if p.is_dir():
                return p.resolve()
        raise Broken(f'нет папки {name}')
    done = [p for p in OUT.glob('D10.*') if (p / 'READY.json').is_file()] if OUT.is_dir() else []
    if not done:
        raise Broken(f'в {OUT} нет законченных ревизий')
    return max(done, key=lambda p: [int(n) for n in re.findall(r'\d+', p.name)[1:]])


def link(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def clean(p):
    """Only folders this tool makes. A junction goes as a link, what it leads to stays."""
    nm = p / 'frontend/node_modules'
    if nm.is_junction():
        os.rmdir(nm)
    if p.exists():
        shutil.rmtree(p)


def build(src):
    """The client and the viewer with the hand-over `src` (None = the one connected now), built in a copy; the three new folders."""
    clean(WORK)
    f, w = WORK / 'frontend', WORK / 'new'
    skip = shutil.ignore_patterns('node_modules', 'dist', 'tests', '*.tsbuildinfo')
    shutil.copytree(ROOT / 'frontend', f, ignore=skip, copy_function=link)
    shutil.copytree(ROOT / 'tools/scene/viewer', WORK / 'tools/scene/viewer')
    story = 'backend/content/campaigns/witches_spoon'
    (WORK / story).mkdir(parents=True)
    shutil.copy2(ROOT / story / 'campaign.json', WORK / story)
    run(['cmd', '/c', 'mklink', '/J', str(f / 'node_modules'), str(ROOT / 'frontend/node_modules')], WORK, 'не удалось подключить библиотеки')
    inner = f / d10.HOME.relative_to(ROOT / 'frontend')
    if src:
        shutil.rmtree(inner)                                   # links to the live files: a new folder, never a write over them
        tell('  ', d10.write(inner, src))
    tell('   собираю клиент')
    run('npx tsc -p tsconfig.app.json --noEmit --incremental false', f, 'типы клиента не сошлись:')
    run(f'npx vite build --outDir "{w / "dist"}" --emptyOutDir', f, 'клиент не собрался:')
    tell('   собираю просмотр')
    run(f'npx vite build --config ../tools/scene/viewer/vite.config.mjs --outDir "{w / "viewer"}" --emptyOutDir', f, 'просмотр не собрался:')
    shutil.copytree(inner, w / 'd10')
    rev, sha = said(inner)
    (w / 'dist/d10.json').write_text(json.dumps({'revision': rev, 'manifest': sha}), 'utf8')
    if not (w / 'dist/index.html').is_file() or not (w / 'viewer/index.html').is_file():
        raise Broken('сборка пуста')
    return w


def move(a, b):
    for n in range(60):                                        # a server that reads a file, an indexer: they let go in a moment
        try:
            return a.rename(b)
        except OSError:
            if n == 59:
                raise
            time.sleep(.25)


def swap(new):
    """The three folders of `new` take the places of the live ones, those go to PREV. On any failure all return."""
    aside, done = PREV.with_name('previous.part'), []
    if aside.exists():
        raise Broken(f'прошлая замена оборвалась: верните папки из {aside} на место')
    aside.mkdir(parents=True)
    try:
        for k, live in LIVE.items():
            if live.exists():
                move(live, aside / k)
            done.append(k)
            move(new / k, live)
    except OSError as e:
        for k in reversed(done):
            if LIVE[k].exists():
                move(LIVE[k], new / k)
            if (aside / k).exists():
                move(aside / k, LIVE[k])
        aside.rmdir()
        raise Broken(f'папка занята другой программой, прежняя сборка возвращена: {e}')
    if PREV.exists():
        shutil.rmtree(PREV)
    move(aside, PREV)


def main(args):
    rev, sha, built = now()
    tell(f'Сейчас подключено: {rev or "без комплекта"}')
    if '--back' in args:
        if not PREV.is_dir():
            raise Broken('прежней сборки нет')
        old = PREV.with_name('previous.back')
        move(PREV, old)
        try:
            swap(old)
        except Broken:
            move(old, PREV)
            raise
        old.rmdir()
        return f'Возвращена прежняя сборка: {now()[0] or "без комплекта"}. Повтор --back вернёт обратно.'
    src = None
    if '--rebuild' not in args:
        src = pick(next((a for a in args if not a.startswith('--')), None))
        tell(f'Проверяю {src}')
        want = hashlib.sha256((src / 'manifest.json').read_bytes()).hexdigest() if (src / 'manifest.json').is_file() else ''
        if CHECK.is_file():
            run([sys.executable, '-X', 'utf8', '-B', str(CHECK), str(src)], src.parent, 'проверка комплекта не пройдена:')
        d10.read(src)
        if want == sha and built:
            return f'{rev} уже подключён, ничего не изменено.'
        WORK.parent.mkdir(parents=True, exist_ok=True)
        dry = WORK.parent / 'dry.mjs'
        dry.write_text(DRY, 'utf8')
        tell('   пробных кадров:', run(['node', str(dry), src.as_posix()], WORK.parent, 'постановка не рисуется:', timeout=180))
    try:
        swap(build(src))
    finally:
        clean(WORK)
    rev, sha, built = now()
    if not built:
        raise Broken('в новой сборке нет отметки комплекта; верните прежнюю: --back')
    return f'Готово: {rev or "без комплекта"}. Прежняя сборка сохранена, вернуть её: --back'


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(main(sys.argv[1:]))
    except (Broken, subprocess.TimeoutExpired, OSError, ValueError, KeyError) as e:
        raise SystemExit(f'\nКомплект не подключён, рабочая сборка прежняя.\n{e}')
