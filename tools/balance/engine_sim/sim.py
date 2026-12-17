"""R2 real-engine research harness: drives the REAL rules-v2 reducer (backend/app/game/engine.apply).

No mocks: campaign versions are built from the core corpus (content/library/core/*.json) on the
procedural test maps (app/game/testmaps.py), the engine RNG is the production CounterRng with a
per-replica seed, enemies are auto-controlled by app/game/enemy_ai.py.

Outputs go to .night-development/2026-12-17/research/R2/ (ignored by git).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[3]
# TB_BACKEND: run against an exported backend snapshot (git archive <sha> backend/app backend/content)
# instead of the live working tree, so a concurrent engine edit cannot change a running batch.
BACKEND = Path(os.environ.get("TB_BACKEND") or (REPO / "backend"))
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
BAL = REPO / "tools" / "balance"
if str(BAL) not in sys.path:
    sys.path.insert(0, str(BAL))

from app.game import effects as fx  # noqa: E402
from app.game import grid  # noqa: E402
from app.game.catalog import (AbilityDef, ConsumableDef, EnemyDef, OpApplyEffect, OpHeal,  # noqa: E402
                              WeaponDef)
from app.game.dice import CounterRng  # noqa: E402
from app.game.engine import Actor, apply, build_context, new_playthrough  # noqa: E402
from app.game.rules import Ruleset, load  # noqa: E402
from app.game.state import Playthrough  # noqa: E402
from app.game.world import CampaignVersion, MapDef  # noqa: E402

OUT = Path(os.environ.get("TB_BALANCE_OUT") or (REPO / ".night-development" / "2026-12-17" / "research" / "R2"))
CORE = BACKEND / "content" / "library" / "core"


def out_dir() -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    return OUT


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:  # pragma: no cover
        return "unknown"


def seed_for(*parts: Any) -> int:
    """Independent, order-free seed per replica (string-keyed SHA-256)."""
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:7], "big")


# ------------------------------------------------------------------ corpus

_CORPUS: dict[str, dict] | None = None


def corpus() -> dict[str, dict]:
    """All corpus definitions by id (every status; callers filter on 'supported')."""
    global _CORPUS
    if _CORPUS is None:
        out: dict[str, dict] = {}
        for f in sorted(CORE.glob("*.json")):
            if f.name == "manifest.json":
                continue
            data = json.loads(f.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else data.get("defs", [])
            for d in items:
                out[d["id"]] = d
        _CORPUS = out
    return _CORPUS


def supported(kind: str) -> list[dict]:
    return [d for d in corpus().values() if d["kind"] == kind and d.get("status", "supported") == "supported"]


def make_version(map_def: MapDef, placements: list[dict], defs: dict[str, dict] | None = None,
                 max_heroes: int = 4, cid: str = "camp.r2") -> CampaignVersion:
    d = defs if defs is not None else {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}
    camp = {"id": cid, "name": "R2 arena", "start_scene": "arena",
            "scenes": [{"id": "arena", "map_id": map_def.id, "map_version": map_def.version, "name": "Arena",
                        "placements": placements}],
            "party": {"min_heroes": 1, "max_heroes": max_heroes}}
    return CampaignVersion.model_validate({
        "campaign_id": cid, "version": 1, "campaign": camp,
        "maps": {f"{map_def.id}@{map_def.version}": map_def.model_dump(mode="json")},
        "defs": d, "ruleset": "candidate-1", "ruleset_version": 1, "seed": 1, "content_hash": "r2"})


# ------------------------------------------------------------------ geometry helpers for policies

def dist(ctx, a, b) -> int:
    if a is None or b is None:
        return 0
    return grid.distance(a, b, ctx.ruleset.combat.adjacent)


def visible_enemies(pt: Playthrough) -> list:
    out = []
    for e in pt.enemies():
        if not e.alive or e.pos.scene != pt.scene or e.hidden:
            continue
        c = e.pos.cell()
        if c is not None and pt.scenes[pt.scene].explored and pt.scenes[pt.scene].explored[c[1]][c[0]] != "1":
            continue
        out.append(e)
    return out


def weapon_attack(ctx, ch):
    w = ch.equipped.get("weapon")
    d = ctx.catalog.defs.get(w) if w else None
    if isinstance(d, WeaponDef):
        return d.attack
    from app.game.catalog import Attack
    return Attack(name="unarmed", stat="strength", range=1, damage=ctx.ruleset.combat.unarmed_damage)


def heal_items(ctx, ch) -> list[str]:
    out = []
    for it in ch.inventory:
        d = ctx.catalog.defs.get(it)
        if isinstance(d, ConsumableDef) and d.attack is None and d.target == "self" and any(isinstance(o, OpHeal) for o in d.ops):
            out.append(it)
    return out


def usable_abilities(ctx, ch) -> list[AbilityDef]:
    out = []
    for ab in ch.abilities:
        d = ctx.catalog.defs.get(ab)
        if isinstance(d, AbilityDef) and not d.passive and ch.cooldowns.get(ab, 0) <= 0:
            out.append(d)
    return out


def is_heal_ability(d: AbilityDef) -> bool:
    return d.attack is None and any(isinstance(o, OpHeal) for o in d.ops)


def is_buff_ability(d: AbilityDef) -> bool:
    return d.attack is None and d.target == "self" and any(isinstance(o, OpApplyEffect) for o in d.ops)


# ------------------------------------------------------------------ fight runner

@dataclass
class FightResult:
    outcome: str                 # win | loss | timeout | softlock
    rounds: int
    hp_left: float               # party HP fraction (0 on loss)
    consumables: int = 0
    hero_actions: Counter = field(default_factory=Counter)
    enemy_actions: Counter = field(default_factory=Counter)
    one_shots: int = 0
    downs: int = 0
    lost_turns_control: int = 0  # hero turns spent by stun exit checks
    max_control_streak: int = 0
    phase_peak: float = 0.0      # max party-HP fraction lost inside one command (enemy phases)
    rejections: int = 0
    commands: int = 0
    checks: int = 0
    empty_turns: int = 0         # hero turns with no check/use/attack (only moves/end)
    max_empty_streak: int = 0
    first_action_round: int = 0  # round of the first meaningful hero command (0 = never)


Policy = Callable[[Playthrough, Any, str, random.Random], dict]


def all_enemies_dead(pt: Playthrough) -> bool:
    es = [e for e in pt.enemies() if e.pos.scene == pt.scene]
    return bool(es) and not any(e.alive for e in es)


def run_fight(version: CampaignVersion, heroes: list[dict], policy: Policy, seed: int, *,
              ruleset: Ruleset | None = None, round_cap: int = 40, max_commands: int = 3000,
              hooks_installers=(), mode: str = "solo", stop_when_clear: bool = True,
              log_sink: Callable[[dict, list], None] | None = None) -> tuple[FightResult, Playthrough]:
    rs = ruleset or load("candidate-1")
    ctx = build_context(version, Actor("system"), rng=CounterRng(), ruleset=rs, installers=hooks_installers)
    pt = new_playthrough(ctx, "r2", mode, seed=seed)
    out = apply(pt, {"type": "start", "heroes": heroes}, ctx)
    if not out.ok:
        raise RuntimeError(f"start rejected: {out.rejection}")
    pt = out.state
    prng = random.Random(seed ^ 0x5EED)
    res = FightResult(outcome="timeout", rounds=0, hp_left=0.0)
    total_hp = sum(h.max_hp for h in pt.hero_chars())
    streak: dict[str, int] = {}
    turn_meaningful = False
    empty_streak = 0
    last_turn_key = (pt.turn.round, pt.turn.active)
    cmd_round = pt.turn.round
    while res.commands < max_commands:
        if pt.outcome == "defeat":
            res.outcome = "loss"
            break
        if stop_when_clear and all_enemies_dead(pt):
            res.outcome = "win"
            break
        if pt.outcome == "victory":
            res.outcome = "win"
            break
        if pt.turn.round > round_cap:
            res.outcome = "timeout"
            break
        hero = pt.turn.active
        cmd_round = pt.turn.round
        if pt.pending is not None:
            p = pt.pending
            cmd = {"type": "roll", "hero": p.hero, "check_id": p.id,
                   "faces": [prng.randint(1, p.dice_sides) for _ in range(p.dice_count)]}
        elif hero is None or pt.turn.side != "heroes":
            res.outcome = "softlock"
            break
        else:
            cmd = policy(pt, ctx, hero, prng)
        before_hp = {h.id: (h.hp, h.alive) for h in pt.hero_chars()}
        out = apply(pt, cmd, ctx)
        res.commands += 1
        if not out.ok:
            res.rejections += 1
            out = apply(pt, {"type": "end_turn", "hero": hero}, ctx)
            res.commands += 1
            if not out.ok:
                res.outcome = "softlock"
                break
            cmd = {"type": "end_turn"}
        res.hero_actions[cmd["type"]] += 1
        if cmd["type"] in ("attack", "use_item", "use_ability", "interact", "revive"):
            turn_meaningful = True
            if not res.first_action_round:
                res.first_action_round = cmd_round
        if log_sink is not None:
            log_sink(cmd, out.logs)
        if cmd["type"] == "use_item":
            res.consumables += 1
        npt = out.state
        lost = 0
        for e in out.logs:
            if e.kind == "enemy_decision":
                res.enemy_actions[str(e.data.get("chosen"))] += 1
            elif e.kind == "check":
                res.checks += 1
                if e.data["kind"] == "stun_exit" and e.data["actor"] in npt.heroes:
                    a = e.data["actor"]
                    res.lost_turns_control += 1
                    streak[a] = streak.get(a, 0) + 1
                    res.max_control_streak = max(res.max_control_streak, streak[a])
            elif e.kind == "turn_started" and e.data.get("character") in npt.heroes:
                ch = npt.characters[e.data["character"]]
                if not any(s.control == "stun" for s in ch.debuffs.values()):
                    streak[ch.id] = 0
        for h in npt.hero_chars():
            hp0, alive0 = before_hp[h.id]
            lost += max(0, hp0 - h.hp)
            if alive0 and not h.alive:
                res.downs += 1
                if hp0 >= h.max_hp:
                    res.one_shots += 1
        res.phase_peak = max(res.phase_peak, lost / total_hp if total_hp else 0)
        key = (npt.turn.round, npt.turn.active)
        if key != last_turn_key and pt.turn.side == "heroes" and pt.turn.active is not None:
            if not turn_meaningful:
                res.empty_turns += 1
                empty_streak += 1
                res.max_empty_streak = max(res.max_empty_streak, empty_streak)
            else:
                empty_streak = 0
            turn_meaningful = False
        last_turn_key = key
        pt = npt
    else:
        res.outcome = "softlock"
    # round in which the deciding command was issued (the engine already rolled the round over
    # when the last enemy died at the end of a turn; counting that would add +1 vs the model)
    res.rounds = cmd_round if res.outcome in ("win", "loss") else pt.turn.round
    res.hp_left = (sum(max(0, h.hp) for h in pt.hero_chars()) / total_hp) if res.outcome == "win" else 0.0
    return res, pt


def wilson(k: int, n: int):
    from common import wilson as w
    return w(k, n)
