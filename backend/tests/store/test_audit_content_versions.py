"""Audit F02/F03 content changes on an EXISTING store: the corrected «Ведьмы» (hand-overs take the item, one
resolution per playthrough) arrive as a NEW published version; a save pinned to the earlier version keeps exactly
its version and goes on playing; new games take the new one."""

from __future__ import annotations

import json
import shutil

from app.game.builtin_campaigns import install_builtin, load_builtin
from app.game.state import Playthrough
from app.game.world import CampaignVersion
from app.store.campaigns import Campaigns
from app.store.content_upgrade import record_fresh_install, upgrade_builtin_content
from app.store.db import open_store

from game.campaign_driver import Driver, template_hero  # tests/game (on sys.path like game.factory)

VET = "hero_template.warrior.veteran"


def _strip(x):
    """The adc84fe form of the content: no remove_item, no flag_absent exclusions, one loaf on the cart."""
    if isinstance(x, dict):
        if isinstance(x.get("ops"), list):
            x["ops"] = [op for op in x["ops"] if op.get("op") != "remove_item"
                        and not (op.get("op") == "set_flag" and op.get("flag") == "sk_king_confronted")]
        cond = x.get("condition")
        if isinstance(cond, dict) and cond.get("flag_absent") in ("wt_oath_broken", "wt_domovoi_friend",
                                                                 "wt_leshy_friend", "wt_leshy_path"):
            cond.pop("flag_absent")
        for v in x.values():
            _strip(v)
    elif isinstance(x, list):
        for v in x:
            _strip(v)


def _old_root(tmp_path):
    root = tmp_path / "old_campaigns"
    shutil.copytree(load_builtin("witches").path, root / "witches")
    p = root / "witches" / "defs.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    _strip(data)
    cart = next(d for d in data["definitions"] if d["id"] == "wt.obj.melon_cart")
    cart["interactions"][0]["ops"][0]["count"] = 1
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return root


def _feed(v: dict) -> list[dict]:
    dom = v["defs"]["wt.dlg.domovoi"]
    return next(o for n in dom["nodes"] for o in n["options"] if o["id"] == "feed_bread")["ops"]


def test_corrected_witches_is_a_new_version_and_a_pinned_save_keeps_playing(tmp_path):
    old = _old_root(tmp_path)
    store = open_store(tmp_path / "data", seed=True)
    rep = install_builtin(store, ids=["witches"], root=old)["campaigns"]["witches"]
    assert rep["published"]["version"] == 1, rep
    record_fresh_install(store, campaigns_dir=old)
    camps = Campaigns(store)
    v1 = camps.get_version("witches", 1)
    assert not [op for op in _feed(v1) if op["op"] == "remove_item"]

    # a game on version 1 is played a little and saved
    d = Driver(CampaignVersion.model_validate(v1), [template_hero("a", VET)])
    d.settle()
    d.do({"type": "end_turn", "hero": "a"})
    saved = d.pt.model_dump_json()

    up = upgrade_builtin_content(store, ids=["witches"])
    w = up["campaigns"]["witches"]
    assert "error" not in w and w["published"]["version"] == 2, w
    v2 = camps.get_version("witches", 2)
    assert {"op": "remove_item", "item": "consumable.food.bread", "count": 1, "from": "actor"} in _feed(v2)
    assert camps.get_version("witches", 1) == v1                       # published versions are immutable

    # the pinned save resumes on ITS version and plays on
    d1 = Driver(CampaignVersion.model_validate(v1), [template_hero("a", VET)])
    d1.pt = Playthrough.model_validate_json(saved)
    d1.settle()
    d1.do({"type": "end_turn", "hero": "a"})
    assert d1.pt.campaign_id == "witches" and d1.pt.started
    # a new game takes the corrected version
    d2 = Driver(CampaignVersion.model_validate(v2), [template_hero("a", VET)])
    assert d2.pt.started
