"""M4 (task 2026-12-17 §5.5): abilities / effects / items repeatability and dominance; free out-of-combat
healing by waiting out cooldowns (ENGINE).

* ENGINE: for every hero class with a healing ability, a hero of the first template of that class stands
  alone on an empty scene (no enemies) with HP 2; each turn it uses the heal when the cooldown allows,
  otherwise ends the turn. Rounds / commands until full HP are counted (no consumable is used).
* STRUCTURAL: ability table (target, range, cooldown, heal incl. heal-through-effect, control), weapon /
  gear dominance inside category/slot, consumable heal per use, group/loot availability.

Run: TB_BACKEND=... TB_BALANCE_OUT=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m4_abilities.py
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, make_version, out_dir, supported  # noqa: E402

from app.game.dice import CounterRng  # noqa: E402
from app.game.engine import Actor, apply, build_context, new_playthrough  # noqa: E402
from app.game.rules import load  # noqa: E402
from app.game.testmaps import open_field  # noqa: E402

from m1_stats import expected_damage  # noqa: E402


def heal_of(a: dict, defs: dict) -> int:
    if a.get("attack"):
        return 0
    h = 0
    for o in a.get("ops", []):
        if o["op"] == "heal":
            h += o["amount"]
        elif o["op"] == "apply_effect":
            e = defs.get(o["effect"], {}).get("effect", {})
            h += e.get("heal", 0) * (e.get("duration_turns", 1) if e.get("mode") == "periodic" else 1)
    return h


def free_heal_probe(template: str, ability: str, start_hp: int = 2, max_rounds: int = 80) -> dict:
    rs = load("candidate-1")
    v = make_version(open_field(0), [])
    ctx = build_context(v, Actor("system"), rng=CounterRng(), ruleset=rs)
    pt = new_playthrough(ctx, "m4", "solo", seed=1)
    pt = apply(pt, {"type": "start", "heroes": [{"id": "h1", "name": "H", "template_id": template}]}, ctx).state
    h = pt.characters["h1"]
    h.hp = start_hp
    traj = [(pt.turn.round, h.hp)]
    uses = rejects = cmds = 0
    a = ctx.catalog.defs[ability]
    while pt.turn.round <= max_rounds and pt.characters["h1"].hp < pt.characters["h1"].max_hp:
        ch = pt.characters["h1"]
        cmd = {"type": "end_turn", "hero": "h1"}
        if ch.cooldowns.get(ability, 0) <= 0:
            cmd = {"type": "use_ability", "hero": "h1", "ability": ability}
            if a.target in ("ally", "any_character"):
                cmd["target"] = "h1"
        o = apply(pt, cmd, ctx)
        cmds += 1
        if not o.ok:
            rejects += 1
            o = apply(pt, {"type": "end_turn", "hero": "h1"}, ctx)
            cmds += 1
        elif cmd["type"] == "use_ability":
            uses += 1
        if o.state.pending is not None:   # digital mode: should not happen
            break
        pt = o.state
        if pt.characters["h1"].hp != traj[-1][1]:
            traj.append((pt.turn.round, pt.characters["h1"].hp))
    ch = pt.characters["h1"]
    return {"template": template, "ability": ability, "cooldown": a.cooldown_turns, "start_hp": start_hp,
            "max_hp": ch.max_hp, "final_hp": ch.hp, "rounds": pt.turn.round - 1, "uses": uses, "rejected": rejects,
            "commands": cmds, "trajectory": traj, "full": ch.hp >= ch.max_hp}


def dominated(items: list[dict], better) -> list[tuple[str, str]]:
    out = []
    for b in items:
        for a in items:
            if a is not b and better(a, b):
                out.append((b["id"], a["id"]))
                break
    return out


def main():
    t0 = time.time()
    od = out_dir()
    defs = {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}
    classes = {c["id"]: c for c in supported("class")}
    owner = {}
    for c in classes.values():
        for ab in c.get("abilities", []):
            owner[ab] = c["id"].split(".")[-1]
    for e in supported("enemy"):
        for ab in e["body"].get("abilities", []):
            owner.setdefault(ab, "enemy")
    ab_rows = []
    for a in sorted(supported("ability"), key=lambda d: d["id"]):
        effs = [defs.get(o.get("effect"), {}).get("effect", {}) for o in a.get("ops", []) if o["op"] == "apply_effect"]
        effs += [defs.get(o.get("effect"), {}).get("effect", {}) for o in (a.get("attack") or {}).get("on_hit", []) if o["op"] == "apply_effect"]
        ab_rows.append({"ability": a["id"], "owner": owner.get(a["id"], "-"), "target": a["target"], "range": a["range"],
                        "cooldown": a.get("cooldown_turns", 0), "passive": a.get("passive", False),
                        "attack_damage": (a.get("attack") or {}).get("damage"), "attack_stat": (a.get("attack") or {}).get("stat"),
                        "heal": heal_of(a, defs), "check": bool(a.get("check")),
                        "effects": [f"{e.get('canonical')}:{e.get('mode')}:{e.get('control', 'none')}:{e.get('duration_turns')}" for e in effs if e],
                        "zero_damage_control_attack": bool(a.get("attack")) and a["attack"]["damage"] == 0,
                        "repeat_policy": "passive (permanent)" if a.get("passive") else f"cooldown {a.get('cooldown_turns', 0)} own turns, no charges/rest/encounter limit"})
    # free healing probes (ENGINE)
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    probes = []
    for cid, c in sorted(classes.items()):
        for ab in c.get("abilities", []):
            a = defs.get(ab)
            if a and heal_of(a, defs) > 0:
                tid = next(t["id"] for t in temps if t["class_id"] == cid)
                probes.append(free_heal_probe(tid, ab))
    # effects
    eff_rows = []
    for e in sorted(supported("effect"), key=lambda d: d["id"]):
        b = e["effect"]
        eff_rows.append({"effect": e["id"], "canonical": b["canonical"], "polarity": b["polarity"], "mode": b["mode"],
                         "potency": b["potency"], "duration": b["duration_turns"], "control": b.get("control", "none"),
                         "exit_check": b.get("exit_check"), "damage": b.get("damage", 0), "heal": b.get("heal", 0),
                         "stat_mods": b.get("stat_mods", {}), "defense_mod": b.get("defense_mod", 0),
                         "movement_mod": b.get("movement_mod", 0), "damage_mod": b.get("damage_mod", 0)})
    # items
    groups = [g for g in supported("group")]
    member_of = {}
    cat = build_context(make_version(open_field(0), []), Actor("system"), rng=CounterRng(), ruleset=load("candidate-1")).catalog
    for g in groups:
        for m in cat.group_members(g["id"]):   # explicit members + query members (engine resolution)
            member_of.setdefault(m, []).append(g["id"])
    in_templates = set()
    for t in temps:
        in_templates.update(t.get("items", []))
        in_templates.update(t.get("equipped", []))
    for c in classes.values():
        in_templates.update(c.get("starting_items", []))
    wrows = []
    for w in sorted(supported("weapon"), key=lambda d: d["id"]):
        a = w["attack"]
        wrows.append({"id": w["id"], "category": w["category"], "damage": a["damage"], "accuracy": a["accuracy"], "range": a["range"],
                      "stat": a["stat"], "two_handed": w.get("two_handed", False), "movement_mod": w.get("movement_mod", 0),
                      "on_hit": len(a.get("on_hit", [])),
                      "exp_dmg_mod4_def8": round(expected_damage(8, 4 + a["accuracy"], a["damage"]), 3),
                      "exp_dmg_mod4_def12": round(expected_damage(12, 4 + a["accuracy"], a["damage"]), 3),
                      "in_templates": w["id"] in in_templates, "groups": member_of.get(w["id"], [])})
    def wbetter(a, b):
        return (a["category"] == b["category"] and a["damage"] >= b["damage"] and a["accuracy"] >= b["accuracy"]
                and a["range"] >= b["range"] and a["movement_mod"] >= b["movement_mod"] and (not a["two_handed"] or b["two_handed"])
                and a["on_hit"] >= b["on_hit"] and a["stat"] == b["stat"]
                and (a["damage"], a["accuracy"], a["range"], a["movement_mod"], a["on_hit"]) != (b["damage"], b["accuracy"], b["range"], b["movement_mod"], b["on_hit"]))
    wdom = dominated(wrows, wbetter)
    grows = []
    for g in sorted(supported("gear"), key=lambda d: d["id"]):
        grows.append({"id": g["id"], "slot": g["slot"], "defense": g.get("defense", 0), "movement_mod": g.get("movement_mod", 0),
                      "stat_mods": g.get("stat_mods", {}), "stat_sum": sum(g.get("stat_mods", {}).values()),
                      "resist": g.get("resist", []), "in_templates": g["id"] in in_templates, "groups": member_of.get(g["id"], [])})
    def gbetter(a, b):
        return (a["slot"] == b["slot"] and a["defense"] >= b["defense"] and a["movement_mod"] >= b["movement_mod"]
                and all(a["stat_mods"].get(s, 0) >= v for s, v in b["stat_mods"].items()) and a["stat_sum"] >= b["stat_sum"]
                and set(b["resist"]) <= set(a["resist"])
                and (a["defense"], a["movement_mod"], a["stat_sum"], len(a["resist"])) != (b["defense"], b["movement_mod"], b["stat_sum"], len(b["resist"])))
    gdom = dominated(grows, gbetter)
    crows = []
    for c in sorted(supported("consumable"), key=lambda d: d["id"]):
        heal = sum(o.get("amount", 0) for o in c["ops"] if o["op"] == "heal")
        for o in c["ops"]:
            if o["op"] == "apply_effect":
                e = defs.get(o["effect"], {}).get("effect", {})
                heal += e.get("heal", 0) * (e.get("duration_turns", 1) if e.get("mode") == "periodic" else 1)
        crows.append({"id": c["id"], "target": c.get("target", "self"), "heal": heal, "attack": bool(c.get("attack")),
                      "attack_damage": (c.get("attack") or {}).get("damage"), "risk": bool(c.get("risk")),
                      "in_templates": c["id"] in in_templates, "groups": member_of.get(c["id"], [])})
    for name, data in (("M4_abilities.csv", ab_rows), ("M4_free_heal_probe.csv", probes), ("M4_effects.csv", eff_rows),
                       ("M4_weapons.csv", wrows), ("M4_gear.csv", grows), ("M4_consumables.csv", crows)):
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in data for k in r)))
            w.writeheader()
            for r in data:
                w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict, tuple)) else v) for k, v in r.items()})
    summ = {"abilities": len(ab_rows), "effects": len(eff_rows), "weapons": len(wrows), "gear": len(grows), "consumables": len(crows),
            "weapons_dominated": len(wdom), "weapon_dominance_pairs": wdom[:40],
            "gear_dominated": len(gdom), "gear_dominance_pairs": gdom[:40],
            "weapons_in_templates": sum(r["in_templates"] for r in wrows), "gear_in_templates": sum(r["in_templates"] for r in grows),
            "weapons_in_no_group_and_no_template": sum(1 for r in wrows if not r["groups"] and not r["in_templates"]),
            "gear_in_no_group_and_no_template": sum(1 for r in grows if not r["groups"] and not r["in_templates"]),
            "consumables_heal": sum(1 for r in crows if r["heal"] > 0),
            "free_heal": [{k: p[k] for k in ("template", "ability", "cooldown", "start_hp", "max_hp", "final_hp", "rounds", "uses", "full")} for p in probes]}
    (od / "M4_summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False), encoding="utf-8")
    (od / "M4_manifest.json").write_text(json.dumps({"experiment": "M4", "git": git_sha(), "backend_snapshot": BACKEND.parent.name,
                                                     "seconds": round(time.time() - t0, 1)}, indent=1), encoding="utf-8")
    print(json.dumps(summ, indent=1, ensure_ascii=False)[:4000])


if __name__ == "__main__":
    main()
