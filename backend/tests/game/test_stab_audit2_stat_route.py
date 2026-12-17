"""Audit-2 P4: a campaign whose only ending lies behind a characteristic requirement that an allowed party may
not meet is refused at publication (normal and blind), not merely warned about. The requirement is decided
against the heroes the lobby accepts: a custom hero may start at the class floor (base_min + class modifier,
never below 0). Restricting the party (a class whose floor meets it) or adding another way makes it publishable."""

import pytest

from app.game.publish import PublishRefused, publish_campaign
from app.game.validate import validate_campaign
from app.game.world import Condition, PartyRules

from .maps_factory import campaign, cat, codes, maps_of, scene, terminal_room, tr, two_rooms


def _camp(need: dict[str, int], party: PartyRules | None = None, second_way: bool = False):
    m, _ = two_rooms()
    v = terminal_room()
    trs = [tr("t1", "hall", "exit", "vault", "entry", two_way=False, condition=Condition(stat_at_least=need))]
    if second_way:
        trs.append(tr("t2", "hall", "exit", "vault", "entry", two_way=False))
    c = campaign([scene("hall", m), scene("vault", v, role="terminal", outcome="victory")], trs,
                 **({"party": party} if party else {}))
    return c, maps_of(m, v)


@pytest.mark.parametrize("blind", [False, True])
def test_only_ending_behind_strength_2_is_refused(blind):
    c, maps = _camp({"strength": 2})
    iss = validate_campaign(c, maps, cat(), blind=blind)
    assert "ending_needs_party_stats" in codes(iss, "error"), [(i.level, i.code, i.message) for i in iss]
    if not blind:
        msg = next(i.message for i in iss if i.code == "ending_needs_party_stats")
        assert "strength >= 2" in msg and "strength 0" in msg
    else:
        assert all("strength" not in i.message for i in iss if i.code == "ending_needs_party_stats")
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, cat(), blind=blind)


def test_a_requirement_every_allowed_hero_meets_is_proven():
    # warden: endurance +1 -> every allowed hero starts with endurance >= 1
    c, maps = _camp({"endurance": 1}, PartyRules(allowed_classes=["class.warden"]))
    iss = validate_campaign(c, maps, cat())
    assert not ({"ending_needs_party_stats", "analysis_limit"} & codes(iss)), [(i.code, i.message) for i in iss]
    publish_campaign(c, maps, cat())


def test_the_same_requirement_without_the_party_restriction_is_refused():
    c, maps = _camp({"endurance": 1})
    assert "ending_needs_party_stats" in codes(validate_campaign(c, maps, cat()), "error")


def test_another_way_to_the_ending_keeps_the_campaign_publishable():
    c, maps = _camp({"strength": 2}, second_way=True)
    iss = validate_campaign(c, maps, cat())
    assert "ending_needs_party_stats" not in codes(iss)
    publish_campaign(c, maps, cat())


# ---------------------------------------------------------------- risky one-try checks on the only way

def _risky_key_world(with_plain_key: bool):
    """The only key to the vault door comes from a risky dialogue answer (one try per hero)."""
    from app.game.catalog import Catalog, DialogueDef, NpcDef
    from .maps_factory import pl
    dlg = DialogueDef.model_validate({"id": "dlg.keeper", "kind": "dialogue", "name": "Keeper", "universal": True,
                                      "start": "a", "nodes": [{"id": "a", "speaker": "K", "text": "Prove it", "options": [
                                          {"id": "try", "text": "try", "check": {"stat": "intellect", "difficulty": "normal"},
                                           "ops": [{"op": "give_item", "item": "key.red"}]}]}]})
    keeper = NpcDef.model_validate({"id": "npc.keeper", "kind": "npc", "name": "Keeper", "role": "villager",
                                    "dialogues": ["dlg.keeper"]})
    defs = dict(cat().defs)
    defs[dlg.id], defs[keeper.id] = dlg, keeper
    m, k = two_rooms()
    v = terminal_room()
    ps = [pl("door1", "door.red", k["d"]), pl("keeper", "npc.keeper", (1, 1))]
    if with_plain_key:
        ps.append(pl("key1", "key.red", k["k"]))
    c = campaign([scene("hall", m, ps), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(m, v), Catalog(defs=defs)


@pytest.mark.parametrize("blind", [False, True])
def test_only_way_through_a_risky_answer_is_refused(blind):
    c, maps, catalog = _risky_key_world(with_plain_key=False)
    iss = validate_campaign(c, maps, catalog, blind=blind)
    assert "ending_needs_check" in codes(iss, "error"), [(i.level, i.code, i.message) for i in iss]
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, catalog, blind=blind)


def test_a_plain_key_next_to_the_risky_answer_is_publishable():
    c, maps, catalog = _risky_key_world(with_plain_key=True)
    iss = validate_campaign(c, maps, catalog)
    assert "ending_needs_check" not in codes(iss), [(i.level, i.code, i.message) for i in iss]
