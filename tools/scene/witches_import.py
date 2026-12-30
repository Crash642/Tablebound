"""B5: connects a finished hand-over of D10 to the client that is launched, whole or not at all.

    python tools/scene/witches_import.py [<archive, directory or name of a revision>]   no name = the newest finished one
    python tools/scene/witches_import.py --back        the build that stood before the last change
    python tools/scene/witches_import.py --rebuild     the same hand-over, the client built anew; the build to go back to stays
    python tools/scene/witches_import.py --status      what is connected

The package is taken into a folder of its own and only that copy is looked at and built. It is checked by the three checks of the
kit and by `witches_d10.py`, every show is drawn once without a page, the client and the viewer are built in a copy. Only then the
three folders change places: the hand-over in the sources, the build of the client, the viewer. Whatever fails before that leaves
everything as it was. The same revision a second time changes nothing; other bytes under a name that has been here are refused.
Nothing is changed while a game of this branch is open: a page takes parts of the client as it goes.
"""
import hashlib, json, os, re, shutil, socket, subprocess, sys, time, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import witches_d10 as d10

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(os.environ.get('TB_B5_HOME') or ROOT.parent)            # the folder of the branch: the viewer, the previous build and temp files
OUT = [Path(p) for p in os.environ['TB_D10_OUT'].split(os.pathsep)] if os.environ.get('TB_D10_OUT') else [*sorted(HOME.parent.glob('WITCHES_D10*/out')), HOME / 'graphics']
CHECKS = HOME.parent / 'TABLEBOUND_B5_D10_2/checks'
CHROME = [Path(os.environ.get(k, '')) / 'Google/Chrome/Application/chrome.exe' for k in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')]
# the first round, as it was given: its probe in a browser is known to end with 1 and it is taken for the time being
KNOWN = {'19def0e53640624c18855391c18846961aaf5d28edd2f38d68f3bee846d44888': 'D10.1'}
PORTS = range(19870, 19909, 2)
LIVE = {'d10': d10.HOME, 'dist': ROOT / 'frontend/dist', 'viewer': HOME / 'viewer'}
PREV, WORK, TAKEN, BOOK = HOME / 'run/previous', HOME / 'run/tmp/import', HOME / 'run/tmp/taken', HOME / 'run/imports.json'
Broken = d10.Broken
BASE = 'd7b6fbadffe5d3ba3b4dba464522143b094b8aab7fd7a5a0a6ab8c596bf22bd2'      # the review page every hand-over is made against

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
        for p in (Path(name), *(o / name for o in OUT)):
            if p.is_dir() or p.is_file() and zipfile.is_zipfile(p):
                return p.resolve()
        raise Broken(f'нет папки или архива {name}')
    done = [p for o in OUT if o.is_dir() for p in o.glob('D10.*') if (p / 'READY.json').is_file()]
    if not done:
        raise Broken(f"в {' и '.join(map(str, OUT))} нет законченных ревизий")
    return max(done, key=lambda p: [int(n) for n in re.findall(r'\d+', p.name)[1:]])


def take(src):
    """The package in a new folder of its own: what is looked at is what is built, whatever happens to the source meanwhile."""
    if TAKEN.exists():
        shutil.rmtree(TAKEN)
    TAKEN.mkdir(parents=True)
    if src.is_dir():
        root = src if (src / 'manifest.json').is_file() else next((p.parent for p in src.glob('*/manifest.json')), src)
        shutil.copytree(root, TAKEN / 'it')
        return TAKEN / 'it'
    with zipfile.ZipFile(src) as z:
        infos = z.infolist()
        if len(infos) > 5000 or sum(i.file_size for i in infos) > 1 << 30:
            raise Broken('архив слишком велик для комплекта')
        for i in infos:
            if i.filename.startswith(('/', '\\')) or ':' in i.filename or '..' in Path(i.filename).parts or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise Broken(f'в архиве чужой путь {i.filename!r}')
        z.extractall(TAKEN / 'it')
    roots = [p.parent for p in (TAKEN / 'it').rglob('manifest.json')]
    if len(roots) != 1:
        raise Broken(f'в архиве {len(roots)} описей manifest.json, нужна одна')
    return roots[0]


def book():
    return json.loads(BOOK.read_text('utf8')) if BOOK.is_file() else []


def note(**row):
    BOOK.parent.mkdir(parents=True, exist_ok=True)
    part = BOOK.with_suffix('.part')
    part.write_text(json.dumps([*book(), {'time': time.strftime('%Y-%m-%d %H:%M:%S'), **row}], ensure_ascii=False, indent=1), 'utf8')
    os.replace(part, BOOK)


def played():
    """Is a game of this branch open? (its launcher takes the first free of these ports)"""
    for p in PORTS:
        with socket.socket() as c:
            c.settimeout(.2)
            if c.connect_ex(('127.0.0.1', p)) == 0:
                return p
    return None


def python_with_browser():
    for exe in dict.fromkeys(x for x in (sys.executable, shutil.which('python'), shutil.which('py')) if x):
        if subprocess.run([exe, '-c', 'import playwright'], capture_output=True).returncode == 0:
            return exe
    raise Broken('проба в браузере требует Python с Playwright: python -m pip install playwright')


def prove(src, rev, sha):
    """The three checks of the kit, unchanged. Returns what they said; the first round alone may fail the last of them. A round after
    D10.2 is asked the same by way of `witches_probe.py`, which adds the demands of its own and lets nothing pass."""
    later = [int(n) for n in re.findall(r'\d+', rev)] > [10, 2]
    probe = [str(Path(__file__).with_name('witches_probe.py')), str(src), '--checks', str(CHECKS)] if later else [str(CHECKS / 'probe_102.py'), str(src)]
    if not (CHECKS / 'probe_102.py').is_file():
        raise Broken(f'нет проверок комплекта: {CHECKS}')
    run([sys.executable, '-X', 'utf8', '-B', str(CHECKS / 'verify_handoff.py'), str(src)], CHECKS, 'проверка описи не пройдена:')
    run([sys.executable, '-X', 'utf8', '-B', *probe, '--structure'], CHECKS, 'проверка совместимости не пройдена:')
    told, chrome = BOOK.with_name('out') / f'probe-{rev}-{time.strftime("%m%d-%H%M%S")}.json', next((p for p in CHROME if p.is_file()), None)
    told.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([python_with_browser(), '-X', 'utf8', '-B', *probe, *(['--browser', str(chrome)] if chrome else []), '--json', str(told)],
                       cwd=CHECKS, capture_output=True, text=True, encoding='utf8', errors='replace', timeout=600)
    bad = json.loads(told.read_text('utf8')) if told.is_file() else {}
    sound = bool(bad) and not bad.get('browser_errors') and not bad.get('incomplete')
    if r.returncode and not (r.returncode == 1 and sound and KNOWN.get(sha) == rev):
        raise Broken(f"проба в браузере: код {r.returncode}\n" + (', '.join(bad.get('fail', []) + bad.get('incomplete', [])) or (r.stdout + r.stderr).strip()[-900:]))
    tell(f"   опись 0, совместимость 0, браузер {r.returncode}" + (f" (исходная {rev}, {len(bad['fail'])} известных расхождений: сборка предварительная)" if bad.get('fail') else ''))
    return {'verify': 0, 'structure': 0, 'browser': r.returncode, 'probe': told.name}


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
    git = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    (w / 'dist/d10.json').write_text(json.dumps({'revision': rev, 'manifest': sha, 'contract': d10.contract(rev), 'base_review': BASE, 'client': git,
                                                 'modules': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(inner.glob('*.mjs'))}}, indent=1), 'utf8')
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


