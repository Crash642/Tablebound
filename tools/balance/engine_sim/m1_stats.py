"""M1 (task 2026-12-17 §5.2): exact 2d6 tables, stat-floor policies, per-template class table,
per-point marginal value, Q22 INT spell bonus, reach-weapon melee surrogate, zero-damage control.

MODEL parts: exact fractions (dice, build enumeration). ENGINE parts: every per-template / per-enemy
number is read from the real app.game functions (effective_stats, defense, movement, max HP) on a
started playthrough, and the zero-damage control repro runs real attack commands with fixed faces.

Run (repo root):
  TB_BACKEND=<snapshot>/backend TB_BALANCE_OUT=.night-development/stabilization-2026-12-17/balance \
  backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m1_stats.py
Outputs: M1_*.csv / M1_summary.json / M1_manifest.json in TB_BALANCE_OUT.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
import time
from collections import Counter
from fractions import Fraction
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, make_version, out_dir, supported  # noqa: E402
from variants import STATS, compensate_base, install_engine_variant, ruleset_for  # noqa: E402

from app.game import effects as fx  # noqa: E402
from app.game.catalog import AbilityDef, WeaponDef  # noqa: E402
from app.game.dice import CounterRng  # noqa: E402
from app.game.engine import Actor, apply, build_context, new_playthrough  # noqa: E402
from app.game.testmaps import open_field  # noqa: E402

W2D6 = {s: Fraction(6 - abs(s - 7), 36) for s in range(2, 13)}
DCS = (5, 7, 9, 11, 13, 15)
MODS = tuple(range(-2, 9))


# ------------------------------------------------------------------ exact dice

def p_check(dc: int, m: int) -> Fraction:
    return sum((w for r, w in W2D6.items() if r + m >= dc), Fraction(0))


def p_attack(defense: int, m: int) -> tuple[Fraction, Fraction]:
    """(P hit, P crit) under candidate-1: double 1 always fails, double 6 on a success = crit."""
    hit = crit = Fraction(0)
    for a, b in product(range(1, 7), repeat=2):
        if a == 1 and b == 1:
            continue
        if a + b + m >= defense:
            hit += Fraction(1, 36)
            if a == 6 and b == 6:
                crit += Fraction(1, 36)
    return hit, crit


def expected_damage(defense: int, m: int, dmg: int, min_dmg: int = 1) -> float:
    hit, crit = p_attack(defense, m)
    return float((hit - crit) * max(min_dmg, dmg) + crit * max(min_dmg, dmg + 2))


# ------------------------------------------------------------------ build enumeration

def builds(budget: int = 10, lo: int = 0, hi: int = 4):
    for t in product(range(lo, hi + 1), repeat=6):
        if sum(t) == budget:
            yield dict(zip(STATS, t))


def floor_policies(classes: list[dict]) -> list[dict]:
    """P0 baseline clamp -2; P1 plain max(0,x); P2 base_i >= max(0,-mod_i); P3 deficit transfer
    (clipped deficit is paid by the highest effective stat of the build: effective sum stays exact)."""
    allb = list(builds())
    rows = []
    for c in classes:
        mods = c.get("stat_mods", {})
        free = c.get("free_points", 0)
        eff_budget = 10 + sum(mods.values()) + free
        p1 = Counter()
        p2_valid = 0
        p3_primary_loss = 0
        neg_builds = 0
        min_eff_p2 = Counter()
        for b in allb:
            raw = {s: b[s] + mods.get(s, 0) for s in STATS}
            neg = sum(-v for v in raw.values() if v < 0)
            if neg:
                neg_builds += 1
            p1[sum(max(0, v) for v in raw.values()) + free] += 1
            if all(b[s] >= max(0, -mods.get(s, 0)) for s in STATS):
                p2_valid += 1
                for s in STATS:
                    if raw[s] == 0:
                        min_eff_p2[s] += 1
            if neg:
                top = max(STATS, key=lambda s: (raw[s], -STATS.index(s)))
                if mods.get(top, 0) > 0:
                    p3_primary_loss += 1
        rows.append({
            "class": c["id"].split(".")[-1], "name": c.get("name"), "mods": mods, "free_points": free,
            "builds_total": len(allb), "effective_budget_exact": eff_budget,
            "P0_valid": len(allb), "P0_eff_sum": {eff_budget: len(allb)},
            "builds_with_negative_effective": neg_builds,
            "P1_valid": len(allb), "P1_eff_sum": dict(sorted(p1.items())),
            "P1_free_gain_share": round(1 - p1.get(eff_budget, 0) / len(allb), 4),
            "P2_valid": p2_valid, "P2_valid_share": round(p2_valid / len(allb), 4),
            "P2_zero_reachable_stats": sorted(min_eff_p2),
            "P3_valid": len(allb), "P3_builds_where_class_plus_stat_pays": p3_primary_loss,
        })
    return rows


# ------------------------------------------------------------------ engine probes

def _ctx_and_pt(rs, defs=None, placements=(), heroes=(), dice_mode="digital", seed=1):
    m = open_field(0)
    v = make_version(m, list(placements), defs=defs)
    ctx = build_context(v, Actor("system"), rng=CounterRng(), ruleset=rs)
    pt = new_playthrough(ctx, "m1", "solo", seed=seed)
    out = apply(pt, {"type": "start", "heroes": list(heroes), "dice_mode": dice_mode}, ctx)
    if not out.ok:
        raise RuntimeError(out.rejection)
    return ctx, out.state


def enemy_table(rs) -> list[dict]:
    enemies = sorted(supported("enemy"), key=lambda d: d["id"])
    pl = []
    for i, e in enumerate(enemies):
        x, y = 4 + (i % 18), 1 + (i // 18) * 2
        pl.append({"id": f"e{i}", "ref": e["id"], "cell": {"x": x, "y": y}})
    ctx, pt = _ctx_and_pt(rs, placements=pl, heroes=[{"id": "h1", "name": "H",
                                                      "template_id": sorted(supported("hero_template"), key=lambda d: d["id"])[0]["id"]}])
    out = []
    for ch in pt.enemies():
        d = corpus()[ch.ref]
        atks = d["body"].get("attacks", [])
        eff = fx.effective_stats(ctx, ch)
        best = max(atks, key=lambda a: a["damage"], default=None)
        out.append({"enemy": ch.ref, "role": d["role"], "hp": ch.max_hp, "defense": fx.defense(ctx, ch),
                    "movement": fx.movement(ctx, ch),
                    "neg_raw_stats": sum(1 for v in d["body"]["stats"].values() if v < 0),
                    "attack_mod": (eff.get(best["stat"], 0) + best.get("accuracy", 0)) if best else None,
                    "attack_damage": best["damage"] if best else 0, "attack_range": best["range"] if best else 0,
                    "attack_stat": best["stat"] if best else None, "intellect": eff["intellect"],
                    "magic_attacks": sum(1 for a in atks if a["stat"] == "intellect")})
    return out


def hero_rows(rs, defs, variant: str, ref_def: int, ref_enemy_mod: int, ref_enemy_dmg: int) -> list[dict]:
    temps = sorted((d for d in defs.values() if d["kind"] == "hero_template"), key=lambda d: d["id"])
    rows = []
    for t in temps:
        ctx, pt = _ctx_and_pt(rs, defs=defs, heroes=[{"id": "h1", "name": "H", "template_id": t["id"]}])
        ch = pt.characters["h1"]
        eff = fx.effective_stats(ctx, ch)
        cls = defs[t["class_id"]]
        raw = {s: t["base_stats"][s] + cls.get("stat_mods", {}).get(s, 0) for s in STATS}
        w = ctx.catalog.defs.get(ch.equipped.get("weapon")) if ch.equipped.get("weapon") else None
        if isinstance(w, WeaponDef):
            atk, cat, magic = w.attack, w.category, w.category == "magic"
        else:
            from app.game.catalog import Attack
            atk, cat, magic = Attack(name="unarmed", stat="strength", range=1, damage=1), "unarmed", False
        bonus = fx.damage_bonus(ctx, ch, melee=atk.range == 1, magic=magic)
        amod = eff[atk.stat] + atk.accuracy
        hit, crit = p_attack(ref_def, amod)
        # best class attack ability (ready, by expected damage vs the reference defense)
        best_ab, best_ab_ed = None, 0.0
        for ab in ch.abilities:
            d = ctx.catalog.defs.get(ab)
            if isinstance(d, AbilityDef) and d.attack is not None:
                a = d.attack
                mg = a.stat == "intellect"
                b2 = fx.damage_bonus(ctx, ch, melee=a.range == 1, magic=mg)
                ed = expected_damage(ref_def, eff[a.stat] + a.accuracy, a.damage + b2)
                if ed > best_ab_ed:
                    best_ab, best_ab_ed = ab, ed
        ehit, _ = p_attack(fx.defense(ctx, ch), ref_enemy_mod)
        e_dmg_taken = expected_damage(fx.defense(ctx, ch), ref_enemy_mod, ref_enemy_dmg)
        rows.append({
            "variant": variant, "template": t["id"], "class": t["class_id"].split(".")[-1],
            **{f"base_{s[:3]}": t["base_stats"][s] for s in STATS},
            **{f"eff_{s[:3]}": eff[s] for s in STATS},
            "raw_negatives": sum(1 for v in raw.values() if v < 0),
            "raw_min": min(raw.values()),
            "hp": ch.max_hp, "defense": fx.defense(ctx, ch), "movement": fx.movement(ctx, ch),
            "weapon": ch.equipped.get("weapon"), "category": cat, "attack_stat": atk.stat, "range": atk.range,
            "attack_mod": amod, "base_damage": atk.damage, "damage_bonus": bonus,
            "p_hit_vs_ref": round(float(hit), 4), "exp_dmg_per_attack_vs_ref": round(expected_damage(ref_def, amod, atk.damage + bonus), 3),
            "best_ability": best_ab, "best_ability_exp_dmg": round(best_ab_ed, 3),
            "enemy_p_hit_on_hero": round(float(ehit), 4),
            "enemy_attacks_to_down": round(ch.max_hp / e_dmg_taken, 2) if e_dmg_taken else None,
            "armor": ch.equipped.get("armor"), "shield": ch.equipped.get("shield"),
        })
    return rows


def marginal_rows(rs, hero_base_rows: list[dict], defs, ref_def, ref_enemy_mod, ref_enemy_dmg) -> list[dict]:
    """+1 base point in stat s (budget ignored) for every template: change of derived values and of
    two combat proxies (expected damage per weapon attack vs ref DEF, enemy attacks to down)."""
    out = []
    temps = {d["id"]: d for d in defs.values() if d["kind"] == "hero_template"}
    for r in hero_base_rows:
        t = temps[r["template"]]
        for s in STATS:
            t2 = json.loads(json.dumps(t))
            t2["base_stats"][s] += 1
            if t2["base_stats"][s] > 4:
                t2["base_stats"][s] = 4
                continue
            d2 = dict(defs)
            d2[t["id"]] = t2
            rs2 = rs.model_copy(update={"stats": rs.stats.model_copy(update={"budget": 11})})
            row2 = hero_rows(rs2, {k: v for k, v in d2.items() if v["kind"] != "hero_template" or k == t["id"]},
                             r["variant"], ref_def, ref_enemy_mod, ref_enemy_dmg)[0]
            out.append({"variant": r["variant"], "template": r["template"], "class": r["class"], "stat": s,
                        "d_hp": row2["hp"] - r["hp"], "d_def": row2["defense"] - r["defense"],
                        "d_move": row2["movement"] - r["movement"],
                        "d_attack_mod": row2["attack_mod"] - r["attack_mod"],
                        "d_dmg_bonus": row2["damage_bonus"] - r["damage_bonus"],
                        "d_exp_dmg_rel": (row2["exp_dmg_per_attack_vs_ref"] / r["exp_dmg_per_attack_vs_ref"] - 1)
                        if r["exp_dmg_per_attack_vs_ref"] else None,
                        "d_attacks_to_down_rel": (row2["enemy_attacks_to_down"] / r["enemy_attacks_to_down"] - 1)
                        if r["enemy_attacks_to_down"] else None,
                        "d_best_ability_rel": (row2["best_ability_exp_dmg"] / r["best_ability_exp_dmg"] - 1)
                        if r["best_ability_exp_dmg"] else None})
    return out


def check_stats_in_corpus() -> dict:
    """Structural count of non-combat checks by stat (definitions, NOT execution frequency)."""
    cnt = Counter()
    by_kind = Counter()

    def walk(o, kind):
        if isinstance(o, dict):
            if "stat" in o and "difficulty" in o and o.get("stat") in STATS:
                cnt[o["stat"]] += 1
                by_kind[(kind, o["stat"])] += 1
            for v in o.values():
                walk(v, kind)
        elif isinstance(o, list):
            for v in o:
                walk(v, kind)
    for d in corpus().values():
        if d.get("status", "supported") == "supported":
            walk(d, d["kind"])
    return {"by_stat": dict(cnt), "by_kind_stat": {f"{k}:{s}": v for (k, s), v in sorted(by_kind.items())}}


def zero_damage_repro(variant: str) -> list[dict]:
    """ENGINE: a hero uses a 0-damage control attack with fixed faces in physical dice mode."""
    install_engine_variant(variant)
    rs = ruleset_for(variant)
    out = []
    cases = [("hero_template.rogue", "ability.rogue.sand"), ("hero_template.envoy", "ability.envoy.mock"),
             ("hero_template.berserker", "ability.berserker.roar")]
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    for prefix, ab in cases:
        tid = next(t["id"] for t in temps if t["id"].startswith(prefix))
        for faces in ([3, 4], [6, 6], [5, 6]):
            ctx, pt = _ctx_and_pt(rs, placements=[{"id": "dummy", "ref": "enemy.bandit.thug", "cell": {"x": 2, "y": 8}}],
                                  heroes=[{"id": "h1", "name": "H", "template_id": tid}], dice_mode="physical")
            h = pt.characters["h1"]
            foe = next(e for e in pt.enemies())
            hp0 = foe.hp
            o = apply(pt, {"type": "use_ability", "hero": "h1", "ability": ab, "target": foe.id}, ctx)
            if not o.ok:
                out.append({"variant": variant, "template": tid, "ability": ab, "faces": faces, "error": str(o.rejection)})
                continue
            pt2 = o.state
            pc = pt2.pending
            o2 = apply(pt2, {"type": "roll", "hero": "h1", "check_id": pc.id, "faces": faces}, ctx)
            chk = next((e.data for e in o2.logs if e.kind == "check"), {})
            foe2 = o2.state.characters[foe.id]
            out.append({"variant": variant, "template": tid, "ability": ab, "faces": faces,
                        "hero_pos": h.pos.cell(), "target_def": chk.get("target"), "total": chk.get("total"),
                        "success": chk.get("success"), "crit": chk.get("crit"), "damage_dealt": hp0 - foe2.hp,
                        "effects_on_target": sorted(foe2.debuffs)})
    install_engine_variant("base")
    return out


def main():
    t0 = time.time()
    od = out_dir()
    # 1. dice
    dice_rows = [{"dc": dc, **{f"m{m:+d}": round(float(p_check(dc, m)), 4) for m in MODS}} for dc in DCS]
    atk_rows = []
    for dfn in range(4, 17):
        row = {"defense": dfn}
        for m in MODS:
            h, c = p_attack(dfn, m)
            row[f"hit_m{m:+d}"] = round(float(h), 4)
        row["crit_any"] = round(float(Fraction(1, 36)), 4)
        atk_rows.append(row)
    # 2. floor policies (MODEL, exhaustive)
    classes = sorted(supported("class"), key=lambda d: d["id"])
    pol = floor_policies(classes)
    spec = Counter()
    for b in builds():
        raw = [b["strength"] + 2, b["dexterity"] + 1, b["intellect"] - 1, b["endurance"] - 1, b["perception"], b["luck"]]
        spec[sum(max(0, v) for v in raw)] += 1
    # 3. engine tables per variant
    base_defs = {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}
    comp_defs = json.loads(json.dumps(base_defs))
    for d in comp_defs.values():
        if d["kind"] == "hero_template":
            d["base_stats"] = compensate_base(d["base_stats"], comp_defs[d["class_id"]].get("stat_mods", {}))
    variants = [("base", base_defs), ("floor0", base_defs), ("floor0+comp", comp_defs), ("floor0+int", base_defs)]
    enemy_by_variant, hero_all, marg_all, summary_ref = {}, [], [], {}
    for name, defs in variants:
        rs = ruleset_for(name)
        et = enemy_table(rs)
        enemy_by_variant[name] = et
        ref_def = int(statistics.median(e["defense"] for e in et))
        ref_mod = int(statistics.median(e["attack_mod"] for e in et if e["attack_mod"] is not None))
        ref_dmg = int(statistics.median(e["attack_damage"] for e in et))
        summary_ref[name] = {"enemy_median_def": ref_def, "enemy_median_attack_mod": ref_mod, "enemy_median_damage": ref_dmg}
        hr = hero_rows(rs, defs, name, ref_def, ref_mod, ref_dmg)
        hero_all += hr
        if name in ("base", "floor0+comp"):
            marg_all += marginal_rows(rs, hr, defs, ref_def, ref_mod, ref_dmg)
    # 4. class aggregate
    cls_rows = []
    for name, _ in variants:
        by = {}
        for r in hero_all:
            if r["variant"] == name:
                by.setdefault(r["class"], []).append(r)
        for c, rs_ in sorted(by.items()):
            def mmm(k):
                xs = [x[k] for x in rs_ if x[k] is not None]
                return f"{min(xs)}/{statistics.median(xs):g}/{max(xs)}"
            cls_rows.append({"variant": name, "class": c, "templates": len(rs_), "hp": mmm("hp"), "defense": mmm("defense"),
                             "movement": mmm("movement"), "attack_mod": mmm("attack_mod"),
                             "p_hit_vs_ref": mmm("p_hit_vs_ref"), "exp_dmg_weapon": mmm("exp_dmg_per_attack_vs_ref"),
                             "exp_dmg_best_ability": mmm("best_ability_exp_dmg"),
                             "enemy_attacks_to_down": mmm("enemy_attacks_to_down"),
                             "templates_with_raw_negative": sum(1 for x in rs_ if x["raw_negatives"])})
    # 5. marginal aggregate
    marg_agg = []
    for name in ("base", "floor0+comp"):
        for s in STATS:
            xs = [m for m in marg_all if m["variant"] == name and m["stat"] == s]
            if not xs:
                continue
            def mean(k):
                v = [x[k] for x in xs if x[k] is not None]
                return round(sum(v) / len(v), 4) if v else None
            marg_agg.append({"variant": name, "stat": s, "n_templates": len(xs),
                             "share_changing_anything": round(sum(1 for x in xs if any(x[k] for k in ("d_hp", "d_def", "d_move", "d_attack_mod", "d_dmg_bonus"))) / len(xs), 3),
                             "mean_d_hp": mean("d_hp"), "mean_d_def": mean("d_def"), "mean_d_move": mean("d_move"),
                             "mean_d_attack_mod": mean("d_attack_mod"), "mean_d_dmg_bonus": mean("d_dmg_bonus"),
                             "mean_rel_exp_dmg": mean("d_exp_dmg_rel"), "mean_rel_attacks_to_down": mean("d_attacks_to_down_rel"),
                             "mean_rel_best_ability": mean("d_best_ability_rel")})
    # 6. Q22 / reach / zero damage inventories
    magic = []
    for k in ("ability", "weapon", "consumable"):
        for d in supported(k):
            a = d.get("attack")
            if a and (a["stat"] == "intellect" or d.get("category") == "magic"):
                magic.append({"kind": k, "id": d["id"], "stat": a["stat"], "damage": a["damage"], "range": a["range"],
                              "category": d.get("category"), "magic_in_engine": (d.get("category") == "magic") if k == "weapon" else a["stat"] == "intellect"})
    for d in supported("enemy"):
        for a in d["body"].get("attacks", []):
            if a["stat"] == "intellect":
                magic.append({"kind": "enemy_attack", "id": d["id"], "stat": a["stat"], "damage": a["damage"],
                              "range": a["range"], "category": None, "magic_in_engine": True})
    reach = []
    for d in supported("weapon"):
        a = d["attack"]
        if d["category"] == "melee" and a["range"] > 1:
            users = [t["id"] for t in supported("hero_template") if d["id"] in t.get("equipped", [])]
            reach.append({"weapon": d["id"], "range": a["range"], "damage": a["damage"], "accuracy": a["accuracy"],
                          "equipped_by_templates": users})
    for d in supported("enemy"):
        for a in d["body"].get("attacks", []):
            if a["stat"] == "strength" and a["range"] > 1:
                reach.append({"weapon": f"{d['id']} (enemy attack '{a['name']}')", "range": a["range"], "damage": a["damage"],
                              "accuracy": a.get("accuracy", 0), "equipped_by_templates": []})
    zero = zero_damage_repro("base") + zero_damage_repro("ctrlzero")
    # write
    def wcsv(name, rows):
        if not rows:
            return
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows:
                w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list, tuple)) else v) for k, v in r.items()})
    wcsv("M1_dice_checks.csv", dice_rows)
    wcsv("M1_dice_attacks.csv", atk_rows)
    wcsv("M1_floor_policies.csv", pol)
    wcsv("M1_templates.csv", hero_all)
    wcsv("M1_class_table.csv", cls_rows)
    wcsv("M1_marginal_per_template.csv", marg_all)
    wcsv("M1_marginal.csv", marg_agg)
    wcsv("M1_enemies.csv", [dict(variant=k, **e) for k, es in enemy_by_variant.items() for e in es])
    wcsv("M1_magic_attacks.csv", magic)
    wcsv("M1_reach.csv", reach)
    wcsv("M1_zero_damage_repro.csv", zero)
    summary = {"specialist_+2+1-1-1_floor0_eff_budget": dict(sorted(spec.items())), "builds_total": sum(spec.values()),
               "reference_enemy": summary_ref, "noncombat_checks": check_stats_in_corpus(),
               "templates_with_any_raw_negative": sum(1 for r in hero_all if r["variant"] == "base" and r["raw_negatives"]),
               "enemies_with_negative_raw_stats": sum(1 for e in enemy_by_variant["base"] if e["neg_raw_stats"])}
    (od / "M1_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (od / "M1_manifest.json").write_text(json.dumps({"experiment": "M1", "git": git_sha(), "backend": str(BACKEND.name),
                                                     "backend_snapshot": BACKEND.parent.name, "seconds": round(time.time() - t0, 1),
                                                     "command": "tools/balance/engine_sim/m1_stats.py"}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False)[:3000])


if __name__ == "__main__":
    main()
