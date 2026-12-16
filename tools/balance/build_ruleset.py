"""Build ruleset candidate-1 from the research model and validate it against the engine model.

Run: python tools/balance/build_ruleset.py
Writes backend/app/game/data/ruleset_candidate_1.json (committed, shape = game.rules.Ruleset) and
research extras that the Ruleset model has no fields for (class table, effect potency scale,
impact formula) to .night-development/2026-12-17/research/ruleset_candidate_1_extras.json.
All values are RESEARCH CANDIDATES (status research_candidate), not approved balance.
"""

from __future__ import annotations

import json
import subprocess
import sys

from common import REPO, write_json
from dice_model import DEFAULT_SCALES
from stats_model import ARMOR, CANDIDATE_VARIANT, CLASSES, CONTEXTS, REF_ENEMIES, VARIANTS

RULESET_PATH = REPO / "backend" / "app" / "game" / "data" / "ruleset_candidate_1.json"

RULESET = {
    "id": "candidate-1",
    "version": 1,
    "status": "research_candidate",
    "dice": {"family": "2d6", "count": 2, "sides": 6},
    "difficulty": DEFAULT_SCALES["2d6"],
    "stats": {
        "base_min": 0, "base_max": 4, "budget": 10,
        "class_mod_min": -1, "class_mod_max": 2, "class_mod_sum": 1,
        "effective_min": -2, "effective_max": 8,
    },
    "derived": {
        "hp": {"base": 10, "per": {"endurance": 2}, "min": 4, "max": 40},
        "defense": {"base": 7, "per": {"dexterity": 0.25, "endurance": 0.25}, "min": 4, "max": 16},
        "movement": {"base": 4, "per": {"dexterity": 0.334}, "min": 2, "max": 7},
        "melee_damage_bonus": {"base": 0, "per": {"strength": 0.5}, "min": 0, "max": 4},
        "initiative_note": "fixed hero order, no initiative roll",
    },
    "combat": {"unarmed_damage": 1, "min_damage_on_hit": 1, "crit": "natural_max_plus2",
               "fumble": "min_roll_fail", "adjacent": "chebyshev"},
    "statuses": {"temp_buff_slots": 1, "debuff_replace": "potency_then_remaining",
                 "stun_exit_stat": "endurance", "control_immunity_turns": 1,
                 "max_control_turns": 3, "periodic_tick": "start_of_own_turn"},
    "events": {"curve": "exp", "reference_impact": 2.0, "steepness": 0.7, "p_max": 0.6,
               "p_min": 0.01, "stage2_difficulty": "normal", "default_frequency": "round",
               "exhausted_policy": "reshuffle_repeatable"},
    "capacity": {"cells_per_container": 40, "cells_per_enemy": 30, "cells_per_event_trigger": 60,
                 "cells_per_reward": 50, "entry_reserve_radius": 1, "no_grid_manual_cap": 6},
    "death": {"default_mode": "permadeath", "revive_attempts_lenient": 1,
              "revive_difficulty": "hard", "revive_hp": 4, "revive_stat": "intellect"},
    "exploration": {"sight_radius": 4},
    "notes": (
        "RESEARCH CANDIDATE from tools/balance (S1 dice, S2 stats; model-only). Check: 2d6 + modifier >= "
        "target; double-1 always fails; double-6 on a success = crit +2 damage (no auto-success). "
        "Defense = 7 + floor(DEX/4 + END/4) + gear; movement = floor(4 + DEX/3) + gear; HP = 10 + 2*END "
        "+ class hp_bonus; melee damage = weapon + floor(STR/2). Ranged attacks use perception "
        "(Attack.stat), DEX-only defense/move/locks is avoided (S2: DEX-heavy formulas give DEX 5x the "
        "marginal value of luck). Events: stage1 p1 = p_max * exp(-steepness * max(0, I - ref) / ref); "
        "p1 < p_min means the event is too extreme and must be refused (p_min is a refusal threshold, "
        "not a floor); stage2 = system 2d6 (no modifier) vs the stage2 difficulty target. Not final balance."
    ),
}