def swap(new, keep=False):
    """The three folders of `new` take the places of the live ones, those go to PREV. On any failure all return.
    `keep`: PREV is another hand-over and stays the one to go back to; the build that is replaced was the same hand-over."""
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
    if keep:
        return shutil.rmtree(aside)
    if PREV.exists():
        shutil.rmtree(PREV)
    move(aside, PREV)


def other(sha):
    """The build to go back to holds another hand-over than `sha`."""
    try:
        return json.loads((PREV / 'dist/d10.json').read_text('utf8')).get('manifest') != sha
    except (OSError, ValueError):
        return False


def main(args):
    rev, sha, built = now()
    tell(f'Сейчас подключено: {rev or "без комплекта"}' + (f' · опись {sha}' if sha else ''))
    if '--status' in args:
        return 'Собрано и готово к запуску.' if built else 'Сборка не совпадает с исходниками: --rebuild'
    if port := played():
        raise Broken(f'открыта партия B5 (порт {port}): закройте её окно и повторите, сборка меняется только между запусками')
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
        note(did='back', was=rev, revision=now()[0], manifest=now()[1])
        return f'Возвращена прежняя сборка: {now()[0] or "без комплекта"}. Повтор --back вернёт обратно.'
    src, proof = None, {}
    try:
        if '--rebuild' not in args:
            given = pick(next((a for a in args if not a.startswith('--')), None))
            tell(f'Проверяю {given}')
            src = take(given)
            m, want = d10.read(src)
            name = m['revision']
            if want == sha and built:
                note(did='same', revision=name, manifest=want, source=str(given))
                return f'{rev} уже подключён, ничего не изменено.'
            if any(r.get('revision') == name and r.get('manifest') not in (None, want) for r in [{'revision': rev, 'manifest': sha}, *book()] if r.get('did') != 'refused'):
                raise Broken(f'под именем {name} уже был другой комплект; исправленный пакет должен прийти новой ревизией')
            proof = prove(src, name, want)
            dry = WORK.parent / 'dry.mjs'
            dry.write_text(DRY, 'utf8')
            tell('   пробных кадров:', run(['node', str(dry), src.as_posix()], WORK.parent, 'постановка не рисуется:', timeout=300))
        swap(build(src), keep=not src and other(sha))
    except (Broken, ValueError, KeyError) as e:
        if '--rebuild' not in args:
            note(did='refused', revision=rev, source=' '.join(a for a in args if not a.startswith('--')), why=str(e)[:400])
        raise
    finally:
        clean(WORK)
        if TAKEN.exists():
            shutil.rmtree(TAKEN)
    was, (rev, sha, built) = rev, now()
    if not built:
        raise Broken('в новой сборке нет отметки комплекта; верните прежнюю: --back')
    note(did='connected' if src else 'rebuilt', was=was, revision=rev, manifest=sha, **proof)
    return f'Готово: {rev or "без комплекта"}. Прежняя сборка сохранена, вернуть её: --back'


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(main(sys.argv[1:]))
    except (Broken, subprocess.TimeoutExpired, OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        raise SystemExit(f'\nКомплект не подключён, рабочая сборка прежняя.\n{e}')
