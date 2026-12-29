"""The hand-over D10 is connected whole or not at all. Run: python -m pytest tools/scene/tests -q
Builds a real client twice in a folder of its own; the client that is launched is only read."""
import hashlib, json, shutil, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import witches_import as imp

DRAW = "export function draw(ctx, { ageMs, assets }) { ctx.globalAlpha = Math.min(1, ageMs / 100); ctx.drawImage(assets['art/a.webp'], 0, 0); }\n"


def pack(at: Path, rev='D10.7', code=DRAW, slot='court.fedor', ready=True, spoil=None):
    (at / 'art').mkdir(parents=True)
    (at / 'one.mjs').write_text(code, 'utf8', newline='\n')
    (at / 'art/a.webp').write_bytes(b'RIFF0000WEBP')
    files = {n: {'sha256': hashlib.sha256((at / n).read_bytes()).hexdigest()} for n in ('one.mjs', 'art/a.webp')}
    m = {'format': 'tb.d10.1', 'revision': rev, 'files': files, 'slots': {slot: {'entry': 'one.mjs', 'size': [400, 300], 'anchor': [200, 280], 'duration_ms': 900, 'assets': ['art/a.webp'], 'variants': {'hold': {}}}}}
    (at / 'manifest.json').write_text(json.dumps(m), 'utf8')
    if ready:
        (at / 'READY.json').write_text(json.dumps({'revision': rev, 'manifest_sha256': hashlib.sha256((at / 'manifest.json').read_bytes()).hexdigest()}), 'utf8')
    if spoil:
        (at / spoil).write_bytes(b'other')
    return at


def look(folder: Path):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob('*')) if p.is_file()}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A house of its own: the present hand-over copied, a build and a viewer of one file. The kit's checker wants the real eleven shows and stays aside."""
    live = {'d10': tmp_path / 'live/d10', 'dist': tmp_path / 'live/dist', 'viewer': tmp_path / 'live/viewer'}
    shutil.copytree(imp.d10.HOME, live['d10'])
    for k in ('dist', 'viewer'):
        live[k].mkdir()
        (live[k] / 'index.html').write_text(k, 'utf8')
    (tmp_path / 'run/tmp').mkdir(parents=True)
    for name, v in (('LIVE', live), ('PREV', tmp_path / 'run/previous'), ('WORK', tmp_path / 'run/tmp/import'), ('CHECK', tmp_path / 'none'), ('OUT', tmp_path / 'out')):
        monkeypatch.setattr(imp, name, v)
    return tmp_path


@pytest.mark.parametrize('how, says', [
    ({'ready': False}, 'READY.json'),
    ({'spoil': 'one.mjs'}, 'изменён'),
    ({'spoil': 'manifest.json'}, ''),
    ({'slot': 'hill.moon'}, 'не знает'),
    ({'code': "export function draw(ctx) { fetch('/x'); }\n"}, 'больше, чем рисование'),
    ({'code': "import x from './y.mjs';\n" + DRAW}, 'больше, чем рисование'),
    ({'code': "export function draw() { throw new Error('нет кадра'); }\n"}, 'нет кадра'),
    ({'code': 'export function draw(ctx) { ctx.fillRect(0, 0, ; }\n'}, 'не рисуется'),
    ({'code': 'let n = 0;\nexport function draw(ctx) { ctx.fillRect(n++, 0, 1, 1); }\n'}, 'по-разному'),
])
def test_a_broken_package_changes_nothing(home, how, says):
    was = look(home / 'live')
    with pytest.raises((imp.Broken, ValueError)) as e:
        imp.main([str(pack(home / 'in', **how))])
    assert says in str(e.value)
    assert look(home / 'live') == was and not imp.PREV.exists() and not imp.WORK.exists()


def test_a_client_that_does_not_build_changes_nothing(home, monkeypatch):
    was, run = look(home / 'live'), imp.run
    monkeypatch.setattr(imp, 'run', lambda cmd, *a, **k: run('exit 3' if 'viewer' in str(cmd) else cmd, *a, **k))
    with pytest.raises(imp.Broken):
        imp.main([str(pack(home / 'in'))])
    assert look(home / 'live') == was and not imp.PREV.exists() and not imp.WORK.exists()


def test_a_folder_in_use_brings_the_first_ones_back(home, monkeypatch):
    was, move = look(home / 'live'), imp.move
    new = home / 'new'
    for k in imp.LIVE:
        (new / k).mkdir(parents=True)
        (new / k / 'index.html').write_text('new', 'utf8')

    def busy(a, b):
        if a == imp.LIVE['viewer']:
            raise PermissionError('занято')
        return move(a, b)
    monkeypatch.setattr(imp, 'move', busy)
    with pytest.raises(imp.Broken):
        imp.swap(new)
    assert look(home / 'live') == was and not imp.PREV.exists()


def test_a_new_revision_once_twice_and_back(home):
    was = look(home / 'live')
    pack(home / 'out/D10.7')
    pack(home / 'out/D10.10', 'D10.10')                       # ten is after seven
    pack(home / 'out/D10.11', 'D10.11', ready=False)          # not finished: not taken by itself
    assert 'Готово: D10.10' in imp.main([])
    first = look(home / 'live')
    assert json.loads((imp.LIVE['dist'] / 'd10.json').read_text('utf8'))['revision'] == 'D10.10'
    assert {'one.mjs', 'art/a.webp', 'index.ts'} <= set(look(imp.LIVE['d10'])) and 'court.mjs' not in look(imp.LIVE['d10'])
    assert 'ничего не изменено' in imp.main([])
    assert look(home / 'live') == first
    assert 'Возвращена' in imp.main(['--back'])
    assert look(home / 'live') == was
    imp.main(['--back'])
    assert look(home / 'live') == first
