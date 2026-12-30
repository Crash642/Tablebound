"""G05–G08: effective stats, buff slot, debuff canonical policy, periodic ticks, stun / control."""

from app.game import effects as fx
from app.game.engine import apply, new_playthrough

from .factory import hero, kinds, make_ctx, make_version, ok, rejected, start_game, tx_of

BOULDER = {"id": "obj.boulder", "kind": "world_object", "name": "Boulder", "subtype": "obstacle",
           "states": ["default", "moved"],
           "interactions": [{"action": "force", "from_states": ["default"], "to_state": "moved",
                             "condition": {"stat_at_least": {"strength": 5}}}]}


def with_effect(pt, ctx, cid, ref, source=None):
    tx = tx_of(pt, ctx)
    landed = fx.apply_effect(tx, tx.pt.characters[cid], ref, source)
    return tx.pt, landed, tx.logs


# ---------------------------------------------------------------- G05

def test_g05_effective_stats_sum_and_clamp():
    pt, ctx = start_game(make_version(), [hero("ann")])
    ann = pt.characters["ann"]
    eff = fx.effective_stats(ctx, ann)
    assert eff["strength"] == 3 and eff["dexterity"] == 2          # base 2 + fighter +1
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].base_stats["strength"] = 4
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.might")
    assert fx.effective_stats(ctx, pt.characters["ann"])["strength"] == ctx.ruleset.stats.effective_max  # 4+1+2 clamped
    # derived values come from the ruleset formulas
    assert fx.movement(ctx, ann) == ctx.ruleset.eval(ctx.ruleset.derived.movement, eff)
    assert fx.defense(ctx, ann) == ctx.ruleset.eval(ctx.ruleset.derived.defense, eff) + 1   # passive 'tough'


def test_g05_hero_creation_validated_against_ruleset():
    ctx = make_ctx(make_version())
    pt = new_playthrough(ctx, "p", "solo", seed=1)
    over = hero("ann", base_stats={"strength": 4, "dexterity": 4, "intellect": 4, "endurance": 0,
                                   "perception": 0, "luck": 0})
    assert apply(pt, {"type": "start", "heroes": [over]}, ctx).rejection.code == "invalid_hero"
    bad = hero("ann", base_stats={"strength": 5, "dexterity": 0, "intellect": 0, "endurance": 0,
                                  "perception": 0, "luck": 0})
    assert apply(pt, {"type": "start", "heroes": [bad]}, ctx).rejection.code == "invalid_hero"
    missing = hero("ann", base_stats={"strength": 1})
    assert apply(pt, {"type": "start", "heroes": [missing]}, ctx).rejection.code == "invalid_hero"
    assert apply(pt, {"type": "start", "heroes": [hero("ann", cls="cls.nope")]}, ctx).rejection.code == "bad_reference"
    v = make_version(party={"allowed_classes": ["cls.rogue"]})
    ctx2 = make_ctx(v)
    pt2 = new_playthrough(ctx2, "p", "solo", seed=1)
    assert apply(pt2, {"type": "start", "heroes": [hero("ann")]}, ctx2).rejection.code == "class_not_allowed"
    v = make_version(party={"class_limits": {"cls.fighter": 1}})
    ctx3 = make_ctx(v)
    pt3 = new_playthrough(ctx3, "p", "solo", seed=1)
    assert apply(pt3, {"type": "start", "heroes": [hero("a"), hero("b")]}, ctx3).rejection.code == "class_limit"


def test_g05_threshold_condition_is_simple_no_roll():
    v = make_version([{"id": "rock", "ref": "obj.boulder", "cell": {"x": 2, "y": 2}}], extra_defs=[BOULDER])
    pt, ctx = start_game(v, [hero("ann")])
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "rock", "action": "force"}, "condition_unmet")
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("pot.might")
    pt, _ = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.might"})
    pt, out = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "rock", "action": "force"})
    assert "check" not in kinds(out) and pt.turn.active == "ann"
    assert pt.scenes["s1"].objects["rock"].state == "moved"


# ---------------------------------------------------------------- G06

