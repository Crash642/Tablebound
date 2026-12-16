"""R2-S3-diff: differential check of the research model (tools/balance/s3_encounters.py) vs the REAL engine.

Matched parameters by construction: each scenario is built in the engine first (corpus hero template
cloned without class abilities + one 6-HP potion; synthetic enemies with model-like numbers), then the
engine-derived numbers (HP, defense, movement, attack modifier, damage incl. stat bonus) are fed into the
model's own Unit / hero_turn / enemy_turn. Geometry: a 1-row lane (solo) = the model's 1-D lane;
a 3-row strip for duos (the engine has occupancy, the model does not).

Model variants: A = model as published; B = model with hold weight 0 (the engine offers 'hold' only
when no attack is legal since ec79fdc).

Run: backend/.venv/Scripts/python tools/balance/engine_sim/r2_s3_diff.py [n] [workers]
"""

from __future__ import annotations

import copy
import json
import math
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import corpus, dist, git_sha, make_version, out_dir, run_fight, seed_for, wilson  # noqa: E402

EXP = "R2-S3-diff-v2"
POTION = {"id": "r2.potion", "kind": "consumable", "name": "R2 potion", "ops": [{"op": "heal", "amount": 6}]}

# synthetic enemies (S3 'hard' tier shapes): stats chosen so the engine derives model-like numbers
ENEMIES = {
    "soldier": dict(stats={"strength": 4, "endurance": 8}, hp=18, attack=dict(stat="strength", range=1, damage=3, accuracy=0)),
    "brute": dict(stats={"strength": 4, "endurance": 4}, hp=27, attack=dict(stat="strength", range=1, damage=5, accuracy=0)),
    "minion": dict(stats={"strength": 2, "endurance": 4}, hp=8, attack=dict(stat="strength", range=1, damage=2, accuracy=1)),
    "archer": dict(stats={"perception": 4, "endurance": 8}, hp=12, attack=dict(stat="perception", range=6, damage=4, accuracy=0)),
}
MODEL_PROFILES = {
    "aggressive": {"attack": 6, "advance": 4, "retreat": 0, "hold": 0.5},
    "defensive": {"attack": 5, "advance": 1, "retreat": 0.5, "hold": 3},
    "cautious": {"attack": 4, "advance": 0.5, "retreat": 3, "hold": 1},
}
SCENARIOS = {  # id: (hero templates, [(enemy, profile)], distance)
    "D1_melee_vs_soldier": (["hero_template.warrior.veteran"], [("soldier", "aggressive")], 3),
    "D2_melee_vs_brute": (["hero_template.warrior.veteran"], [("brute", "aggressive")], 3),
    "D3_melee_vs_2minions": (["hero_template.berserker.hillman"], [("minion", "aggressive")] * 2, 3),
    "D4_ranged_vs_soldier": (["hero_template.ranger.pathfinder"], [("soldier", "aggressive")], 3),
    "D5_melee_vs_defensive": (["hero_template.warrior.veteran"], [("soldier", "defensive")], 2),
    "D6_duo_vs_2soldiers": (["hero_template.warrior.veteran", "hero_template.ranger.pathfinder"],
                            [("soldier", "aggressive")] * 2, 3),
    "D7_ranged_vs_cautious_archer": (["hero_template.ranger.pathfinder"], [("archer", "cautious")], 3),
}


def _defs() -> dict:
    d = {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}
    d = copy.deepcopy(d)
    d["r2.potion"] = POTION
    for cid in {v["class_id"] for v in d.values() if v["kind"] == "hero_template"}:
        c = copy.deepcopy(d[cid])
        c.update(id=f"r2.{cid}", abilities=[], starting_items=[])
        d[c["id"]] = c
    for tid in [t for s in SCENARIOS.values() for t in s[0]]:
        t = copy.deepcopy(d[tid])
        t.update(id=f"r2.{tid}", class_id=f"r2.{t['class_id']}", items=list(t["equipped"]) + ["r2.potion"])
        d[t["id"]] = t
    for name, e in ENEMIES.items():
        for prof, w in MODEL_PROFILES.items():
            stats = {s: 0 for s in ("strength", "dexterity", "intellect", "endurance", "perception", "luck")}
            stats.update(e["stats"])
            d[f"r2.en.{name}.{prof}"] = {"id": f"r2.en.{name}.{prof}", "kind": "enemy", "name": f"{name} {prof}",
                                         "subtype": "bandit", "role": "minion",
                                         "body": {"stats": stats, "hp": e["hp"],
                                                  "attacks": [{"name": name, **e["attack"]}]},
                                         "behaviour": {"profile": prof, "weights": w}}
    return d


_V: dict = {}


