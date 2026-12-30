"""The list of the lines for whoever records them, and what changed since the last one.

    python tools/scene/witches_voices.py lines OUT.json [--src <campaign folder>] [--rev <commit>]
    python tools/scene/witches_voices.py diff OLD.json NEW.json [OUT.json]

Of every line: its name (``id``), the exact words a player reads, who says them (``role``, stable: ``roles.json``), the
language, whether it may be said aloud in the room (``scope``: open | personal — one hero alone understands it | text — left as text
on purpose), where the words stand in the files, and the edition. ``closed_talk``: a player may hold this talk in private,
then it reaches no shared screen and is not said aloud. ``spoken``: the words without the name before them.
The words are data for the recording; marks of stress never come back into them."""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.game import builtin_campaigns, stage, voices  # noqa: E402

SCHEMA = 'tablebound.voice_lines/1'
TOGETHER = {'sp.dlg.c6.girl', 'sp.dlg.c1.table', 'sp.dlg.c3.door', 'sp.dlg.c8.pool', 'sp.dlg.c8.knot'}   # as in dialogue.py: never private
SAME = ('text_sha256', 'role', 'locale', 'scope')


def source(ref: str, text_id: str | None) -> dict:
    """Where the words themselves stand."""
    if text_id:
        return {'file': 'campaign.json', 'path': f'texts["{text_id}"]', 'text_id': text_id}
    did, _, node = ref[2:].partition('#')
    return {'file': 'defs.json', 'path': f'definitions[id="{did}"].nodes[id="{node}"].{"aside.text" if ref[0] == "a" else "text"}'}


def collect(folder: Path, rev: str) -> dict:
    v = stage.read_edition(folder); p = stage.read_pack(v['campaign']['id'], ROOT / 'tools/scene/stage' / v['campaign']['id'], folder)
    if p is None or p.roles is None:
        raise SystemExit('roles.json: not there or not readable')
    have = {a['id'] for a in json.loads((folder / 'media/asset_manifest.json').read_text('utf8'))['assets']}
    hash_ = builtin_campaigns.publish_builtin(builtin_campaigns.load_builtin(folder.name, folder.parent)).content_hash
    out = []
    for key, x in stage.lines(v).items():
        if not x.text.strip():
            continue
        name = x.speaker or voices.prefix(x.text); said = x.text if x.speaker or not name else x.text[len(name) + 3:]
        did = x.ref[2:].partition('#')[0] if x.ref[0] in 'dao' else None
        d = v['defs'].get(did) or {}
        out.append({'id': x.ref, 'key': key, 'text': x.text, 'text_sha256': stage.sha(x.text), 'spoken': said, 'role': stage.role_of(p, x), 'name': name or 'Рассказчик',
                    'locale': p.roles.locale, 'scope': voices.scope_of(x.ref, p.text_only),
                    'closed_talk': bool(did) and x.ref[0] != 'a' and did not in TOGETHER and not any(n.get('party') for n in d.get('nodes') or ()),
                    'source': source(x.ref, x.text_id), 'recording': stage.voice_of(p, x, have)[1]})
    return {'schema': SCHEMA, 'campaign': v['campaign']['id'], 'locale': p.roles.locale, 'source_revision': rev, 'edition': hash_, 'lines': out,
            'roles': {r: sorted(n for n, i in p.roles.names.items() if i == r) for r in sorted(set(p.roles.names.values()))}}


def diff(a: dict, b: dict) -> dict:
    old, new = ({x['id']: x for x in d['lines']} for d in (a, b))
    out = {'schema': 'tablebound.voice_lines_diff/1', 'campaign': b['campaign'], 'from': {k: a[k] for k in ('source_revision', 'edition')}, 'to': {k: b[k] for k in ('source_revision', 'edition')},
           'added': [new[i] for i in new if i not in old], 'removed': [old[i] for i in old if i not in new],
           'changed': [{'id': i, 'fields': f, 'was': {k: old[i][k] for k in ('text', *f)}, 'now': new[i]} for i in new if i in old and (f := [k for k in SAME if old[i][k] != new[i][k]])]}
    return out | {'same': len(set(old) & set(new)) - len(out['changed']), 'note': 'Запись к строке из changed и removed больше не подходит. Совпадение слов с другой строкой не переносит запись.'}


def main() -> int:
    a = argparse.ArgumentParser(); a.add_argument('what', choices=('lines', 'diff')); a.add_argument('files', nargs='+', type=Path)
    a.add_argument('--src', type=Path, default=builtin_campaigns.CAMPAIGNS_DIR / 'witches_spoon'); a.add_argument('--rev'); n = a.parse_args()
    write = lambda p, d: p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', 'utf8', newline='\n')  # noqa: E731
    if n.what == 'lines':
        rev = n.rev or subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        d = collect(n.src, rev); write(n.files[0], d); c = collections.Counter(x['scope'] for x in d['lines'])
        print(len(d['lines']), 'строк,', len(d['roles']), 'ролей,', dict(c), 'редакция', d['edition'][:12])
    else:
        d = diff(*(json.loads(p.read_text('utf8')) for p in n.files[:2]))
        if len(n.files) > 2:
            write(n.files[2], d)
        print('новых', len(d['added']), 'убрано', len(d['removed']), 'изменено', len(d['changed']), 'прежних', d['same'])
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