def test_g06_single_temp_buff_weaker_new_replaces_and_old_never_returns():
    pt, ctx = start_game(make_version(), [hero("ann")])
    ann0 = pt.characters["ann"]
    assert ann0.temp_buff is None and ann0.permanent_effects == ["fx.tough"]    # passive: no buff slot
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory += ["pot.might", "pot.swift", "pot.heal"]
    pt.characters["ann"].hp -= 1                              # B5.3: a thing that only heals is not taken by the whole
    pt, _ = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.might"})
    assert pt.characters["ann"].temp_buff.canonical == "might"
    assert fx.effective_stats(ctx, pt.characters["ann"])["strength"] == 5
    pt, out = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.swift"})   # weaker, other type
    buff = pt.characters["ann"].temp_buff
    assert buff.canonical == "swift" and fx.effective_stats(ctx, pt.characters["ann"])["strength"] == 3
    assert next(e for e in out.logs if e.kind == "buff_applied").data["replaced"] == "fx.might"
    pt, _ = ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.heal"})    # instant: slot untouched
    assert pt.characters["ann"].temp_buff.canonical == "swift"
    for _ in range(3):
        pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.characters["ann"].temp_buff is None                                   # might does not come back
    assert pt.characters["ann"].permanent_effects == ["fx.tough"]


def test_g06_same_buff_reapplied_is_one_instance():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.might")
    pt.characters["ann"].temp_buff.remaining = 1
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.might")
    assert pt.characters["ann"].temp_buff.remaining == 3
    assert fx.effective_stats(ctx, pt.characters["ann"])["strength"] == 5


def test_g06_ability_buff_uses_slot_and_cooldown():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt, _ = ok(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.rally"})
    assert pt.characters["ann"].temp_buff.canonical == "regen" and pt.turn.active == "ann"
    rejected(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.rally"}, "cooldown")
    rejected(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.tough"}, "passive")
    for _ in range(2):      # cooldown_turns=2: blocked during the next two own turns
        pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
        rejected(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.rally"}, "cooldown")
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = ok(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.rally"})


# ---------------------------------------------------------------- G07

def test_g07_different_debuffs_coexist_same_canonical_never_stacks():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt, ok1, _ = with_effect(pt, ctx, "ann", "fx.poison")
    pt, ok2, _ = with_effect(pt, ctx, "ann", "fx.toxin")
    pt, ok3, _ = with_effect(pt, ctx, "ann", "fx.slow")
    assert ok1 and ok2 and ok3
    assert sorted(pt.characters["ann"].debuffs) == ["poison", "slow", "toxin"]
    pt, landed, logs = with_effect(pt, ctx, "ann", "fx.poison")
    assert not landed and logs[-1].kind == "status_kept"        # equal potency, not longer -> kept
    assert len(pt.characters["ann"].debuffs) == 3


def test_g07_weaker_never_removes_or_shortens_stronger_renamed_does_not_bypass():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.poison")              # potency 2, 3 turns
    # a differently named definition of the same canonical type, weaker but longer
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_weak_long")
    d = pt.characters["ann"].debuffs["poison"]
    assert not landed and d.ref == "fx.poison" and d.remaining == 3
    # equal potency with longer duration replaces
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_equal_long")
    assert landed and pt.characters["ann"].debuffs["poison"].remaining == 5
    # stronger but short replaces (potency first)
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_strong")
    d = pt.characters["ann"].debuffs["poison"]
    assert landed and d.ref == "fx.poison_strong" and d.remaining == 1
    # and the weaker long one cannot shorten/replace it either
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_equal_long")
    assert not landed and pt.characters["ann"].debuffs["poison"].ref == "fx.poison_strong"


def test_g07_periodic_ticks_at_start_of_own_turn_and_rejections_never_tick():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")])
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.poison")
    hp = pt.characters["ann"].hp
    rejected(pt, ctx, {"type": "end_turn", "hero": "bob"}, "not_your_turn")
    assert pt.characters["ann"].hp == hp
    dur = pt.characters["ann"].debuffs["poison"].remaining
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})          # ann's turn ends: no tick, and (C-ENG-04)
    assert pt.characters["ann"].hp == hp and pt.characters["ann"].debuffs["poison"].remaining == dur   # not counted
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "bob"})          # ann's turn starts: tick once
    assert pt.characters["ann"].hp == hp - 1
    assert [e.data["cause"] for e in out.logs if e.kind == "damage"] == ["fx.poison"]
    for _ in range(dur - 1):
        for h in ("ann", "bob"):
            pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": h})
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    # C-ENG-04: an effect of N turns taken in the owner's own turn ticks exactly N times, then ends
    assert "poison" not in pt.characters["ann"].debuffs and pt.characters["ann"].hp == hp - dur


def test_c_eng_04_effect_taken_in_another_turn_also_ticks_its_full_duration():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")])
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})            # now it is bob's turn
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.poison")
    hp, dur = pt.characters["ann"].hp, pt.characters["ann"].debuffs["poison"].remaining
    assert not pt.characters["ann"].debuffs["poison"].fresh
    for _ in range(dur):
        for h in ("bob", "ann"):
            pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": h})
    assert "poison" not in pt.characters["ann"].debuffs and pt.characters["ann"].hp == hp - dur


