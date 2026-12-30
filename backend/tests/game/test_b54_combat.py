"""B5.4 §1.2: what the board reads of a fight. Every wound and every state names the deed it comes of and stands behind it; what is
lifted keeps its name in the journal; the workshop warns of a task that a whole party cannot do."""
from __future__ import annotations

import random

import pytest

from app.game import effects as fx
from app.game import engine as E
from app.game.catalog import EffectDef, Objective, OpApplyEffect, OpRemoveEffect, QuestDef
from app.game.engine import Tx
from app.game.issue_texts import RU
from app.game.state import Playthrough
from app.game.validate import validate_campaign
from game.spoon_party import Party

from .maps_factory import campaign, cat, codes, maps_of, pl, scene, terminal_room, tr, two_rooms

DEEDS = {"attack": "attacker", "ability": "user", "item_used": "hero"}


class Lots:
    """An ordinary lot with a seed of its own: hits and misses, both sides."""
    def __init__(self, seed):
        self.r = random.Random(seed)

    def draw(self, seed, cursor, lo, hi):
        return self.r.randint(lo, hi)


def fight(heroes, enc, seed):
    g = Party(len(heroes), heroes=heroes, dice=Lots(seed))
    t = Tx(g.pt, g.ctx)
    x, y = g.hero("a").pos.cell()
    E._spawn_encounter(t, g.pt.scene, t.defn(enc), (x + 2, y - 2), "trial", False)
    E._refresh_combat(t)
    g.logs = []
    g.fight(160)
    return g


@pytest.mark.parametrize("heroes, enc, seed", [
    (("vityaz", "lovchiy", "znahar"), "sp.enc.wolves2", 5), (("cossack", "kobzar", "plastun"), "sp.enc.leshy2", 8),
    (("volhv", "shield", "chumak"), "sp.enc.mara2", 13)])
def test_every_wound_and_state_of_a_fight_stands_behind_the_deed_it_names(heroes, enc, seed):
    g = fight(heroes, enc, seed)
    seen, last, missed = set(), None, 0
    for e in g.logs:
        if e.kind in DEEDS:
            last = e
        elif e.kind == "check" and not e.data.get("success"):
            missed += 1
        elif e.kind in ("damage", "debuff_applied", "buff_applied", "status_resisted", "status_kept"):
            assert "source" in e.data, e
            who = e.data["source"]
            cause = e.data.get("cause") or ""
            if who is None or cause.startswith("effect.") or e.kind == "damage" and cause not in (g.ctx.catalog.defs.keys() | {None}) and "weapon" not in cause:
                continue                     # what burns on or stands on the ground is nobody's blow now
            assert last is not None and who == last.data[DEEDS[last.kind]], (last, e)
            seen.add(e.kind)
    assert "damage" in seen and missed, "the fight has to know both a blow and a miss"


def test_a_state_says_who_has_laid_it_and_what_is_lifted_keeps_its_name():
    g = Party(2, heroes=("znahar", "volhv"))
    t = Tx(g.pt, g.ctx)
    for e in ("effect.weakness.weak", "effect.curse.weak"):
        assert fx.apply_effect(t, g.hero("b"), e, "a")
    laid = [x.data for x in t.logs if x.kind == "debuff_applied"]
    assert [d["source"] for d in laid] == ["a", "a"]
    names = {g.ctx.catalog.defs[d["effect"]].name for d in laid}
    g.logs = []
    assert g.try_({"type": "use_ability", "hero": "a", "ability": "ability.healer.lift_curse", "target": "b"}).ok
    gone = [e.data for e in g.logged("status_ended")]
    assert len(gone) == 2 and {d["effect_name"] for d in gone} == names and len(names) == 2
    assert not g.hero("b").debuffs
    # the journal tab reads the chronicle, not the live log of a page: what was lifted is there too, for the whole table, after a load as well
    kept = [c for c in Playthrough.model_validate_json(g.pt.model_dump_json()).chronicle if c["kind"] == "status_ended"]
    assert {c["data"]["effect_name"] for c in kept} == names and len(kept) == 2 and {c["audience"] for c in kept} == {"all"}


def test_a_state_that_has_run_out_is_no_news_for_the_journal():
    g = Party(2, heroes=("znahar", "volhv"))
    t = Tx(g.pt, g.ctx)
    assert fx.apply_effect(t, g.hero("b"), "effect.weakness.weak", "a")
    fx._remove(t, g.hero("b"), next(iter(g.hero("b").debuffs)), "expired")
    assert [x.data["reason"] for x in t.logs if x.kind == "status_ended"] == ["expired"]
    assert not [c for c in g.pt.chronicle if c["kind"] == "status_ended"]


def test_what_a_story_takes_off_a_hero_is_in_the_journal_too():
    g = Party(2, heroes=("znahar", "volhv"))
    t = Tx(g.pt, g.ctx)
    assert fx.apply_effect(t, g.hero("b"), "effect.weakness.weak", "a")
    fx.apply_ops(t, [OpRemoveEffect(op="remove_effect", canonical="weakness", target="self")], g.hero("b"), g.hero("b"), "trial")
    assert not g.hero("b").debuffs
    assert [c["data"]["reason"] for c in g.pt.chronicle if c["kind"] == "status_ended"] == ["removed"]


def test_the_neutral_copy_of_a_private_entry_names_no_giver():
    out = E._neutral_entry("debuff_applied", {"target": "b", "effect": "effect.curse.weak", "effect_name": "x", "source": "a", "canonical": "curse"})
    assert out is None or "source" not in out


def _effect(eid, **body):
    return EffectDef(id=eid, name=eid, kind="effect", effect={"canonical": "weakness", "polarity": "neutral", "potency": 1, **body})


def _task(item, *more):
    k = two_rooms()[1]
    m, v = two_rooms()[0], terminal_room()
    q = QuestDef(id="quest.try_it", name="Try it", kind="quest", activation="initial", optional=True, objective=Objective(type="use_item", target=item.id))
    c = cat()
    c.defs = {**c.defs, item.id: item, q.id: q, **{e.id: e for e in more}}
    camp = campaign([scene("hall", m, [pl("thing", item.id, k["q"])]), scene("vault", v, role="terminal", outcome="victory")],
                    [tr("t1", "hall", "exit", "vault", "entry", two_way=False)], quests=[{"quest": q.id}])
    return validate_campaign(camp, maps_of(m, v), c)


def test_the_workshop_warns_of_a_task_to_use_what_only_heals_or_cleanses():
    code = "quest_item_refused_when_whole"
    potion = next(d for d in cat().defs.values() if d.kind == "consumable" and d.ops and all(o.op == "heal" for o in d.ops))
    w = [i for i in _task(potion) if i.code == code]
    assert [i.level for i in w] == ["warning"] and w[0].ref == "quest.try_it" and "ранен" in RU[code]
    lift = _effect("effect.try.lift", mode="instant", duration_turns=0, cleanses=["weakness"])
    herbs = potion.model_copy(update={"id": "consumable.try.herbs", "ops": [OpApplyEffect(op="apply_effect", effect=lift.id, target="self")]})
    assert code in codes(_task(herbs, lift))
    # a thing with a lasting use is taken before it is needed, so the task can be done at any time
    strong = _effect("effect.try.strong", mode="modifier", duration_turns=3, defense_mod=1)
    other = potion.model_copy(update={"id": "consumable.try.other", "ops": [*potion.ops, OpApplyEffect(op="apply_effect", effect=strong.id, target="self")]})
    assert code not in codes(_task(other, strong))
