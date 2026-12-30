"""0.3.3 — rules the game states and did not keep (docs/BALANCE.md; found by the hunt for broken combinations).

1. a gas trap refused the very step that set it off: a corridor with it was closed for good;
2. an effect of one turn received in the hero's own turn ended with that turn (the berserk elixir, the stun of a rune);
   one that came from an event «after every turn» acted once too often;
3. the declared risk of a thrown or read item was never rolled;
4. «double one always fails» did not hold for the saves the system rolls itself;
5. a quest reward with one part that cannot run was lost whole, the key of the next door included;
6. «visit» naming a scene was counted by the game and refused at publication;
7. one odd starting kit answered the lobby of the whole campaign with an internal error;
8. nobody could place the free point of a class (tests/play/test_lobby.py);
9. the card of a hero in the lobby and the change of a weapon showed the damage without the hero's strength;
10. a trap written «for oneself» sprang and touched nobody.
"""

from __future__ import annotations

import json

import pytest

from app.game.engine import build_catalog, hero_preview, item_options
from app.game.validate import validate_campaign
from app.game.views import hero_view
from app.game.world_ops import SUPPORTED_TARGETS
from app.play import lobby

from .sandbox_033 import (Game, core_defs, duel, hero, issues, map_of, open_field, publish, sandbox, stats, story)

D = core_defs()
GAS = ("world_object.trap.gas_crude", "world_object.trap.gas_fine")
KEY = "world_object.key.treasury"
PLAIN = stats(STR=2, DEX=2, INT=2, END=2, PER=1, LUCK=1)
TOUGH = stats(STR=3, DEX=2, INT=1, END=3, LUCK=1)


# ------------------------------------------------------------------ 1. the gas trap

def gas_corridor(trap: str):
    return publish(*story(["#######", ".......", "#######"], (0, 1), (6, 1),
                          [{"id": "gas", "ref": trap, "cell": {"x": 3, "y": 1}, "hidden": True}]))


@pytest.mark.parametrize("trap", GAS)
def test_the_step_onto_a_gas_trap_is_not_refused(trap):
    g = Game(gas_corridor(trap), [hero("a", "warrior", PLAIN)], dice=[], mode="solo")
    g.rng.push(1, 2, 1, 2)                                       # not noticed, not saved
    g.move("a", 3, 1)
    assert g.ch("a").pos.cell() == (3, 1) and g.ch("a").debuffs, "the gas did nothing"


@pytest.mark.parametrize("trap", GAS)
def test_a_lone_hero_always_gets_through_the_corridor(trap):
    v, stuck = gas_corridor(trap), []
    for seed in range(12):
        g = Game(v, [hero("a", "warrior", PLAIN)], seed=seed, mode="solo")
        for _ in range(20):
            x = g.ch("a").pos.x
            if x >= 4:
                break
            for step in (6, 5, 4, 3, 2, 1):
                if x + step <= 6 and g.try_({"type": "move", "hero": "a", "x": x + step, "y": 1}).ok:
                    break
            if g.pt.turn.active == "a":
                g.end("a")
        if g.ch("a").pos.x < 4:
            stuck.append(seed)
    assert not stuck, f"stuck in front of the trap: seeds {stuck}"


def test_every_effect_of_the_library_has_a_target_the_engine_knows():
    bad = set()

    def look(o, where):
        if isinstance(o, dict):
            if o.get("op") in ("damage", "heal", "apply_effect", "remove_effect") and o.get("target") not in SUPPORTED_TARGETS:
                bad.add(where)
            for x in o.values():
                look(x, where)
        elif isinstance(o, list):
            for x in o:
                look(x, where)
    for k, d in D.items():
        look(d, k)
    assert not bad