# Research extras with no field in game.rules.Ruleset (yet).
POTENCY_SCALE = {
    "unit": "1 impact unit = one standard hit (4 HP) on one hero, or one control turn of one hero",
    "potency_by_magnitude": {"minor": 1, "moderate": 2, "strong": 3, "severe": 4, "extreme": 5},
    "modifier_potency": "potency = sum(|stat_mod|) + |defense_mod| + |damage_mod| + |movement_mod|",
    "periodic_potency": "potency = damage or heal per tick (HP)",
    "control_potency": {"easy": 1, "normal": 2, "hard": 3},
    "stun_exit_difficulty_by_severity": {"light": "easy", "normal": "normal", "heavy": "hard"},
}
IMPACT_FORMULA = {
    "impact": "I = sum over effects of |hp_delta|/4 * recipients_factor + potency * duration_turns/2 * "
              "recipients_factor + spawn_threat; positive and negative parts are ADDED in absolute value "
              "(opposite strong effects are not harmless)",
    "recipients_factor": {"one": 1.0, "two": 1.6, "party": 2.0, "area": 2.0},
    "reference_impact": RULESET["events"]["reference_impact"],
    "curves_compared_in": "S5",
}


def class_table():
    out = []
    for c in CLASSES:
        out.append({
            "id": c.id, "name": c.name, "role": c.role, "stat_mods": c.mods,
            "flex_plus_one_picks": c.flex, "attack_modes": list(c.attacks), "armor": c.armor,
            "armor_defense": ARMOR[c.armor][0], "movement_penalty": ARMOR[c.armor][2],
            "shield": c.shield, "hp_bonus": c.hp_bonus, "melee_weapon_damage": c.melee_weapon,
            "ranged_weapon_damage": c.ranged_weapon + 1, "spell_damage": c.spell_power + 1,
            "abilities": list(c.abilities),
        })
    return out


def validate():
    """Validate with the engine's own Pydantic model (backend venv)."""
    py = REPO / "backend" / ".venv" / "Scripts" / "python.exe"
    code = ("import json,sys; sys.path.insert(0,'backend'); from app.game.rules import Ruleset, load;"
            "d=json.load(open(sys.argv[1],encoding='utf-8')); r=Ruleset.model_validate(d);"
            "load.cache_clear(); l=load('candidate-1'); print('valid', r.id, r.version, 'loaded', l.id)")
    res = subprocess.run([str(py), "-c", code, str(RULESET_PATH)], cwd=REPO, capture_output=True, text=True)
    print(res.stdout.strip() or res.stderr.strip())
    return res.returncode == 0


def main():
    RULESET_PATH.parent.mkdir(parents=True, exist_ok=True)
    RULESET_PATH.write_text(json.dumps(RULESET, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok = validate()
    write_json("ruleset_candidate_1_extras.json", {
        "ruleset_id": "candidate-1", "label": "RESEARCH CANDIDATE, model-only",
        "derived_variant": CANDIDATE_VARIANT, "variant_params": VARIANTS[CANDIDATE_VARIANT],
        "classes": class_table(), "effect_potency_scale": POTENCY_SCALE,
        "event_impact": IMPACT_FORMULA, "reference_enemies_standard_tier": REF_ENEMIES,
        "action_context_weights": [list(c[:4]) + [c[4] if not isinstance(c[4], tuple) else list(c[4])]
                                   for c in CONTEXTS],
        "check_stats": {"melee_attack": "strength", "ranged_attack": "perception",
                        "finesse_attack": "dexterity", "spell_attack": "intellect",
                        "lockpick": "dexterity", "disarm_trap": "dexterity", "force_door": "strength",
                        "detect_trap": "perception", "find_secret": "perception",
                        "decipher": "intellect", "persuade": "intellect", "insight": "perception",
                        "intimidate": "strength", "resist_poison": "endurance",
                        "resist_mind": "intellect", "stun_exit": "endurance", "trap_save": "luck",
                        "event_save": "luck", "lucky_find": "luck", "last_chance": "luck"},
    })
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