def test_g07_gear_resist_blocks_canonical():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("gear.amulet")
    pt, _ = ok(pt, ctx, {"type": "equip", "hero": "ann", "item": "gear.amulet"})
    pt, landed, logs = with_effect(pt, ctx, "ann", "fx.poison")
    assert not landed and logs[-1].data["reason"] == "gear"


# ---------------------------------------------------------------- G08

def stunned_bob(dice_mode="digital"):
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")], dice_mode=dice_mode)
    pt, _, _ = with_effect(pt, ctx, "bob", "fx.stun", source="ann")
    return pt, ctx


def test_g08_stun_exit_success_removes_and_spends_turn():
    pt, ctx = stunned_bob()
    ctx.rng.push(6, 6)
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    k = kinds(out)
    exit_check = next(e for e in out.logs if e.kind == "check")
    assert exit_check.data["kind"] == "stun_exit" and exit_check.data["success"]
    assert "stun" not in pt.characters["bob"].debuffs
    assert [e.data["character"] for e in out.logs if e.kind == "turn_ended"] == ["ann", "bob"]
    assert pt.turn.active == "ann" and pt.turn.round == 2 and k.count("turn_started") == 2
    assert pt.characters["bob"].control_immunity == 1
    pt2, landed, logs = with_effect(pt, ctx, "bob", "fx.stun")
    assert not landed and logs[-1].data["reason"] == "control_immunity"


def test_g08_stun_exit_failure_spends_turn_and_cap_prevents_infinite_lock():
    pt, ctx = stunned_bob()
    lost = 0
    for _ in range(6):
        ctx.rng.push(1, 1)
        pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
        if any(e.kind == "check" and e.data["kind"] == "stun_exit" for e in out.logs):
            lost += 1
        if pt.turn.active == "bob":
            break
    assert lost == ctx.ruleset.statuses.max_control_turns
    assert pt.turn.active == "bob" and "stun" not in pt.characters["bob"].debuffs


def test_g08_control_duration_is_capped():
    pt, ctx = start_game(make_version(), [hero("ann")])
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.stun_long")
    assert pt.characters["ann"].debuffs["stun"].remaining == ctx.ruleset.statuses.max_control_turns


def test_g08_physical_stun_exit_is_a_pending_check_for_that_hero():
    pt, ctx = stunned_bob(dice_mode="physical")
    pt, out = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "bob" and pt.pending.kind == "stun_exit"
    rejected(pt, ctx, {"type": "end_turn", "hero": "bob"}, "check_pending")
    pt, out = ok(pt, ctx, {"type": "roll", "hero": "bob", "check_id": pt.pending.id, "faces": [1, 2]})
    assert "stun" in pt.characters["bob"].debuffs and pt.turn.active == "ann"
    assert kinds(out).count("turn_ended") == 1


def test_g08_root_allows_other_actions():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")])
    pt, _, _ = with_effect(pt, ctx, "bob", "fx.root")
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.turn.active == "bob" and pt.turn.movement_left == 0
    rejected(pt, ctx, {"type": "move", "hero": "bob", "x": 2, "y": 1}, "no_movement")
    pt, _ = ok(pt, ctx, {"type": "use_ability", "hero": "bob", "ability": "ab.rally"})
    assert pt.turn.active == "bob"