def test_a_campaign_that_keeps_the_old_trap_is_playable_and_its_author_is_told():
    old = json.loads(json.dumps(D[GAS[0]]))
    old.update(id="world_object.trap.my_gas", name="Мой газ", trap=[{**old["trap"][0], "target": "area"}])
    parts = story(["#######", ".......", "#######"], (0, 1), (6, 1),
                  [{"id": "gas", "ref": old["id"], "cell": {"x": 3, "y": 1}, "hidden": True}], extra=[old])
    assert "op_target_unsupported" in issues(*parts, level="warning")
    g = Game(publish(*parts), [hero("a", "warrior", PLAIN)], dice=[], mode="solo")
    g.rng.push(1, 2, 1, 2)
    g.move("a", 3, 1)
    assert g.ch("a").pos.cell() == (3, 1) and g.logged("world_refused", origin="gas")


@pytest.mark.parametrize("op", [{"op": "damage", "amount": 3, "target": "self"},
                                {"op": "apply_effect", "effect": "effect.poison.weak", "target": "self"}])
def test_a_trap_written_for_oneself_reaches_whoever_stepped_on_it(op):
    """The Workshop offers this target first, and a trap has no «self» but the one who set it off (0.3.3, W30)."""
    own = {**json.loads(json.dumps(D[GAS[0]])), "id": "world_object.trap.my_thorns", "name": "Шипы", "trap": [op], "trap_save": None}
    parts = story(["#######", ".......", "#######"], (0, 1), (6, 1),
                  [{"id": "thorns", "ref": own["id"], "cell": {"x": 3, "y": 1}, "hidden": True}], extra=[own])
    g = Game(publish(*parts), [hero("a", "warrior", PLAIN)], dice=[], mode="solo")
    before = g.ch("a").hp
    g.rng.push(1, 2)                                             # not noticed
    g.move("a", 3, 1)
    assert g.logged("trap_triggered", object="thorns")
    assert g.ch("a").hp == before - 3 if op["op"] == "damage" else g.ch("a").debuffs


def test_the_spores_event_can_happen():
    ev = "event.negative.spores_forest"
    v = sandbox(open_field(12, 8), entry=(1, 1), event_pool={"id": "p", "events": [ev], "frequency": "round"}, tags=["forest"])
    g = Game(v, [hero("a", "warrior", PLAIN)], dice=[], mode="solo")
    g.end("a", 1, 6, 6, 1, 2, 1, 2)                              # the event is drawn, the save fails
    assert g.logged("event", event=ev), [e.data for e in g.logged("world_refused")]


# ------------------------------------------------------------------ 2. how long an effect lasts

def test_the_berserk_elixir_strengthens_the_next_blow():
    plain = duel(hero("a", template="berserker.raging"), foe_at=(2, 1))
    plain.attack("a", "s1.foe", 5, 5)
    want = plain.logged("damage", target="s1.foe")[-1].data["amount"] + 3
    g = duel(hero("a", template="berserker.raging"), foe_at=(2, 1))
    g.use("a", "consumable.elixir.berserk", None, 5, 4)          # the check is passed, the turn is over
    g.pass_foes()
    g.attack("a", "s1.foe", 5, 5)
    assert g.logged("damage", target="s1.foe")[-1].data["amount"] == want


def test_the_stun_of_the_fizzing_potion_costs_a_turn():
    item = "consumable.healing_potion.fizzing"
    g = duel(hero("a", "warrior", TOUGH), placements=[{"id": "p", "ref": item, "cell": (1, 2)}])
    g.do({"type": "take_item", "hero": "a", "object": "p"})
    g.ch("a").hp -= 1                                            # B5.3: the whole are not let near the risk without a use
    g.use("a", item, None, 1, 2)                                 # the risk check fails
    assert g.logged("debuff_applied", target="a"), "the risk never landed"
    g.rng.push(1, 2)
    g.pass_foes()
    assert g.logged("check", kind="stun_exit", actor="a"), "the stunned hero simply goes on"


@pytest.mark.parametrize("trap, sign", [("world_object.trap.thunder_rune_crude", "stun"),
                                        ("world_object.trap.net_crude", "root")])
