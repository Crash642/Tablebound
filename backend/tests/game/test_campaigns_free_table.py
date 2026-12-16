"""«Придорожный тракт» (V8): a free-table set — two open maps, thematic groups of allowed encounters and
finds, local event pools, no mandatory story and no ending."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import catalog_for, load_builtin, publish_builtin, validate_builtin
from app.game.fill import GroupRequest, fill_campaign
from app.game.validate import validate_campaign

from .campaign_driver import Driver, template_hero


@pytest.fixture(scope="module")
def ft():
    return load_builtin("free_table_roadside")


def test_shape_of_a_free_table_set(ft):
    c = ft.campaign
    assert c.kind == "free_table" and not c.quests
    assert not [s for s in c.scenes if s.role == "terminal" or s.outcome]
    assert len([s for s in c.scenes if ft.maps[f"{s.map_id}@{s.map_version}"].grid]) == 2
    assert all(s.event_pool for s in c.scenes)
    defs = {d["id"]: d for d in ft.defs}
    assert defs["ft.group.encounters"]["purpose"] == "encounter" and "roadside" in defs["ft.group.encounters"]["sets"]
    assert c.sets == ["roadside"]


def test_validates_and_publishes_deterministically(ft):
    issues = validate_builtin(ft)
    assert not [i for i in issues if i.level in ("error", "warning")]
    a, b = publish_builtin(ft), publish_builtin(ft)
    assert a.content_hash == b.content_hash
    assert all(s.event_pool.events for s in a.campaign.scenes)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_table_draws_from_the_thematic_groups(ft, seed):
    cat = catalog_for([ft])
    reqs = [GroupRequest("clearing", "ft.group.encounters", 1, "glade"), GroupRequest("inn", "ft.group.rewards", 1, "yard")]
    res = fill_campaign(ft.campaign, ft.maps, cat, seed=seed, requests=reqs)
    new = [(s.id, p) for s in res.campaign.scenes for p in s.placements if p.id.startswith("gen-")]
    allowed_enc = set(cat.group_members("ft.group.encounters"))
    allowed_rew = set(cat.group_members("ft.group.rewards"))
    assert [p.ref in allowed_enc for sid, p in new if sid == "clearing"] == [True]
    assert [p.ref in allowed_rew for sid, p in new if sid == "inn"] == [True]
    assert not [i for i in validate_campaign(res.campaign, ft.maps, cat) if i.level == "error"]
    again = fill_campaign(ft.campaign, ft.maps, cat, seed=seed, requests=reqs)
    assert again.campaign.model_dump() == res.campaign.model_dump()


def test_play_wanders_without_an_ending(ft):
    v = publish_builtin(ft)
    d = Driver(v, [template_hero("a", "hero_template.warrior.veteran"), template_hero("b", "hero_template.healer.field_medic")],
               mode="no_gm", seed=1)
    d.travel("a", "trail", (20, 1))
    assert d.pt.scene == "clearing"
    d.travel("a", "trail", (1, 1))
    assert d.pt.scene == "inn" and d.pt.outcome is None
