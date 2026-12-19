"""The balance auto-players (tools/balance/agent.py; audit GPT-01/02, C-ENG-06/09, rework §9).

* memory of tried cells is per scene (GPT-01) — in the legacy explorer and in the new agents;
* the campaign driver's distance field sees the NPCs that ``legal_moves`` sees (no false «unreachable»);
* the player-observable agent decides from the hero view only: an author-hidden enemy and one under the fog are
  neither targeted nor walked around before the table sees them; the omniscient debug agent does see them and its
  runs are labelled apart;
* healing goes by effect, an ally is healed, and a potion is used by the hero who carries it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.game.builtin_campaigns import load_builtin, publish_builtin  # noqa: E402
from tools.balance.agent import OBSERVABLE, OMNISCIENT, PartyAgent, Unfinished  # noqa: E402
from tools.llm import playtest  # noqa: E402

from .campaign_driver import Driver, template_hero  # noqa: E402
from .factory import eff, hero, make_version  # noqa: E402

VET = "hero_template.warrior.veteran"

# hero enters at (1, 2); a goblin in plain sight, an author-hidden ambusher next to the way, one far behind the wall
PLACE = [
    {"id": "seen", "ref": "en.statue", "cell": {"x": 3, "y": 2}},
    {"id": "ambush", "ref": "en.goblin", "cell": {"x": 2, "y": 4}, "hidden": True},
    {"id": "far", "ref": "en.goblin", "cell": {"x": 9, "y": 5}},
]


def _hurt(a: PartyAgent, hid: str, hp: int) -> None:
    """Test setup only (the agents never do this): the situation «this hero is hurt» on a fresh state copy."""
    pt = a.d.pt.model_copy(deep=True)
    pt.characters[hid].hp = hp
    a.d.pt = pt
    a._vkey = -1


def _agent(knowledge: str, heroes=None, place=PLACE, extra=None) -> PartyAgent:
    v = make_version(place, extra_defs=extra)
    return PartyAgent(v, [], heroes=heroes or [hero("ann")], knowledge=knowledge, seed=3)


# ---------------------------------------------------------------------------------------------- GPT-01
def test_legacy_explorer_tried_cells_are_scoped_by_scene():
    e = playtest.Explorer(publish_builtin(load_builtin("witches")), VET, seed=1)
    moves = e._explore_moves()
    assert moves, "the first scene has unexplored floor"
    cell = moves[0][2][0]
    e.tried_cells.add(("some_other_scene", cell))          # the same (x, y) on another map
    assert e._explore_moves() and e._explore_moves()[0][2][0] == cell
    e.tried_cells.add((e.d.pt.scene, cell))
    assert all(m[2][0] != cell for m in e._explore_moves())


def test_agent_frontier_memory_is_scoped_by_scene():
    a = PartyAgent(publish_builtin(load_builtin("witches")), [VET], seed=1)
    v = a.view("h1")
    first = a._frontier("h1", v)
    assert first is not None
    a.tried_cells.add(("some_other_scene", first[1]))
    assert a._frontier("h1", v)[1] == first[1]
    a.tried_cells.add((a._scene(), first[1]))
    assert a._frontier("h1", v) is None or a._frontier("h1", v)[1] != first[1]


# ---------------------------------------------------------------------------------------------- driver field
def test_driver_distance_field_keeps_npcs_and_drops_heroes():
    d = Driver(publish_builtin(load_builtin("witches")), [template_hero("a", VET), template_hero("b", VET)],
               mode="no_gm", seed=1)
    sp = d._space()
    heroes = {d.hero(h).pos.cell() for h in d.pt.heroes}
    npcs = {c.pos.cell() for c in d.pt.characters.values()
            if c.side == "npc" and c.alive and c.pos.scene == d.pt.scene and not c.hidden
            and d.pt.scenes[d.pt.scene].explored[c.pos.y][c.pos.x] == "1"}
    assert npcs, "the fair starts with someone in sight"
    assert npcs <= sp.occupied
    assert not heroes & sp.occupied


# ---------------------------------------------------------------------------------------------- GPT-02 / C-ENG-06
def test_observable_view_has_no_hidden_or_fogged_enemy_the_omniscient_one_has():
    obs, omni = _agent(OBSERVABLE), _agent(OMNISCIENT)
    assert {e["id"] for e in obs.view("ann")["enemies"]} == {"s1.seen"}
    assert {e["id"] for e in omni.view("ann")["enemies"]} == {"s1.seen", "s1.ambush", "s1.far"}
    # the map the observable agent walks on: unexplored cells unknown (the wall at x=6 is not known yet), the
    # hidden ambusher's cell free; the omniscient one knows both
    sp_obs, sp_omni = obs.space(obs.view("ann"), me="ann"), omni.space(omni.view("ann"), me="ann")
    assert (2, 4) not in sp_obs.occupied and (2, 4) in sp_omni.occupied
    assert sp_obs.static_free((6, 4)) and not sp_omni.static_free((6, 4))


def test_observable_agent_never_targets_or_hunts_an_unseen_enemy():
    a = _agent(OBSERVABLE)
    sent: list[dict] = []
    real = a.d.try_

    def spy(cmd):
        sent.append(dict(cmd))
        return real(cmd)
    a.d.try_ = spy
    known: set[str] = set()
    for _ in range(40):
        if a.d.over:
            break
        known |= {e["id"] for e in a.view("ann")["enemies"]}
        before = len(sent)
        try:
            a.combat_turn("ann") if a.view("ann")["combat"] else a.explore_turn("ann")
        except Unfinished:                     # a one-room test map runs out of things to do
            break
        a.end_turn("ann")
        a.d.settle()
        for cmd in sent[before:]:
            if cmd.get("target", "").startswith("s1."):
                assert cmd["target"] in known, cmd
        assert all(t in known for t in a.watch[-1][1]) if a.watch else True
        # nothing the hero has not seen is in its hunting memory
        assert {eid for (_, eid) in a.last_seen} <= known
    assert any(c["type"] in ("attack", "use_ability") and c.get("target") == "s1.seen" for c in sent)


# ---------------------------------------------------------------------------------------------- C-ENG-09
HEAL_DEFS = [
    eff("fx.mend", "mend", "buff", "instant", 1, 0, heal=4),
    {"id": "ab.mend", "kind": "ability", "name": "Mend", "target": "ally", "range": 3,
     "ops": [{"op": "apply_effect", "effect": "fx.mend", "target": "ally"}], "cooldown_turns": 1},
    {"id": "cls.medic", "kind": "class", "name": "Medic", "abilities": ["ab.mend"], "starting_items": ["wpn.sword"]},
]


def test_a_healer_heals_a_hurt_ally_with_an_effect_based_ability():
    a = _agent(OBSERVABLE, heroes=[hero("ann", cls="cls.medic"), hero("bob")], place=[], extra=HEAL_DEFS)
    _hurt(a, "bob", 3)
    assert a.view("ann")["turn"]["active"] == "ann"
    assert a.heal_step("ann", combat=False)
    assert a.d.hero("bob").hp > 3
    assert a.notes.decisions["heal_ally"] == 1


def test_a_hurt_hero_drinks_its_own_potion_but_not_at_full_health():
    potion_class = {"id": "cls.carrier", "kind": "class", "name": "Carrier", "starting_items": ["wpn.sword", "pot.heal"]}
    a = _agent(OBSERVABLE, heroes=[hero("ann", cls="cls.carrier")], place=[], extra=[potion_class])
    assert "pot.heal" in a.d.hero("ann").inventory
    assert not a.heal_step("ann", combat=False)                     # full health: the potion is kept
    _hurt(a, "ann", 4)
    assert a.heal_step("ann", combat=False)
    assert "pot.heal" not in a.d.hero("ann").inventory and a.d.hero("ann").hp > 4


def test_report_keeps_the_two_agents_apart():
    from tools.balance.matrix import report
    hero_row = {"template": VET, "class": "c", "alive": True, "hp": 1, "max_hp": 1, "damage_dealt": 0,
                "damage_taken": 0, "heal_given": 0, "heal_self": 0, "kills": 0, "attacks": 0, "attack_hits": 0,
                "checks": 0, "checks_passed": 0, "abilities": 0, "consumables": {}, "died_scene": None,
                "died_round": None, "spectator_rounds": 0, "spectator_turns": 0}
    run = {"campaign": "witches", "kind": "solo", "party": [VET], "seed": 1, "outcome": "victory",
           "unfinished": None, "detail": None, "all_alive": True, "heroes": {"h1": hero_row}, "last_scene": "x",
           "scenes": ["x"], "rounds": 1, "hero_turns": 1, "commands": 1, "meaningful_decisions": 0,
           "map_revisits": 0, "world_actions_with_change": 0, "world_actions_without_change": 0, "decisions": {}}
    meta = {"git_sha": "0" * 40, "git_dirty_files": [], "content_and_engine_hash": "h", "budget_hero_turns": 1,
            "seeds": {"solo": [1], "pair": [], "trio": []}, "runs": 2, "wall_seconds": 1, "workers": 1,
            "knowledge": ["observable", "omniscient"], "campaigns": ["witches"], "heroes": [VET], "trios": []}
    md = report({"meta": meta, "runs": [run | {"knowledge": "observable"},
                                        run | {"knowledge": "omniscient", "outcome": "defeat"}]})
    obs, omni = md.split("## Агент «всевидящий»")[0], md.split("## Агент «всевидящий»")[1]
    assert "| Ведьмы | solo | 1 | 1 | 1 (100%)" in obs
    assert "| Ведьмы | solo | 1 | 1 | 0 (0%)" in omni.split("## Сравнение")[0]


# ---------------------------------------------------------------------------------------------- shipped campaigns
@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_observable_party_plays_a_shipped_campaign_to_an_end(cid):
    """Story-path passability for the observable agent: a party of three finishes the campaign (a win or a loss),
    it is never left stuck; every hero acts on its own turns (nobody's turn is passed for it)."""
    a = PartyAgent(publish_builtin(load_builtin(cid)), [VET, "hero_template.healer.field_medic",
                                                        "hero_template.guardian.bulwark"], seed=1101)
    r = a.play(3000)
    assert r["unfinished"] is None, (r, a.notes.steps[-15:])
    assert r["outcome"] in ("victory", "defeat")
    acted = {e.data.get("hero") or e.data.get("user") or e.data.get("attacker") for e in a.d.logs
             if e.kind in ("moved", "ability", "attack")}
    assert {"h1", "h2", "h3"} <= acted