def test_a_control_trap_holds_the_hero_next_turn(trap, sign):
    g = duel(hero("a", "warrior", TOUGH), placements=[{"id": "t", "ref": trap, "cell": (2, 1), "hidden": True}])
    g.rng.push(1, 2, 1, 2)                                       # not noticed, not saved
    g.move("a", 2, 1)
    assert sign in g.ch("a").debuffs
    g.end("a", 1, 2)
    g.pass_foes()
    if sign == "stun":
        assert g.logged("check", kind="stun_exit", actor="a"), "the rune's stun was over before it began"
    else:
        assert g.pt.turn.active == "a" and g.pt.turn.movement_left == 0, "the net held nobody"


def test_a_free_buff_still_counts_the_turn_it_is_used_in():
    """The other side: nothing gets longer that worked as written (the berserker's free «Rage»)."""
    g = duel(hero("a", template="berserker.raging"), foe_at=(2, 1))
    g.ability("a", "ability.berserker.rage")
    for _ in range(D[g.ch("a").temp_buff.ref]["effect"]["duration_turns"]):
        assert g.ch("a").temp_buff is not None
        g.end("a")
        g.pass_foes()
    assert g.ch("a").temp_buff is None


@pytest.mark.parametrize("freq", ["round", "turn"])
@pytest.mark.parametrize("ev", ["event.negative.flare_dungeon", "event.positive.hearth_village"])
def test_an_effect_of_n_turns_from_an_event_acts_n_times(ev, freq):
    eff = next(o["effect"] for o in D[ev]["ops"] if o["op"] == "apply_effect")
    v = sandbox(open_field(12, 8), entry=(1, 1), event_pool={"id": "p", "events": [ev], "frequency": freq}, tags=D[ev]["contexts"])
    g = Game(v, [hero("a", "wanderer", PLAIN)], dice=[], mode="solo")
    g.end("a", 1, 6, 6, *([1, 2] if D[ev]["save"] else []))      # the event is drawn and the save fails
    assert g.logged("event", event=ev)
    g.rng.values.clear()
    for _ in range(8):
        g.end("a", 1_000_000)                                    # no further event
        g.rng.values.clear()
    ticks = [e for e in g.logs if e.kind in ("damage", "heal") and e.data.get("cause") == eff]
    assert len(ticks) == D[eff]["effect"]["duration_turns"]


# ------------------------------------------------------------------ 3. the risk of a thrown item

RISKY = [k for k, d in D.items() if d["kind"] == "consumable" and d.get("attack") and d.get("risk_check")]


def thrower(item: str) -> Game:
    g = duel(hero("a", "warrior", stats(STR=3, DEX=1, INT=1, END=4, LUCK=1)), foe_at=(4, 1),
             placements=[{"id": "it", "ref": item, "cell": (1, 2)}])
    g.do({"type": "take_item", "hero": "a", "object": "it"})
    return g


@pytest.mark.parametrize("hit", [True, False])
@pytest.mark.parametrize("item", RISKY)
def test_the_declared_risk_of_a_thrown_item_is_real(item, hit):
    g = thrower(item)
    full = g.ch("a").hp
    g.use("a", item, "s1.foe", *((6, 5) if hit else (1, 2)), 1, 2)         # the attack, then the failed risk check
    assert g.ch("a").hp < full or g.ch("a").debuffs, D[item]["description"]


@pytest.mark.parametrize("item", RISKY)
def test_a_passed_risk_check_harms_nobody(item):
    g = thrower(item)
    full = g.ch("a").hp
    g.use("a", item, "s1.foe", 6, 5, 6, 6)
    assert g.ch("a").hp == full and not g.ch("a").debuffs and g.pt.turn.active != "a"


# ------------------------------------------------------------------ 4. double one always fails

