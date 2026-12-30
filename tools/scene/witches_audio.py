"""B5.4: the finished sound of the campaign (A2.2) as a version of its own beside the game. The delivery is only read.

    python tools/scene/witches_audio.py install <FINAL folder | A22_INTEGRATION.zip> --root <audio folder> [--accepted <voice_test>]
    python tools/scene/witches_audio.py rollback --root <audio folder>
    python tools/scene/witches_audio.py status   --root <audio folder>
    python tools/scene/witches_audio.py check <FINAL | zip> [--accepted <voice_test>]      looks, changes nothing

``install``: every sum of the delivery, every index against the others, every line against the campaign as it is now; then the
files that may sound in the room are copied into ``packs/<version>`` (never what is left as text, never a personal one) and
only a whole version is switched on (``active.json``). Whatever goes wrong, the version that was on stays on, untouched.
A game that has begun keeps its version when a newer one is put in.
``rollback`` takes the version back, out of the games begun with it too, and switches the one before it on again; the program has to
be started anew for it. ``--accepted``: the recordings the owner has chosen before must be here to the byte."""
from __future__ import annotations

import argparse
import collections
import hashlib
import io
import json
import os
import shutil
import sys
import time
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.game import builtin_campaigns, publish, soundpack, stage, voices  # noqa: E402

RATE, CAMPAIGN, FLOOR = 24000, 'witches_spoon', 15 * 2**30
# Windows does not let a folder or a file be renamed while a virus scanner still reads what has just been written
PATIENCE, STEP = 30.0, .25
INDEXES = ('VOICE_INDEX.json', 'voice_preview.json', 'SFX_INDEX.json', 'MUSIC_INDEX.json', 'BINDINGS.json', 'CAST_LOCK.json', 'IMPORT_CHECK.json')
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


class Refused(Exception):
    """The delivery is not taken. The version that is on stays."""


class Source:
    """The delivery: a folder or the archive it came in. Read only."""
    def __init__(self, p: Path) -> None:
        try:
            self.zip = zipfile.ZipFile(p) if p.is_file() else None
        except (zipfile.BadZipFile, OSError) as e:
            raise Refused(f'архив не читается целиком: {p.name} ({e})') from e
        self.at = p
        if self.zip:
            root = next((n[:-len('SHA256SUMS.txt')] for n in self.zip.namelist() if n.endswith('FINAL/SHA256SUMS.txt')), None)
            if root is None:
                raise Refused('в архиве нет FINAL/SHA256SUMS.txt')
            self.root = root
        elif not (p / 'SHA256SUMS.txt').is_file():
            raise Refused(f'нет SHA256SUMS.txt в {p}')

    def read(self, name: str) -> bytes:
        try:
            return self.zip.read(self.root + name) if self.zip else (self.at / name).read_bytes()
        except (OSError, KeyError, zipfile.BadZipFile) as e:
            raise Refused(f'не читается {name}: {e}') from e

    def names(self) -> set[str]:
        if self.zip:
            return {n[len(self.root):] for n in self.zip.namelist() if n.startswith(self.root) and not n.endswith('/')}
        return {f.relative_to(self.at).as_posix() for f in self.at.rglob('*') if f.is_file()}


def samples(name: str, data: bytes) -> int:
    try:
        with wave.open(io.BytesIO(data)) as w:
            n = w.getnframes()
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2) or not n or len(w.readframes(n)) != n * 2:
                raise Refused(f'{name}: ожидается целый моно PCM16 {RATE} Гц')
            return n
    except (wave.Error, EOFError) as e:
        raise Refused(f'{name}: {e}') from e


def lines_now() -> tuple[str, dict]:
    """The campaign as it is in this tree: its edition, and every line with what a recording of it has to prove."""
    folder = builtin_campaigns.CAMPAIGNS_DIR / CAMPAIGN
    v = stage.read_edition(folder)
    p = stage.read_pack(CAMPAIGN, ROOT / 'tools/scene/stage' / CAMPAIGN, folder)
    if p is None or p.roles is None:
        raise Refused('roles.json кампании не читается')
    check, publish.validate_campaign = publish.validate_campaign, lambda *a, **k: []       # only the fingerprint: a minute and a half of rules says nothing of the sound
    try:
        edition = builtin_campaigns.publish_builtin(builtin_campaigns.load_builtin(CAMPAIGN, folder.parent)).content_hash
    finally:
        publish.validate_campaign = check
    return edition, {x.ref: {'text': x.text, 'role': stage.role_of(p, x), 'locale': p.roles.locale, 'scope': voices.scope_of(x.ref, p.text_only)}
                     for x in stage.lines(v).values() if x.text.strip()}