def _version(sid):
    if sid not in _V:
        from app.game.world import Cell, Grid, MapDef, Point
        heroes, enemies, d = SCENARIOS[sid]
        rows = 1 if len(heroes) == 1 else 3
        cols = 24
        mid = rows // 2
        m = MapDef(id=f"r2.lane{rows}", name="lane", grid=Grid(cols=cols, rows=rows, cell_px=64),
                   blocked=["." * cols] * rows,
                   points=[Point(id="entry", kind="entry", cell=Cell(x=2, y=mid))])
        pl = []
        for i, (name, prof) in enumerate(enemies):
            y = mid if rows == 1 else (mid + (0, -1, 1)[i % 3])
            pl.append({"id": f"e{i}", "ref": f"r2.en.{name}.{prof}", "cell": {"x": 2 + d + (i % 2 if rows == 1 else 0), "y": y}})
        _V[sid] = make_version(m, pl, defs=_defs())
    return _V[sid]


# ------------------------------------------------------------------ engine 'focus' policy (mirrors s3.hero_turn)

def focus(pt, ctx, hero, rng):
    from app.game.engine import legal_moves
    from sim import heal_items, visible_enemies, weapon_attack
    ch = pt.characters[hero]
    pots = heal_items(ctx, ch)
    if pots and ch.hp <= 0.4 * ch.max_hp:
        return {"type": "use_item", "hero": hero, "item": pots[0]}
    foes = [e for e in visible_enemies(pt)]
    if not foes:  # the model is omniscient; in fog the engine hero has to search the frontier
        from policies import _explore
        return _explore(pt, ctx, hero)
    target = min(foes, key=lambda e: (e.hp, dist(ctx, ch.pos.cell(), e.pos.cell()), e.id))
    atk = weapon_attack(ctx, ch)
    here = ch.pos.cell()
    if dist(ctx, here, target.pos.cell()) <= atk.range:
        return {"type": "attack", "hero": hero, "target": target.id}
    if pt.turn.movement_left > 0:
        moves = legal_moves(pt, ctx, hero)
        tc = target.pos.cell()
        cand = [c for c in moves if dist(ctx, c, tc) <= atk.range]
        if cand:
            best = min(cand, key=lambda c: (dist(ctx, c, here), c))
        elif moves:
            best = min(moves, key=lambda c: (dist(ctx, c, tc), c))
            if dist(ctx, best, tc) >= dist(ctx, here, tc):
                best = None
        else:
            best = None
        if best is not None:
            return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}
    return {"type": "end_turn", "hero": hero}


# ------------------------------------------------------------------ matched model units

def matched_units(sid):
    """Engine-derived numbers for heroes and enemies of a scenario."""
    from app.game import effects as fx
    from app.game.engine import Actor, apply, build_context, new_playthrough
    from app.game.rules import load
    v = _version(sid)
    ctx = build_context(v, Actor("system"), ruleset=load("candidate-1"))
    pt = new_playthrough(ctx, "m", "solo", seed=1)
    heroes, enemies, _ = SCENARIOS[sid]
    pt = apply(pt, {"type": "start", "heroes": [{"id": f"h{i + 1}", "name": "H", "template_id": f"r2.{t}"}
                                                 for i, t in enumerate(heroes)]}, ctx).state
    from sim import weapon_attack
    from app.game.catalog import WeaponDef

    def atk_tuple(ch, a, magic):
        eff = fx.effective_stats(ctx, ch)
        dmg = a.damage + fx.damage_bonus(ctx, ch, melee=a.range == 1, magic=magic)
        return ("melee" if a.range == 1 else "ranged", eff.get(a.stat, 0) + a.accuracy, max(1, dmg), a.range)

    hs = []
    for h in pt.hero_chars():
        w = ctx.catalog.defs.get(h.equipped.get("weapon") or "")
        magic = isinstance(w, WeaponDef) and w.category == "magic"
        hs.append(dict(hp=h.max_hp, defense=fx.defense(ctx, h), move=fx.movement(ctx, h),
                       attack=atk_tuple(h, weapon_attack(ctx, h), magic),
                       end=fx.effective_stats(ctx, h)["endurance"]))
    es = []
    for e, (name, prof) in zip(pt.enemies(), enemies):
        a = ctx.catalog.get(e.ref).body.attacks[0]
        es.append(dict(name=f"{name}.{prof}", profile=prof, hp=e.max_hp, defense=fx.defense(ctx, e),
                       move=fx.movement(ctx, e), attack=atk_tuple(e, a, False)))
    return hs, es