def test_double_one_does_not_notice_a_trap():
    v = sandbox(open_field(8, 5), [{"id": "t", "ref": "world_object.trap.net_crude", "cell": (2, 1), "hidden": True}], entry=(1, 1))
    g = Game(v, [hero("a", template="ranger.pathfinder")], dice=[], mode="solo")
    g.rng.push(1, 1, 6, 6)
    g.move("a", 2, 1)
    seen = g.logged("trap_detect")[-1].data
    assert seen["faces"] == [1, 1] and seen["total"] >= seen["target"] and seen["success"] is False


def test_double_one_does_not_escape_a_trap():
    v = sandbox(open_field(8, 5), [{"id": "t", "ref": "world_object.trap.net_crude", "cell": (2, 1)}], entry=(1, 1))
    g = Game(v, [hero("a", template="scout.outrider")], dice=[], mode="solo")
    g.rng.push(1, 1)
    g.move("a", 2, 1)
    save = g.logged("trap_save")[-1].data
    assert save["faces"] == [1, 1] and save["total"] >= save["target"] and save["success"] is False


def test_double_one_does_not_save_from_an_event():
    ev = next(k for k, d in D.items() if d["kind"] == "event" and d["save"]
              and (d["save"]["stat"], d["save"]["difficulty"]) == ("endurance", "easy"))
    v = sandbox(open_field(12, 8), entry=(1, 1), event_pool={"id": "p", "events": [ev], "frequency": "round"}, tags=D[ev]["contexts"])
    g = Game(v, [hero("a", template="guardian.bulwark")], dice=[], mode="solo")
    g.end("a", 1, 6, 6, 1, 1)
    save = g.logged("event_save")[-1].data
    assert save["faces"] == [1, 1] and save["total"] >= save["target"] and save["success"] is False


def test_a_player_who_throws_real_dice_is_told_about_double_one_before_the_throw():
    v = sandbox(open_field(8, 5), [{"id": "crate", "ref": "world_object.container.crate_nailed", "cell": (2, 1)}], entry=(1, 1))
    g = Game(v, [hero("a", template="scout.outrider")], dice=[], mode="solo", dice_mode="physical")
    g.do({"type": "interact", "hero": "a", "object": "crate", "action": "force"})
    assert hero_view(g.pt, g.ctx, "a")["my_pending"]["ones_fail"] is True


# ------------------------------------------------------------------ 5. and 6. quests

NOOK = {"id": "nook", "purpose": "area", "rects": [{"x": 2, "y": 0, "w": 1, "h": 1}]}


@pytest.mark.parametrize("part", [{"op": "reveal_area", "area": "nook"},
                                  {"op": "spawn_encounter", "encounter": "encounter.skeleton.ritual"}],
                         ids=["an area of the scene the party has left", "more helpers than the room holds"])
def test_a_part_that_cannot_run_does_not_take_the_reward_with_it(part):
    quest = {"id": "q.lever", "version": 1, "name": "Рычаг", "kind": "quest", "activation": "initial", "optional": False,
             "objective": {"type": "interact", "target": "world_object.mechanism.lever_blue"},
             "rewards": [{"op": "give_item", "item": KEY}, part]}
    first = map_of("map.first", open_field(6, 3), (0, 1), (5, 1), [NOOK])
    v = publish(*story(["....#....", "....#....", ".........", "....#....", "....#...."], (0, 2), (8, 2),
                       [{"id": "door", "ref": "world_object.door.treasury", "cell": {"x": 4, "y": 2}},
                        {"id": "lever", "ref": "world_object.mechanism.lever_blue", "cell": {"x": 1, "y": 1}}],
                       extra=[quest], quests=[{"quest": "q.lever"}], first=first))
    g = Game(v, [hero("a", template="warrior.veteran")], seed=3, mode="solo")
    g.walk("a", (5, 1))
    g.do({"type": "travel", "hero": "a", "transition": "go"})
    g.pass_pauses()
    act = next(i["action"] for i in v.defs["world_object.mechanism.lever_blue"]["interactions"] if not i["check"])
    g.do({"type": "interact", "hero": "a", "object": "lever", "action": act})
    assert g.pt.quests["q.lever"]["status"] == "done"
    assert KEY in g.ch("a").inventory, [e.data for e in g.logged("world_refused")]


