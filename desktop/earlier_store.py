"""A data folder as an earlier version leaves it, for the self-test of a build (build.ps1) and for the tests.

    python desktop/earlier_store.py <new folder>

It holds an earlier edition of the Seventh Spoon: a talk with other words, and a fight that has today's name under another id. The
build under test upgrades it at its first start: the changed entry becomes version 2, the fight is named «… (новая)», and the edition
is published with another hash than in a new folder. Everything the build brings for its own edition must still belong to it.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

CID, TALK, ENCOUNTER = "witches_spoon", "sp.dlg.c1.fed", "sp.enc.black1"


def campaigns(root: Path) -> Path:
    """The folder of the earlier campaign (without its media: they are the same)."""
    from app.game.builtin_campaigns import CAMPAIGNS_DIR

    shutil.copytree(CAMPAIGNS_DIR / CID, root / CID, ignore=shutil.ignore_patterns("media"))
    f = root / CID / "defs.json"
    raw = json.loads(f.read_text(encoding="utf-8"))
    by = {d["id"]: d for d in raw["definitions"]}
    by[TALK]["nodes"][0]["text"] = "Так он говорил прежде."
    raw["definitions"].append(dict(copy.deepcopy(by[ENCOUNTER]), id="sp.enc.earlier"))
    by[ENCOUNTER]["name"] = "Схватка · прежнее имя"
    f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return root


def make(data: Path, scratch: Path):
    from app.game.builtin_campaigns import install_builtin
    from app.store.content_upgrade import record_fresh_install
    from app.store.db import open_store
    from app.store.library import Library

    old = campaigns(scratch / "campaigns")
    store = open_store(data, seed=False)
    Library(store).seed_core()
    done = install_builtin(store, ids=[CID], root=old)["campaigns"][CID]
    if (done.get("published") or {}).get("version") != 1:
        raise SystemExit(f"the earlier edition is not published: {done}")
    record_fresh_install(store, campaigns_dir=old)
    return store


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    folder = Path(sys.argv[1]).resolve()
    if folder.exists():
        raise SystemExit(f"{folder} already exists")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        make(folder, Path(t)).engine.dispose()
    print(folder)