def test_g08_enemy_stun_from_attack_and_enemy_exit_is_digital():
    v = make_version([{"id": "g", "ref": "en.stunner", "cell": {"x": 2, "y": 2}}])
    pt, ctx = start_game(v, [hero("ann", cls="cls.rogue")])
    ctx.rng.push(6, 6)          # bash hits: stun lands on the enemy, the hero's turn ends
    pt, out = ok(pt, ctx, {"type": "use_ability", "hero": "ann", "ability": "ab.bash", "target": "s1.g"})
    checks = [e for e in out.logs if e.kind == "check"]
    assert checks[0].data["kind"] == "attack" and checks[0].data["success"]
    assert checks[1].data["kind"] == "stun_exit" and checks[1].data["actor"] == "s1.g"   # enemy turn: exit check
    assert pt.turn.active == "ann"


def test_g08_active_control_is_never_refreshed_by_a_second_source():
    pt, ctx = stunned_bob()
    pt.characters["bob"].debuffs["stun"].remaining = 1
    pt, landed, logs = with_effect(pt, ctx, "bob", "fx.stun_long", source="x")
    assert not landed and logs[-1].data["reason"] == "already_controlled"
    assert pt.characters["bob"].debuffs["stun"].remaining == 1
    pt, landed, _ = with_effect(pt, ctx, "bob", "fx.root")
    assert not landed and "root" not in pt.characters["bob"].debuffs


def test_g07_total_harm_policy_selected_by_ruleset():
    from app.game.rules import BUILTIN
    rs = BUILTIN.model_copy(update={"statuses": BUILTIN.statuses.model_copy(update={"debuff_replace": "total_harm"})})
    pt, ctx = start_game(make_version(), [hero("ann")], ruleset=rs)
    pt, _, _ = with_effect(pt, ctx, "ann", "fx.poison")               # 2 x 3 = 6
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_weak_long")  # 1 x 6 = 6: not greater -> kept
    assert not landed and pt.characters["ann"].debuffs["poison"].ref == "fx.poison"
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_strong")    # 4 x 1 = 4 < 6: weaker in total -> kept
    assert not landed
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_equal_long")  # 2 x 5 = 10 > 6 -> replaces
    assert landed and pt.characters["ann"].debuffs["poison"].remaining == 5
    pt.characters["ann"].debuffs["poison"].remaining = 1                # 2 x 1 = 2 left
    pt, landed, _ = with_effect(pt, ctx, "ann", "fx.poison_weak_long")  # 6 > 2 -> replaces
    assert landed and pt.characters["ann"].debuffs["poison"].ref == "fx.poison_weak_long"


def test_weapon_movement_counterweight_and_spell_damage_bonus():
    from app.game.rules import BUILTIN, Linear
    heavy = {"id": "wpn.maul", "kind": "weapon", "name": "Maul", "category": "melee", "two_handed": True,
             "movement_mod": -1, "attack": {"name": "maul", "stat": "strength", "range": 1, "damage": 4}}
    mage = {"id": "cls.mage", "kind": "class", "name": "Mage", "weapon_categories": ["magic"],
            "starting_items": ["wpn.staff"]}
    rs = BUILTIN.model_copy(update={"derived": BUILTIN.derived.model_copy(
        update={"spell_damage_bonus": Linear(base=0, per={"intellect": 1}, min=0, max=5)})})
    v = make_version([{"id": "g", "ref": "en.statue", "cell": {"x": 3, "y": 2}}], extra_defs=[heavy, mage])
    pt, ctx = start_game(v, [hero("ann"), hero("mia", cls="cls.mage")], ruleset=rs)
    base = fx.movement(ctx, pt.characters["ann"])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("wpn.maul")
    pt, _ = ok(pt, ctx, {"type": "equip", "hero": "ann", "item": "wpn.maul"})
    assert fx.movement(ctx, pt.characters["ann"]) == base - 1
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    hp = pt.characters["s1.g"].hp
    ctx.rng.push(5, 5)
    pt, out = ok(pt, ctx, {"type": "attack", "hero": "mia", "target": "s1.g"})   # staff 2 + intellect 2
    assert hp - pt.characters["s1.g"].hp == 4