def test_a_quest_to_reach_a_scene_can_be_published_and_done():
    quest = {"id": "q.hall", "version": 1, "name": "Дойти до зала", "kind": "quest", "activation": "initial",
             "optional": False, "objective": {"type": "visit", "area": "room"}, "rewards": [{"op": "give_item", "item": KEY}]}
    parts = story(open_field(6, 3), (0, 1), (5, 1), extra=[quest], quests=[{"quest": "q.hall"}],
                  first=map_of("map.first", open_field(6, 3), (0, 1), (5, 1)))
    assert issues(*parts) == []
    g = Game(publish(*parts), [hero("a", template="warrior.veteran")], seed=3, mode="solo")
    g.walk("a", (5, 1))
    g.do({"type": "travel", "hero": "a", "transition": "go"})
    g.pass_pauses()
    assert g.pt.quests["q.hall"]["status"] == "done" and KEY in g.ch("a").inventory


# ------------------------------------------------------------------ 7. a kit the hero cannot wear

SWORD2, SHIELD, CHAIN = "weapon.greatsword.base", "gear.heater.base", "gear.chain.base"
KITS = {        # like, items, listed as worn, what stays in the bag and is reported
    "shield_in_the_bag": ("warrior.veteran", [SWORD2, CHAIN, SHIELD], [SWORD2, CHAIN], []),
    "both_listed_as_worn": ("warrior.veteran", [SWORD2, SHIELD], [SWORD2, SHIELD], [SHIELD]),
    "weapon_of_another_class": ("mage.cryomancer", ["weapon.sword.base", "gear.robe.base"],
                                ["weapon.sword.base", "gear.robe.base"], ["weapon.sword.base"]),
}


def odd_kit(name: str) -> dict:
    like, items, worn, _ = KITS[name]
    return {**json.loads(json.dumps(D[f"hero_template.{like}"])), "id": f"hero_template.probe.{name}",
            "name": "Герой мастерской", "items": items, "equipped": worn}


@pytest.mark.parametrize("name", KITS)
def test_an_odd_kit_neither_closes_the_lobby_nor_refuses_the_start(name):
    v = sandbox(open_field(5, 3), extra_defs=[odd_kit(name)])
    offered = {t["id"] for t in lobby.allowed_templates(json.loads(v.model_dump_json()))}
    assert f"hero_template.probe.{name}" in offered and len(offered) > 1
    h = Game(v, [hero("a", template=f"probe.{name}")]).ch("a")
    assert h.equipped["weapon"] == (None if name == "weapon_of_another_class" else SWORD2)
    assert not (h.equipped.get("shield") and h.equipped.get("weapon") == SWORD2)
    assert sorted(h.inventory) == sorted(KITS[name][1]) or \
        sorted([*h.inventory, *[x for x in h.equipped.values() if x]]) == sorted(KITS[name][1])      # nothing lost
    said = [i for i in validate_campaign(v.campaign, v.maps, build_catalog(v)) if i.code == "hero_kit_unwearable"]
    assert len(said) == len(KITS[name][3]), said                 # a spare shield is a legal kit: nothing to say


def test_a_class_with_an_odd_kit_starts_too():
    c = json.loads(json.dumps(D["class.class.warrior"]))
    c.update(id="class.class.landsknecht", name="Ландскнехт", starting_items=[SWORD2, SHIELD])
    g = Game(sandbox(open_field(5, 3), extra_defs=[c]), [hero("a", "landsknecht", stats(STR=4, END=4, INT=1, LUCK=1))])
    assert g.ch("a").equipped["weapon"] == SWORD2 and SHIELD in g.ch("a").inventory


