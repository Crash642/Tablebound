"""Developer CLI for the content library (night slice; no UI per A1.7 deferral).

    python -m app.library.cli --data <data dir> make-fixtures <out dir>
    python -m app.library.cli --data <data dir> import <pack dir>
    python -m app.library.cli --data <data dir> list
    python -m app.library.cli --data <data dir> search [--category map] [--context fantasy.kingdom.village] [--tags a,b]
    python -m app.library.cli --data <data dir> remove <pack id> <version>

`--data` is required on purpose: the CLI never guesses the user's working data directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _lib(data: Path):
    from app.library import importer, registry
    from app.storage.db import make_sessionmaker

    lib = registry.Library(make_sessionmaker(data), data)  # migrates (with backup) like the app does
    registry.set_current(lib)
    importer.recover(lib)
    return lib


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.library.cli")
    ap.add_argument("--data", required=True, type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("make-fixtures")
    f.add_argument("out", type=Path)
    i = sub.add_parser("import")
    i.add_argument("src", type=Path)
    sub.add_parser("list")
    s = sub.add_parser("search")
    s.add_argument("--category")
    s.add_argument("--context")
    s.add_argument("--tags", default="")
    r = sub.add_parser("remove")
    r.add_argument("pack")
    r.add_argument("version")
    a = ap.parse_args(argv)
    out = sys.stdout
    if a.cmd == "make-fixtures":
        from app.library.fixtures import WORLDS, build_pack
        for w in WORLDS:
            print(build_pack(a.out, w), file=out)
        return 0
    from app.library import importer
    lib = _lib(a.data)
    if a.cmd == "import":
        try:
            pid, ver, new = importer.import_pack(lib, a.src)
        except importer.ImportError_ as e:
            print(json.dumps({"ok": False, "problems": [p.model_dump() for p in e.problems]}, ensure_ascii=False,
                             indent=1), file=out)
            return 2
        print(json.dumps({"ok": True, "pack": pid, "version": ver, "new": new}), file=out)
        return 0
    if a.cmd == "list":
        from sqlalchemy import select
        from app.storage.db import PackRow
        with lib.sm() as db:
            for p in db.scalars(select(PackRow).order_by(PackRow.id)).all():
                print(f"{p.id}@{p.version} enabled={p.enabled} in_use={importer.uses_of(lib, p.id, p.version)}",
                      file=out)
        return 0
    if a.cmd == "search":
        tags = tuple(t for t in a.tags.split(",") if t)
        for x in lib.search(category=a.category, context=a.context, tags_any=tags):
            print(json.dumps(x.public(), ensure_ascii=False), file=out)
        return 0
    if a.cmd == "remove":
        try:
            importer.remove_pack(lib, a.pack, a.version)
        except importer.ImportError_ as e:
            print(json.dumps([p.model_dump() for p in e.problems], ensure_ascii=False), file=out)
            return 2
        print("removed", file=out)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
