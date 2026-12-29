"""The hand-over D10 is connected whole or not at all. Run: python -m pytest tools/scene/tests -q
Builds a real client twice in a folder of its own; the client that is launched is only read."""
import hashlib, json, shutil, sys, zipfile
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
    """A house of its own: the present hand-over copied, a build and a viewer of one file. The checks of the kit want the real
    eleven shows and stay aside (`prove`), and nobody plays."""
    live = {'d10': tmp_path / 'live/d10', 'dist': tmp_path / 'live/dist', 'viewer': tmp_path / 'live/viewer'}
    shutil.copytree(imp.d10.HOME, live['d10'])
    for k in ('dist', 'viewer'):
        live[k].mkdir()
        (live[k] / 'index.html').write_text(k, 'utf8')
    (tmp_path / 'run/tmp').mkdir(parents=True)
    for name, v in (('LIVE', live), ('PREV', tmp_path / 'run/previous'), ('WORK', tmp_path / 'run/tmp/import'), ('TAKEN', tmp_path / 'run/tmp/taken'), ('BOOK', tmp_path / 'run/imports.json'), ('OUT', [tmp_path / 'out']),
                    ('prove', lambda *a: {}), ('played', lambda: None)):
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


def test_a_client_built_anew_keeps_the_hand_over_to_go_back_to(home):
    imp.main([str(pack(home / 'a', rev='D10.7'))])
    imp.main([str(pack(home / 'b', rev='D10.8'))])
    before = look(imp.PREV)
    imp.main(['--rebuild'])                                    # here it builds the hand-over of the sources, the place it keeps is what matters
    assert look(imp.PREV) == before
    imp.main(['--back'])
    assert imp.now()[0] == 'D10.7'


def zipped(folder: Path, to: Path, *more):
    with zipfile.ZipFile(to, 'w') as z:
        for p in folder.rglob('*'):
            if p.is_file():
                z.write(p, f'{folder.name}/{p.relative_to(folder).as_posix()}')
        for name in more:
            z.writestr(name, 'x')
    return to


def test_an_archive_is_the_same_as_its_folder(home):
    a = pack(home / 'D10.7')
    assert 'Готово: D10.7' in imp.main([str(zipped(a, home / 'a.zip'))])
    assert 'ничего не изменено' in imp.main([str(a)])
    assert not imp.TAKEN.exists() and not imp.WORK.exists()
    assert [r['did'] for r in imp.book()] == ['connected', 'same']


@pytest.mark.parametrize('how', ['cut', 'path', 'two', 'text'])
def test_a_bad_archive_changes_nothing(home, how):
    was, a = look(home / 'live'), pack(home / 'D10.7')
    z = zipped(a, home / 'a.zip', *{'path': ['../out.txt'], 'two': ['other/manifest.json']}.get(how, []))
    if how == 'cut':
        z.write_bytes(z.read_bytes()[:-60])
    if how == 'text':
        z.write_text('не архив', 'utf8')
    with pytest.raises((imp.Broken, zipfile.BadZipFile)):
        imp.main([str(z)])
    assert look(home / 'live') == was and not (home / 'run/tmp/out.txt').exists() and not imp.WORK.exists() and not imp.TAKEN.exists()


def test_other_bytes_under_a_known_name_are_refused_also_after_the_way_back(home):
    imp.main([str(pack(home / 'a'))])
    first = look(home / 'live')
    other = pack(home / 'b', code=DRAW.replace('100', '120'))
    for _ in range(2):
        with pytest.raises(imp.Broken) as e:
            imp.main([str(other)])
        assert 'новой ревизией' in str(e.value)
        imp.main(['--back'])
    assert look(home / 'live') == first


def test_nothing_changes_while_a_game_is_open(home, monkeypatch):
    was = look(home / 'live')
    monkeypatch.setattr(imp, 'played', lambda: 19900)
    for args in ([str(pack(home / 'a'))], ['--back'], ['--rebuild']):
        with pytest.raises(imp.Broken) as e:
            imp.main(args)
        assert 'закройте' in str(e.value)
    assert look(home / 'live') == was


def test_variants_with_their_own_modules_and_pictures_of_one_name(home):
    a = pack(home / 'a', 'D10.8')
    (a / 'art/b').mkdir()
    (a / 'art/b/a.webp').write_bytes(b'RIFF1111WEBP')
    (a / 'two.mjs').write_text(DRAW.replace('art/a.webp', 'art/b/a.webp'), 'utf8', newline='\n')
    m = json.loads((a / 'manifest.json').read_text('utf8'))
    for n in ('two.mjs', 'art/b/a.webp'):
        m['files'][n] = {'sha256': hashlib.sha256((a / n).read_bytes()).hexdigest()}
    m['slots']['court.fedor']['variants']['halt'] = {'entry': 'two.mjs', 'assets': ['art/b/a.webp'], 'duration_ms': 0}
    (a / 'manifest.json').write_text(json.dumps(m), 'utf8')
    (a / 'READY.json').write_text(json.dumps({'revision': 'D10.8', 'manifest_sha256': hashlib.sha256((a / 'manifest.json').read_bytes()).hexdigest()}), 'utf8')
    imp.main([str(a)])
    got, text = look(imp.LIVE['d10']), (imp.LIVE['d10'] / 'index.ts').read_text('utf8')
    assert got['art/a.webp'] != got['art/b/a.webp']
    assert "'halt': { draw: two, ms: 0, assets: [\"art/b/a.webp\"] }" in text and "'hold': {}" in text and 'CONTRACT: 1 | 2 = 2' in text


def test_the_round_of_a_revision():
    assert [imp.d10.contract(r) for r in (None, 'D10', 'D10.1', 'D10.1.9', 'D10.2', 'D10.2.1', 'D10.10')] == [1, 1, 1, 1, 2, 2, 2]
