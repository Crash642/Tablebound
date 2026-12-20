"""Audit F07 changes the shipped campaigns (authorised revive places): a store that published the earlier content gets a
NEW version, the published one stays byte-identical and a lenient playthrough pinned to it keeps playing from its save."""

from __future__ import annotations

import json
import shutil

from app.game.builtin_campaigns import install_builtin, load_builtin
from app.game.engine import build_context
from app.game.state import Playthrough
from app.game.views import public_view
from app.game.world import CampaignVersion
from app.game.world_systems import install_all
from app.store.campaigns import Campaigns
from app.store.content_upgrade import upgrade_builtin_content
from app.store.db import open_store

from game.campaign_driver import SYSTEM, Driver, template_hero  # tests/game (on sys.path like game.factory)


def _pre_f07_copy(root, cid):
    """The campaign folder as the build before F07 shipped it: no revive_place triggers, no revive texts."""
    shutil.copytree(load_builtin(cid).path, root / cid)
    p = root / cid / "campaign.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for s in d["scenes"]:
        s["triggers"] = [t for t in s.get("triggers", []) if t["id"] != "revive_place"]
    d["texts"] = {k: v for k, v in d["texts"].items() if not k.endswith(".revive")}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def test_pre_f07_publication_stays_pinned_and_the_upgrade_adds_a_version(tmp_path):
    old = tmp_path / "old"
    _pre_f07_copy(old, "witches")
    store = open_store(tmp_path / "data")
    rep = install_builtin(store, ids=["witches"], root=old)["campaigns"]["witches"]
    assert rep["published"]["version"] == 1, rep
    camps = Campaigns(store)
    v1 = camps.get_version("witches", 1)
    assert not [t for s in v1["campaign"]["scenes"] for t in s.get("triggers", []) if t["id"] == "revive_place"]

    # a lenient party starts on version 1 and saves
    d = Driver(CampaignVersion.model_validate(v1),
               [template_hero("a", "hero_template.warrior.veteran"), template_hero("b", "hero_template.healer.field_medic")],
               death_mode="lenient")
    saved = d.pt.model_dump_json()

    up = upgrade_builtin_content(store, ids=["witches"])
    assert up["changed"] and up["campaigns"]["witches"]["published"]["version"] == 2, up
    v2 = camps.get_version("witches", 2)
    places = sorted(s["id"] for s in v2["campaign"]["scenes"] for t in s.get("triggers", []) if t["id"] == "revive_place")
    assert places == ["forest", "yard"]
    assert camps.get_version("witches", 1) == v1                       # the published version is immutable

    # the save pinned to version 1 loads and keeps playing on version 1
    pt = Playthrough.model_validate_json(saved)
    ctx = build_context(CampaignVersion.model_validate(v1), SYSTEM, installers=[install_all])
    view = public_view(pt, ctx)
    assert [h["revive"]["reason"] for h in view["heroes"]] == ["alive", "alive"]
    d.pt, d.ctx = pt, ctx                                               # continue the restored game on version 1
    d.act("b", {"type": "end_turn", "hero": "b"})
    assert d.pt.campaign_version == 1 and d.pt.turn.round >= 1 and not d.over
