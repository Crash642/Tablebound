"""P0 of the first evening with 0.4.0: on a computer that had an earlier Seventh Spoon the whole voice-over was gone.

The upgrade writes a changed entry of the library as version 2 and gives a new one «(новая)» when an old entry holds its
name. Both are book-keeping, but they got into the hash of the published edition; the finished sound asks for the edition
it was made for, so on such a computer it stood aside, the card said «0 of 1331» and the lobby chose the text by itself.
A new data folder never shows it: there every entry is version 1.
"""

from __future__ import annotations

import copy
import json
import shutil
from types import SimpleNamespace

import pytest

from app.game import proven, publish, soundpack, stage, validate
from app.game.builtin_campaigns import CAMPAIGNS_DIR, install_builtin, load_builtin, publish_builtin
from app.store.campaigns import Campaigns
from app.store.content_upgrade import record_fresh_install, upgrade_builtin_content
from app.store.db import open_store
from app.store.library import Library

CID, TALK, ENCOUNTER = "witches_spoon", "sp.dlg.c1.fed", "sp.enc.black1"


@pytest.fixture(scope="module")
def shipped() -> dict:
    return json.loads(publish_builtin(load_builtin(CID)).model_dump_json())


@pytest.fixture(scope="module")
def upgraded(tmp_path_factory):
    """A store with an earlier Spoon (other words in a talk, a fight of today's name under another id), started by this build."""
    tmp = tmp_path_factory.mktemp("earlier")
    old = tmp / "campaigns"
    shutil.copytree(CAMPAIGNS_DIR / CID, old / CID, ignore=shutil.ignore_patterns("media"))
    f = old / CID / "defs.json"
    raw = json.loads(f.read_text(encoding="utf-8"))
    by = {d["id"]: d for d in raw["definitions"]}
    by[TALK]["nodes"][0]["text"] = "Так он говорил прежде."
    raw["definitions"].append(dict(copy.deepcopy(by[ENCOUNTER]), id="sp.enc.earlier"))
    by[ENCOUNTER]["name"] = "Схватка · прежнее имя"
    f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    store = open_store(tmp / "data", seed=False)
    Library(store).seed_core()
    was = install_builtin(store, ids=[CID], root=old)["campaigns"][CID]
    assert was["published"]["version"] == 1, was
    record_fresh_install(store, campaigns_dir=old)
    asked, real = [], validate._reachability
    with pytest.MonkeyPatch.context() as m:
        m.setattr(validate, "_reachability", lambda *a, **k: asked.append(1) or real(*a, **k))
        rep = upgrade_builtin_content(store, ids=[CID])["campaigns"][CID]
    assert rep["published"]["version"] == 2 and rep["defs_upgraded"] and rep["renamed"] == [ENCOUNTER], rep
    c = Campaigns(store)
    yield SimpleNamespace(v1=c.get_version(CID, 1), v2=c.get_version(CID, 2), searched=len(asked))
    store.engine.dispose()


def test_the_edition_after_an_upgrade_is_told_as_the_shipped_one(upgraded, shipped):
    v = upgraded.v2
    assert v["defs"][TALK]["version"] == 2 and v["defs"][ENCOUNTER]["name"].endswith("(новая)")      # the book-keeping is there …
    assert v["content_hash"] != shipped["content_hash"]
    assert publish.story_hash(v) == publish.story_hash(shipped)                                      # … and the story is the same
    assert publish.story_hash(upgraded.v1) != publish.story_hash(shipped)


def test_the_finished_sound_goes_with_it(upgraded, shipped):
    s = SimpleNamespace(campaign=CID, edition=shipped["content_hash"])
    assert stage.sound_of(shipped, s) is s
    assert stage.sound_of(upgraded.v2, s) is s
    assert stage.sound_of(upgraded.v1, s) is None                # a game begun with the earlier edition stays with its text
    assert stage.sound_of(upgraded.v2, SimpleNamespace(campaign="shadow_kingdom", edition=s.edition)) is None
    assert stage.sound_of(upgraded.v2, SimpleNamespace(campaign=CID, edition="f" * 64)) is None


@pytest.mark.parametrize("change", ["a word", "a rule", "a map", "a flag"])
def test_whatever_belongs_to_the_story_makes_another_edition(shipped, change):
    v = copy.deepcopy(shipped)
    v["content_hash"] = change
    if change == "a word":
        v["defs"][TALK]["nodes"][0]["text"] += "!"
    elif change == "a rule":
        v["seed"] += 1
    elif change == "a map":
        next(iter(v["maps"].values()))["blocked"] = []
    else:
        v["campaign"]["scenes"][0]["triggers"] = []
    assert stage.sound_of(v, SimpleNamespace(campaign=CID, edition=shipped["content_hash"])) is None


def test_the_finished_check_answers_for_it_too(upgraded, shipped):
    """The search through the whole story ran anew on such a computer: the first start took a minute."""
    assert upgraded.searched == 0
    assert upgraded.v2["issues"] == shipped["issues"] and shipped["issues"]


def test_the_shipped_file_names_the_story_of_every_campaign(shipped):
    held = json.loads(proven.FILE.read_text(encoding="utf-8"))["campaigns"][CID]
    assert held["story"] == publish.story_hash(shipped)
