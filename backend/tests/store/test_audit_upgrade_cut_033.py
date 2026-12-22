"""Audit 0.3.3 A04: the first start of a new build upgrades the built-in content in several commits and notes what it did only
at the very end. A program closed in between (the check before a publication takes seconds) took its own half-done work
for the owner's edits: the new edition of the story was never published, not even by the builds after it."""

from __future__ import annotations

import json
import shutil

import pytest
import sqlalchemy.event as sae

from app.game.builtin_campaigns import EXTRA_CORE_DIRS, EXTRA_DIRS, install_builtin
from app.store import content_upgrade as cu
from app.store.campaigns import Campaigns
from app.store.db import open_store
from app.store.library import CORE_DIR, Library

CID, CHEST = "key_and_door", "kd.chest.pantry"


class Cut(BaseException):
    """The process is gone: no handler of the program runs."""


def edit(path, fn):
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def build(tmp_path, name, source=None):
    """One build's content: the story, its cards and one card of the common library, all signed with the build's name."""
    d = tmp_path / name
    if source is None:
        shutil.copytree(next(x / CID for x in EXTRA_DIRS if (x / CID).is_dir()), d / "campaigns" / CID)
        shutil.copytree(CORE_DIR, d / "core")
        for f in EXTRA_CORE_DIRS[0].glob("*.json"):
            if f.name != "manifest.json":
                mine = d / "core" / f.name
                old = json.loads(mine.read_text(encoding="utf-8")) if mine.exists() else []
                mine.write_text(json.dumps(old + json.loads(f.read_text(encoding="utf-8")), ensure_ascii=False), encoding="utf-8")
        return d
    shutil.copytree(source, d)
    edit(d / "campaigns" / CID / "campaign.json", lambda c: c.update(description=name))
    edit(d / "campaigns" / CID / "defs.json",
         lambda f: next(x for x in f["definitions"] if x["id"] == CHEST).update(description=name))
    edit(d / "core" / "tool.json", lambda t: t[0].update(description=name, version=t[0].get("version", 1) + 1))
    return d


def upgrade(data, content, cut=None):
    store, n = open_store(data, seed=False), [0]

    def committed(_session):
        n[0] += 1
        if n[0] == cut:
            raise Cut
    sae.listen(store.sm, "after_commit", committed)
    try:
        return cu.upgrade_builtin_content(store, core_dir=content / "core", campaigns_dir=content / "campaigns", ids=[CID])
    finally:
        sae.remove(store.sm, "after_commit", committed)
        store.close()


def stored(data):
    store = open_store(data, seed=False)
    camps, lib = Campaigns(store), Library(store)
    last = camps.get_version(CID, camps.versions(CID)[-1]["version"])
    tool = json.loads((CORE_DIR / "tool.json").read_text(encoding="utf-8"))[0]["id"]
    out = [last["campaign"]["description"], last["defs"][CHEST]["description"], camps.get(CID)["campaign"]["description"],
           lib.get(CHEST)["definition"]["description"], lib.get(tool)["definition"]["description"]]
    store.close()
    return out


@pytest.mark.parametrize("cut", [1, 2, 3, 4])
def test_a_cut_upgrade_is_completed_by_the_next_start_and_the_next_build(tmp_path, cut):
    one = build(tmp_path, "one")
    two, three = build(tmp_path, "two", one), build(tmp_path, "three", tmp_path / "two")
    data = tmp_path / "data"
    store = open_store(data, seed=False)
    Library(store).seed_core(one / "core")
    install_builtin(store, root=one / "campaigns", ids=[CID])
    cu.record_fresh_install(store, one / "core", one / "campaigns")
    store.close()
    with pytest.raises(Cut):
        upgrade(data, two, cut)
    upgrade(data, two)
    assert stored(data) == ["two"] * 5
    assert upgrade(data, two)["changed"] is False
    upgrade(data, three)
    assert stored(data) == ["three"] * 5