def model_fight(rng, hs, es, distance, variant):
    import s3_encounters as s3
    for e in es:
        s3.ENEMY_STATS.setdefault(e["name"], dict(atk=0, dmg=0, hp=1, def_=1, move=1, reach=1, ability=None))
    for p, w in MODEL_PROFILES.items():
        s3.PROFILES[f"diff{variant}:{p}"] = {**w, "ability": 0, "support": 0, **({"hold": 0} if variant == "B" else {})}
    heroes = [s3.Unit(name=f"h{i}", side="hero", hp=h["hp"], max_hp=h["hp"], defense=h["defense"], move=h["move"],
                      attacks=[h["attack"]], pos=-i, stun=0, immune=0, potions=1, heals=0, profile=None,
                      ability_uses=0, end=h["end"], cls="x", lost=0) for i, h in enumerate(hs)]
    enemies = [s3.Unit(name=e["name"], side="enemy", hp=e["hp"], max_hp=e["hp"], defense=e["defense"], move=e["move"],
                       attacks=[e["attack"]], pos=distance + i % 2, stun=0, immune=0, potions=0, heals=0,
                       profile=f"diff{variant}:{e['profile']}", ability_uses=0, end=1, cls=e["name"], lost=0)
               for i, e in enumerate(es)]
    stats = {"checks": 0, "potions": 0, "heals": 0, "stun_lost_turns": 0, "stuns_applied": 0,
             "enemy_actions": Counter()}
    for rnd in range(1, s3.ROUND_CAP + 1):
        for h in heroes:
            if h.hp > 0:
                s3.hero_turn(rng, h, heroes, enemies, "focus", stats, h.end)
        if all(e.hp <= 0 for e in enemies):
            return "win", rnd, sum(max(0, h.hp) for h in heroes) / sum(h.max_hp for h in heroes), stats
        for e in enemies:
            if e.hp > 0:
                s3.enemy_turn(rng, e, heroes, enemies, stats, None)
        if all(h.hp <= 0 for h in heroes):
            return "loss", rnd, 0.0, stats
    return "timeout", s3.ROUND_CAP, 0.0, stats


def run_side(args):
    sid, side, lo, hi = args
    from common import rng_for
    hs, es = matched_units(sid)
    _, _, distance = SCENARIOS[sid]
    out = []
    for r in range(lo, hi):
        if side == "engine":
            heroes = [{"id": f"h{i + 1}", "name": "H", "template_id": f"r2.{t}"} for i, t in enumerate(SCENARIOS[sid][0])]
            fr, _ = run_fight(_version(sid), heroes, focus, seed_for(EXP, sid, r))
            out.append((fr.outcome, fr.rounds, fr.hp_left, dict(fr.enemy_actions), fr.consumables))
        else:
            o, rnd, hp, st = model_fight(rng_for(f"{EXP}:{sid}:{side}", 20261217, r), hs, es, distance, side[-1])
            acts = Counter({k.split(":")[-1]: v for k, v in st["enemy_actions"].items()})
            out.append((o, rnd, hp, dict(acts), st["potions"]))
    return sid, side, out


def two_prop_p(k1, n1, k2, n2):
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2)) or 1e-12
    z = (k1 / n1 - k2 / n2) / se
    return math.erfc(abs(z) / math.sqrt(2))


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    t0 = time.time()
    chunk = 250
    jobs = [(sid, side, lo, min(n, lo + chunk)) for sid in SCENARIOS for side in ("engine", "modelA", "modelB")
            for lo in range(0, n, chunk)]
    with Pool(workers) as pool:
        parts = pool.map(run_side, jobs)
    agg: dict = {}
    for sid, side, rows in parts:
        agg.setdefault((sid, side), []).extend(rows)
    units = {sid: matched_units(sid) for sid in SCENARIOS}
    result = []
    for sid in SCENARIOS:
        row = {"scenario": sid, "units": {"heroes": units[sid][0], "enemies": units[sid][1]}}
        for side in ("engine", "modelA", "modelB"):
            rs = agg[(sid, side)]
            c = Counter(o for o, *_ in rs)
            acts = Counter()
            for *_, a, _p in rs:
                acts.update(a)
            wins = [hp for o, _, hp, *_ in rs if o == "win"]
            lo, hi = wilson(c["win"], len(rs))
            row[side] = {"n": len(rs), "win": c["win"], "loss": c["loss"], "timeout": c["timeout"],
                         "softlock": c["softlock"], "win_rate": c["win"] / len(rs), "ci": [lo, hi],
                         "rounds_mean": sum(r for _, r, *_ in rs) / len(rs),
                         "hp_left_win_mean": (sum(wins) / len(wins)) if wins else None,
                         "potions_per_fight": sum(p for *_, p in rs) / len(rs),
                         "enemy_actions": dict(acts)}
        e, a, b = row["engine"], row["modelA"], row["modelB"]
        row["p_engine_vs_A"] = two_prop_p(e["win"], e["n"], a["win"], a["n"])
        row["p_engine_vs_B"] = two_prop_p(e["win"], e["n"], b["win"], b["n"])
        result.append(row)
    (out_dir() / f"R01_diff_{EXP[-2:]}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    meta = {"experiment": EXP, "git": git_sha(), "n_per_side": n, "scenarios": list(SCENARIOS),
            "seconds": round(time.time() - t0, 1),
            "command": "backend/.venv/Scripts/python tools/balance/engine_sim/r2_s3_diff.py " + " ".join(sys.argv[1:])}
    (out_dir() / f"R01_manifest_{EXP[-2:]}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for r in result:
        print(r["scenario"], *[f"{s}={r[s]['win_rate']:.3f}[{r[s]['ci'][0]:.3f},{r[s]['ci'][1]:.3f}] rnd={r[s]['rounds_mean']:.1f}"
                               for s in ("engine", "modelA", "modelB")], f"pA={r['p_engine_vs_A']:.2g} pB={r['p_engine_vs_B']:.2g}")
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