def look(src: Source, accepted: Path | None, say=print) -> dict:
    """Everything is read and compared. Returns the version as it will be written, with the bytes of its files on call."""
    raw = src.read('SHA256SUMS.txt')
    sums = {n.strip().lstrip('*'): h for h, n in (x.split(None, 1) for x in raw.decode('utf-8').splitlines() if x.strip())}
    extra = src.names() - set(sums) - {'SHA256SUMS.txt'}
    if extra:
        raise Refused(f'файлы без суммы: {sorted(extra)[:3]}')
    size: dict[str, int] = {}
    wav: dict[str, int] = {}
    def one(x: tuple[str, str]) -> None:
        n, h = x
        b = src.read(n)
        if sha(b) != h:
            raise Refused(f'{n}: сумма не сошлась')
        size[n] = len(b)
        if n.endswith('.wav'):
            wav[n] = samples(n, b)
    with ThreadPoolExecutor(1 if src.zip else 12) as pool:
        list(pool.map(one, sums.items()))
    say(f'суммы: {len(sums)} файлов сошлись, из них звуков {len(wav)}')
    V, P, S, M, B, C, _ = (json.loads(src.read(n)) for n in INDEXES)
    edition, lines = lines_now()
    if not V['edition'] == edition:
        raise Refused(f'редакция поставки {V["edition"][:12]}, здесь {edition[:12]}: нужна сверка строк')
    rows = {r['id']: r for r in V['rows']}
    if len(rows) != len(V['rows']) or set(rows) != set(lines):
        raise Refused(f'строк в поставке {len(V["rows"])}, в кампании {len(lines)}; лишних {len(set(rows) - set(lines))}, нет {len(set(lines) - set(rows))}')
    files: dict[str, dict] = {}

    def take(name: str, h: str) -> str:
        if sums.get(name) != h:
            raise Refused(f'{name}: индекс называет другой звук')
        aid = soundpack.PREFIX + h[:16]
        if files.setdefault(aid, {'sha': h, 'from': name, 'samples': wav[name], 'bytes': size[name]})['sha'] != h:
            raise Refused(f'{name}: два звука с одним началом суммы')
        return aid

    voice, text, roles = {}, collections.Counter(), {}
    for i, r in rows.items():
        x = lines[i]
        if (r['text'], r['role'], r['locale'], r['scope'], r['text_sha256']) != (x['text'], x['role'], x['locale'], x['scope'], stage.sha(x['text'])):
            raise Refused(f'{i}: слова, роль, язык или доступ не те, что в кампании')
        if r['access'] != 'open' or not r['enabled'] or r['scope'] != 'open':
            text[r['access']] += 1
            continue                          # stays text: neither the file nor its name leaves the delivery
        if roles.setdefault(r['role'], (r['ref'], r['profile_sha256'])) != (r['ref'], r['profile_sha256']):
            raise Refused(f'{i}: у роли {r["role"]} два голоса')
        lock = C['roles'][r['role']] if isinstance(C.get('roles'), dict) else next(q for q in C['roles'] if q['role'] == r['role'])
        if lock['ref'] != r['ref'] or lock['profile_sha256'] != r['profile_sha256']:
            raise Refused(f'{i}: голос не тот, что закреплён в CAST_LOCK')
        voice[i] = {'audio': take(r['file'], r['audio_sha256']), 'sha': r['text_sha256'], 'role': r['role'], 'locale': r['locale'], 'scope': r['scope'],
                    'audio_sha': r['audio_sha256'], 'gain_db': r['gain_db'], 'seconds': r['seconds'], 'closed_talk': r['closed_talk']}
    old = {x['id']: (x['sha'], x['role'], x['locale'], x['scope'], x['audio_sha']) for x in P['lines']}
    if old != {i: (v['sha'], v['role'], v['locale'], v['scope'], v['audio_sha']) for i, v in voice.items()}:
        raise Refused('voice_preview.json и VOICE_INDEX.json называют разное')
    say(f'голоса: {len(voice)} открытых реплик, {len({v["audio"] for v in voice.values()})} записей, {len(roles)} ролей, у каждой один голос; остаются текстом {dict(text)}')
    sfx = {k: {'audio': take(a['file'], a['sha256']), 'onset_ms': a['onset_ms'], 'seconds': a['seconds']} for k, a in S['assets'].items()}
    beds, music = {}, {}
    for r in M['rows']:
        x = {'audio': take(r['file'], r['sha256']), 'seconds': r['seconds'], 'fade_out_ms': r['fade_out_ms'], 'loop': r['loop'], 'bus': r['bus']}
        if r['loop']:
            x['end'] = r['end_sample']
            if r['start_sample'] != 0 or not 0 < r['end_sample'] <= wav[r['file']]:
                raise Refused(f'{r["key"]}: петля вне записи')
        (beds if r['bus'] == 'ambience' else music)[r['key']] = x
    codes = {}
    for r in S['rows']:
        ph = {}
        for f in r['phases']:
            L = []
            for y in f['layers']:
                if y['bus'] == 'control':          # an order to what is sounding already, not a sound
                    L.append({'bus': 'control', 'key': y['key']})
                    continue
                where = sfx if y['bus'] not in ('ambience', 'music') else beds if y['bus'] == 'ambience' else music
                keys = y.get('variants') or [y['key']]
                if any(k not in where for k in keys):
                    raise Refused(f'{r["code"]}/{f["phase"]}: нет звука {y["key"]}')
                L.append({'bus': y['bus'], 'key': y['key'], 'use': keys, 'delay_ms': y.get('delay_ms', 0), 'gain_db': y.get('gain_db', 0)})
            ph[f['phase']] = {'layers': L, **{k: f[k] for k in ('trigger', 'hit', 'clock') if k in f}}
        codes[r['code']] = {'mechanic': r['mechanic'], 'phases': ph}
    say(f'действия: {len(codes)} решений, {sum(len(c["phases"]) for c in codes.values())} фаз, {len(sfx)} звуков, {len(beds)} фонов, {len(music)} музыкальных записей')
    kept = None
    if accepted is not None:
        T = json.loads((accepted / 'voice_preview.json').read_text('utf-8'))['lines']
        bad = [x['id'] for x in T if x['id'] not in voice or voice[x['id']]['audio_sha'] != x['audio_sha'] or sha((accepted / x['audio']).read_bytes()) != x['audio_sha']]
        kept = {'lines': len(T), 'sounds': len({x['audio_sha'] for x in T}), 'other': bad}
        say(f'выбранные раньше: {len(T)} реплик, {kept["sounds"]} записей, другой звук у {len(bad)}' + (f': {bad[:8]}' if bad else ''))
    version = 'a22-' + sha(raw)[:8]
    return {'schema': soundpack.SCHEMA, 'id': version, 'campaign': CAMPAIGN, 'edition': edition, 'locale': V['locale'], 'rate': RATE, 'sums_sha256': sha(raw),
            'files': files, 'voice': voice, 'sfx': sfx, 'beds': beds, 'music': music, 'codes': codes, 'rules': S['rules'], 'duck': M['duck'], 'output': M['output'],
            'fades': {'rule': M['rule']}, 'accepted': kept}