VETERAN = D["hero_template.warrior.veteran"]
TITAN = "hero_template.probe.titan"


def with_titan(points: dict | None = None, classes=(), templates=()):
    v = sandbox(open_field(5, 3), extra_defs=[{**VETERAN, "id": TITAN, "name": "Титан", "base_stats": points or VETERAN["base_stats"]}])
    c = json.loads(v.campaign.model_dump_json())
    c["party"].update(allowed_classes=list(classes), hero_templates=list(templates))
    return v.model_copy(update={"campaign": type(v.campaign).model_validate(c)})


def told(v) -> tuple[bool, set[tuple[str, str | None]]]:
    """(does the lobby offer the hero, what the check of the campaign says about it)"""
    offered = TITAN in {t["id"] for t in lobby.allowed_templates(json.loads(v.model_dump_json()))}
    return offered, {(i.code, i.ref) for i in validate_campaign(v.campaign, v.maps, build_catalog(v))
                     if i.code in ("hero_points_illegal", "hero_class_not_allowed")}


@pytest.mark.parametrize("points", [stats(STR=4, END=4, DEX=2, INT=1, LUCK=1), stats(STR=5, END=3, INT=1, LUCK=1),
                                    stats(STR=4, END=4, DEX=2)], ids=["twelve points", "a five", "below the class penalty"])
def test_an_author_hears_that_the_lobby_leaves_the_hero_out(points):
    assert told(with_titan(points, templates=[TITAN])) == (False, {("hero_points_illegal", TITAN)})
    assert told(with_titan(points)) == (False, {("hero_points_illegal", TITAN)})               # «every hero of the library»


def test_an_author_hears_that_the_class_of_a_hero_is_not_allowed():
    v = with_titan(classes=["class.class.mage"], templates=[TITAN, "hero_template.mage.cryomancer"])
    assert told(v) == (False, {("hero_class_not_allowed", TITAN)})


def test_nothing_is_said_about_a_hero_the_lobby_offers():
    for v in (with_titan(), with_titan({**VETERAN["base_stats"], "strength": 2}), with_titan(templates=[TITAN])):
        assert told(v) == (True, set())


# ------------------------------------------------------------------ 9. the damage a card promises

READY = sorted(k.removeprefix("hero_template.") for k, d in D.items() if d["kind"] == "hero_template" and "recommended" in d["tags"])


@pytest.mark.parametrize("name", READY)
def test_the_lobby_promises_the_damage_the_hero_deals(name):
    g = duel(hero("a", template=name), foe_at=(2, 1))
    promised = hero_preview(g.ctx, f"hero_template.{name}")["damage"]
    g.attack("a", "s1.foe", 6, 5)
    assert g.logged("damage", target="s1.foe")[-1].data["amount"] == promised


def test_a_change_of_weapon_shows_the_real_difference():
    """From a sword to a sling the strong hero also loses the bonus of the strength."""
    g = duel(hero("a", "wanderer", stats(STR=4, END=3, PER=3)), foe_at=(2, 1),
             placements=[{"id": "sling", "ref": "weapon.sling.base", "cell": (1, 2)},
                         {"id": "sword", "ref": "weapon.sword.base", "cell": (0, 1)}])
    g.do({"type": "take_item", "hero": "a", "object": "sling"})
    g.do({"type": "take_item", "hero": "a", "object": "sword"})
    if g.ch("a").equipped.get("weapon") != "weapon.sword.base":
        g.do({"type": "equip", "hero": "a", "item": "weapon.sword.base"})
    entry = next(e for e in item_options(g.pt, g.ctx, "a")["carried"] if e["item"] == "weapon.sling.base")
    change = next(a for a in entry["actions"] if a["type"] == "equip")["changes"]["damage"]
    sword, sling = D["weapon.sword.base"]["attack"]["damage"], D["weapon.sling.base"]["attack"]["damage"]
    assert change == sling - (sword + g.eff("a")["strength"] // 2)