def patient(do, what: str) -> None:
    """Does it as soon as nobody holds the file any more; after ``PATIENCE`` seconds it is a refusal and no broken half."""
    end = time.monotonic() + PATIENCE
    while True:
        try:
            return do()
        except PermissionError as e:
            if time.monotonic() >= end:
                raise Refused(f'{what}: файлы держит другая программа ({e.strerror or e}). Закройте игру, подождите минуту и повторите команду') from e
            time.sleep(STEP)


def write(p: Path, d: dict) -> bytes:
    b = (json.dumps(d, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    t = p.with_name(p.name + f'.{os.getpid()}')
    with open(t, 'wb') as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())
    try:
        patient(lambda: os.replace(t, p), f'не записывается {p.name}')
    except Refused:
        t.unlink(missing_ok=True)
        raise
    return b


def own(root: Path) -> Path:
    root = root.resolve()
    if root == ROOT or ROOT in root.parents or root in ROOT.parents:
        raise Refused(f'звук лежит отдельно от кода: {root} не подходит')
    return root


def install(src: Source, root: Path, accepted: Path | None) -> str:
    root = own(root)
    d = look(src, accepted)
    if d['accepted'] and d['accepted']['other']:
        raise Refused('среди выбранных раньше есть другой звук: ничего не включено')
    root.mkdir(parents=True, exist_ok=True)
    home = root / 'packs' / d['id']
    if home.exists() and not soundpack.problems(home):
        print(f'версия {d["id"]} уже стоит и цела')
    else:
        need = sum(f['bytes'] for f in d['files'].values())
        if shutil.disk_usage(root).free - need < FLOOR:
            raise Refused(f'на диске останется меньше {FLOOR // 2**30} ГБ')
        part = root / 'packs' / f'.{d["id"]}.{os.getpid()}'
        (part / 'files').mkdir(parents=True)
        try:
            put = lambda f: (part / 'files' / f'{f["sha"]}.wav').write_bytes(src.read(f.pop('from')))  # noqa: E731
            with ThreadPoolExecutor(1 if src.zip else 12) as pool:
                list(pool.map(put, d['files'].values()))
            write(part / 'pack.json', d)
            if bad := soundpack.problems(part):
                raise Refused(f'запись на диск не сошлась: {bad[:3]}')
            if home.exists():                  # a damaged copy of this very version is laid aside, not repaired in place
                patient(lambda: home.rename(root / 'packs' / f'{d["id"]}.damaged-{int(time.time())}'), 'повреждённая копия не убирается')
            patient(lambda: part.rename(home), 'версия не ставится на место')
        finally:
            if part.exists():
                shutil.rmtree(part, ignore_errors=True)
    was = soundpack.pointer(root)
    if not was or was['pack'] != d['id']:
        switch(root, d['id'], was['pack'] if was else None, [x for x in (was or {}).get('withdrawn') or [] if x != d['id']])
    print(f'включена версия {d["id"]}' + (f', прежняя {was["pack"]} осталась на месте' if was and was['pack'] and was['pack'] != d['id'] else ''))
    return d['id']


def switch(root: Path, now: str | None, before: str | None, back: list[str]) -> None:
    write(root / 'active.json', {'schema': soundpack.POINTER, 'pack': now, 'sha256': sha((root / 'packs' / now / 'pack.json').read_bytes()) if now else None,
                                 'before': before, 'withdrawn': back})


def rollback(root: Path) -> None:
    root = own(root)
    was = soundpack.pointer(root)
    if not was or not was['pack']:
        raise Refused('здесь нет включённой версии')
    b, back = was.get('before'), sorted({*(was.get('withdrawn') or []), was['pack']})
    if b is None:                              # there was nothing before it: the game sounds as it did without sets, the version stays on the disk
        switch(root, None, None, back)
        print(f'версия {was["pack"]} снята, прежней не было: игра звучит как до комплекта. Перезапустите игру.')
        return
    if bad := soundpack.problems(root / 'packs' / b):
        raise Refused(f'прежняя версия {b} повреждена ({bad[0]}), включённая остаётся')
    switch(root, b, None, [x for x in back if x != b])
    print(f'снова включена версия {b}, версия {was["pack"]} снята. Перезапустите игру.')


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('what', choices=('install', 'rollback', 'status', 'check'))
    a.add_argument('source', nargs='?', type=Path)
    a.add_argument('--root', type=Path)
    a.add_argument('--accepted', type=Path)
    n = a.parse_args()
    if n.what in ('install', 'check') and n.source is None or n.what != 'check' and n.root is None:
        a.error('нужны поставка и папка звука')
    try:
        if n.what == 'check':
            look(Source(n.source), n.accepted)
        elif n.what == 'install':
            install(Source(n.source), n.root, n.accepted)
        elif n.what == 'rollback':
            rollback(n.root)
        else:
            was = soundpack.pointer(n.root)
            for p in sorted((n.root / 'packs').glob('*')) if (n.root / 'packs').is_dir() else ():
                bad = soundpack.problems(p)
                print(('* ' if was and was['pack'] == p.name else '  ') + p.name, 'цела' if not bad else f'повреждена: {bad[:2]}')
            if not was or not was['pack']:
                print('ни одна версия не включена')
    except Refused as e:
        print(f'ОТКАЗ: {e}. Включённая версия не тронута.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    raise SystemExit(main())
