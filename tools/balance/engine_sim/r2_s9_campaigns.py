"""R2-S9-real: pacing of the built-in campaigns (backend/content/campaigns/*) on the REAL engine.

A generic, campaign-agnostic explorer party (no scripted routes) plays each built-in campaign with the
WORLD systems installed: it acknowledges pauses, answers dialogues with a random available option,
fights visible enemies (policies.aggressive), heals when low, takes loot, tries every interaction of
every object it reaches, talks to every NPC, explores the fog frontier and travels to the least
visited neighbouring scene. Every command goes through engine.apply; rejected commands are counted
and the explorer tries its next candidate.

Pacing metrics per run: outcome, hero turns, empty turns (no attack/ability/item/interaction/loot/
dialogue/travel and no newly explored cell), longest empty streak, combat episodes and the share of
party HP lost per episode (threat peaks), decision variety (how many action categories were open at
each hero turn) and the entropy of the chosen categories.

Run: backend/.venv/Scripts/python tools/balance/engine_sim/r2_s9_campaigns.py [runs_per_campaign] [workers]
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import dist, git_sha, out_dir, seed_for, visible_enemies, wilson  # noqa: E402

EXP = "R2-S9-real-v1"
MAX_COMMANDS = 4000
MAX_ROUNDS = 400
MEANINGFUL = {"attack", "use_ability", "use_item", "interact", "take_item", "dialogue_start", "dialogue_choose",
              "travel", "revive"}


def _installers():
    try:
        from app.game.world_systems import install_all
        return (install_all,)
    except ImportError:  # pragma: no cover
        return ()


class Explorer:
    def __init__(self, ctx, rng: random.Random):
        self.ctx = ctx
        self.rng = rng
        self.tried: set = set()
        self.talked: set = set()
        self.visits: Counter = Counter()
        self.blocked_targets: set = set()
        self.idle: Counter = Counter()          # consecutive empty hero turns per scene
        self.travelled_this_turn = False

    # ------------------------------------------------------------------ helpers
    def _field(self, pt, hero, goal):
        """Walking distance to the goal (BFS over static terrain and visible blockers, the goal cell itself free)."""
        from collections import deque

        from app.game import grid
        from app.game.engine import Tx
        key = (pt.scene, goal, pt.log_seq)
        if getattr(self, "_fkey", None) == key:
            return self._f
        tx = Tx(pt, self.ctx)
        sp = tx.space(None, include_hidden=False)
        f = {goal: 0}
        q = deque([goal])
        while q:
            c = q.popleft()
            for n in grid.neighbours(c, sp.adjacency):
                if n in f or not sp.static_free(n) or n in sp.blocked_objects:
                    continue
                f[n] = f[c] + 1
                q.append(n)
        self._fkey, self._f = key, f
        return f

    def _move_toward(self, pt, hero, goal):
        from app.game.engine import legal_moves
        if pt.turn.movement_left <= 0:
            return None
        here = pt.characters[hero].pos.cell()
        moves = legal_moves(pt, self.ctx, hero)
        if not moves or here is None:
            return None
        f = self._field(pt, hero, goal)
        big = 10 ** 6
        best = min(moves, key=lambda c: (f.get(c, big), dist(self.ctx, c, here), c))
        if f.get(best, big) >= f.get(here, big):
            return None
        return {"type": "move", "hero": hero, "x": best[0], "y": best[1]}

    def _objects(self, pt):
        from app.game.catalog import WorldObjectDef
        sc = pt.scenes.get(pt.scene)
        if sc is None:
            return []
        out = []
        for oid, o in sc.objects.items():
            if o.removed or o.hidden:
                continue
            d = self.ctx.catalog.defs.get(o.ref)
            out.append((oid, o, d if isinstance(d, WorldObjectDef) else None))
        return out

    def _exits(self, pt):
        m = self.ctx.map_for(self.ctx.scene_def(pt.scene))
        pts = {p.id: p for p in m.points}
        out = []
        for t in self.ctx.version.campaign.transitions:
            if t.from_scene == pt.scene:
                p, dest = pts.get(t.from_point), t.to_scene
            elif t.two_way and t.to_scene == pt.scene:
                p, dest = pts.get(t.to_point), t.from_scene
            else:
                continue
            if p is not None:
                out.append((t.id, (p.cell.x, p.cell.y) if p.cell else None, dest))
        return out

    # ------------------------------------------------------------------ candidate commands, best first
    def candidates(self, pt, hero):
        """Returns (category, command) pairs in priority order plus the set of open categories."""
        from policies import aggressive
        from sim import heal_items
        ch = pt.characters[hero]
        here = ch.pos.cell()
        cands, open_cats = [], set()
        if visible_enemies(pt):
            open_cats.add("fight")
            low = ch.hp <= 0.4 * ch.max_hp
            pots = heal_items(self.ctx, ch) or self._any_heal(ch)
            if low and pots:
                cands.append(("item", {"type": "use_item", "hero": hero, "item": pots[0],
                                       **({} if pots[0] in heal_items(self.ctx, ch) else {"target": hero})}))
            cands.append(("fight", aggressive(pt, self.ctx, hero, self.rng)))
            return cands, open_cats
        if ch.hp < ch.max_hp * 0.5 and (heal_items(self.ctx, ch) or self._any_heal(ch)):
            open_cats.add("item")
            it = (heal_items(self.ctx, ch) or self._any_heal(ch))[0]
            cands.append(("item", {"type": "use_item", "hero": hero, "item": it,
                                   **({} if it in heal_items(self.ctx, ch) else {"target": hero})}))
        # NPCs to talk to
        from app.game.catalog import NpcDef
        for npc in pt.characters.values():
            if npc.side != "npc" or not npc.alive or npc.hidden or npc.pos.scene != pt.scene or npc.id in self.talked:
                continue
            d = self.ctx.catalog.defs.get(npc.ref)
            if not isinstance(d, NpcDef) or not d.dialogues:
                continue
            open_cats.add("talk")
            if npc.pos.cell() is None or here is None or dist(self.ctx, here, npc.pos.cell()) <= 1:
                cands.append(("talk", {"type": "dialogue_start", "hero": hero, "npc": npc.id}))
            else:
                mv = self._move_toward(pt, hero, npc.pos.cell())
                if mv:
                    cands.append(("approach", mv))
        # loot and interactions
        def _d(o):
            return 0 if o.x is None or here is None else dist(self.ctx, here, (o.x, o.y))
        for oid, o, d in sorted(self._objects(pt), key=lambda x: (_d(x[1]), x[0])):
            c = (o.x, o.y)
            near = _d(o) <= 1
            if o.contents and (o.opened or o.kind == "loose") and ("take", oid, len(o.contents)) not in self.tried:
                open_cats.add("loot")
                if near:
                    cands.append(("loot", {"type": "take_item", "hero": hero, "object": oid}))
            if d is None:
                continue
            for it in d.interactions:
                if it.action == "close":          # never useful for an explorer; avoids open/close loops
                    continue
                key = ("int", hero, pt.scene, oid, it.action, o.state)   # keys/conditions differ per hero
                if key in self.tried:
                    continue
                open_cats.add("interact")
                if near:
                    cands.append(("interact", {"type": "interact", "hero": hero, "object": oid, "action": it.action}))
                elif (pt.scene, oid) not in self.blocked_targets:
                    mv = self._move_toward(pt, hero, c)
                    if mv:
                        cands.append(("approach", mv))
                break
        # exploration of the fog frontier
        from policies import _explore
        ex = _explore(pt, self.ctx, hero)
        if ex["type"] == "move":
            open_cats.add("explore")
        # travel: least visited destination first
        exits = self._exits(pt)
        if exits and not pt.combat:
            open_cats.add("travel")
        travel = []
        can_revisit = self.idle[pt.scene] >= 2
        for tid, cell, dest in sorted(exits, key=lambda e: (self.visits[e[2]], self.rng.random())):
            if self.travelled_this_turn or (self.visits[dest] > 0 and not can_revisit):
                continue
            if cell is None or here is None or dist(self.ctx, here, cell) <= 1:
                travel.append(("travel", {"type": "travel", "hero": hero, "transition": tid}))
            else:
                mv = self._move_toward(pt, hero, cell)
                if mv:
                    travel.append(("to_exit", mv))
        local_left = any(k in ("talk", "loot", "interact", "approach") for k, _ in cands)
        if local_left:
            cands += [("explore", ex)] if ex["type"] == "move" else []
            cands += travel
        else:
            unvisited_exit = any(self.visits[d] == 0 for _, _, d in exits)
            if unvisited_exit or ex["type"] != "move":
                cands += travel
                cands += [("explore", ex)] if ex["type"] == "move" else []
            else:
                cands += [("explore", ex)] + travel
        cands.append(("end", {"type": "end_turn", "hero": hero}))
        return cands, open_cats

    def _any_heal(self, ch):
        from app.game.catalog import ConsumableDef, OpHeal
        return [it for it in ch.inventory
                if isinstance(self.ctx.catalog.defs.get(it), ConsumableDef)
                and any(isinstance(o, OpHeal) for o in self.ctx.catalog.defs[it].ops)]

    def mark(self, pt, cat, cmd):
        if cmd["type"] == "interact":
            o = pt.scenes[pt.scene].objects[cmd["object"]]
            self.tried.add(("int", cmd["hero"], pt.scene, cmd["object"], cmd["action"], o.state))
        elif cmd["type"] == "take_item":
            o = pt.scenes[pt.scene].objects[cmd["object"]]
            self.tried.add(("take", cmd["object"], len(o.contents)))
        elif cmd["type"] == "dialogue_start":
            self.talked.add(cmd["npc"])


def _explored_count(pt):
    return sum(row.count("1") for sc in pt.scenes.values() for row in (sc.explored or []))


def run_campaign(args):
    cid, r, n_heroes = args
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from app.game.dice import CounterRng
    from app.game.engine import Actor, apply, build_context, new_playthrough
    from app.game.rules import load
    b = load_builtin(cid)
    v = publish_builtin(b)
    seed = seed_for(EXP, cid, n_heroes, r)
    rng = random.Random(seed)
    templates = list(b.campaign.party.hero_templates)
    n_heroes = max(b.campaign.party.min_heroes, min(n_heroes, b.campaign.party.max_heroes))
    picks = rng.sample(templates, n_heroes)
    ctx = build_context(v, Actor("system"), rng=CounterRng(), ruleset=load(b.campaign.ruleset),
                        installers=_installers())
    pt = new_playthrough(ctx, "s9", "solo", seed=seed)
    out = apply(pt, {"type": "start", "heroes": [{"id": f"h{i + 1}", "name": f"H{i + 1}", "template_id": t}
                                                  for i, t in enumerate(picks)],
                     "dice_mode": "digital", "death_mode": "permadeath"}, ctx)
    if not out.ok:
        return {"campaign": cid, "run": r, "error": f"start rejected: {out.rejection}"}
    pt = out.state
    ex = Explorer(ctx, rng)
    ex.visits[pt.scene] += 1
    total_hp = sum(h.max_hp for h in pt.hero_chars())
    m = Counter()
    chosen = Counter()
    variety = []
    empty_streak = max_empty = 0
    episodes, ep_loss = [], None
    outcome = "timeout"
    while m["commands"] < MAX_COMMANDS:
        if pt.outcome is not None:
            outcome = "victory" if pt.outcome == "victory" else pt.outcome
            break
        if pt.turn.round > MAX_ROUNDS:
            break
        dlg = (pt.world.get("dialogue") or {}).get("active")
        if dlg and not dlg.get("awaiting_check"):
            opts = [o["id"] for o in dlg.get("render", {}).get("options", []) if o.get("available")]
            cmd = ({"type": "dialogue_choose", "session": dlg["id"], "step": dlg["step"], "option": rng.choice(opts)}
                   if opts else {"type": "dialogue_leave", "session": dlg["id"]})
            o2 = apply(pt, cmd, ctx)
            m["commands"] += 1
            if not o2.ok:
                o2 = apply(pt, {"type": "dialogue_leave", "session": dlg["id"]}, ctx)
                m["commands"] += 1
                m["rejections"] += 1
                if not o2.ok:
                    outcome = "softlock:dialogue"
                    break
            pt = o2.state
            chosen["dialogue"] += 1
            continue
        if pt.pause is not None:
            who = pt.pause.awaiting[0] if pt.pause.awaiting else None
            o2 = apply(pt, {"type": "ack", "hero": None if who == "gm" else who, "accept": True}, ctx)
            m["commands"] += 1
            if not o2.ok:
                outcome = f"softlock:pause:{pt.pause.kind}"
                break
            pt = o2.state
            m["pauses"] += 1
            continue
        if pt.pending is not None:
            p = pt.pending
            o2 = apply(pt, {"type": "roll", "hero": p.hero, "check_id": p.id,
                            "faces": [rng.randint(1, p.dice_sides) for _ in range(p.dice_count)]}, ctx)
            m["commands"] += 1
            pt = o2.state if o2.ok else pt
            continue
        hero = pt.turn.active
        if hero is None or pt.turn.side != "heroes":
            outcome = "softlock:no_actor"
            break
        turn_key = (pt.turn.round, hero)
        ex.travelled_this_turn = False
        scene_at_start = pt.scene
        meaningful = False
        explored0 = _explored_count(pt)
        guard = 0
        while pt.turn.active == hero and (pt.turn.round, hero) == turn_key and pt.outcome is None \
                and pt.pause is None and pt.pending is None and guard < 30:
            if (pt.world.get("dialogue") or {}).get("active"):
                break
            guard += 1
            cands, open_cats = ex.candidates(pt, hero)
            if guard == 1:
                variety.append(len(open_cats))
            done = False
            for cat, cmd in cands[:12]:
                scene0 = pt.scene
                hp0 = sum(max(0, h.hp) for h in pt.hero_chars())
                o2 = apply(pt, cmd, ctx)
                m["commands"] += 1
                ex.mark(pt, cat, cmd)
                if not o2.ok:
                    m["rejections"] += 1
                    m[f"rej:{cmd['type']}:{o2.rejection.code}"] += 1
                    if cat == "approach" and cmd["type"] == "move":
                        continue
                    continue
                npt = o2.state
                chosen[cat] += 1
                if cmd["type"] in MEANINGFUL:
                    meaningful = True
                if npt.scene != scene0:
                    ex.travelled_this_turn = True
                    ex.visits[npt.scene] += 1
                    m["travels"] += 1
                for e in o2.logs:
                    if e.kind == "combat_started":
                        ep_loss = 0
                        m["fights"] += 1
                    elif e.kind == "combat_ended" and ep_loss is not None:
                        episodes.append(ep_loss / total_hp)
                        ep_loss = None
                    elif e.kind == "event_triggered" or e.kind == "event":
                        m["events"] += 1
                hp1 = sum(max(0, h.hp) for h in npt.hero_chars())
                if ep_loss is not None:
                    ep_loss += max(0, hp0 - hp1)
                pt = npt
                done = True
                break
            if not done:
                o2 = apply(pt, {"type": "end_turn", "hero": hero}, ctx)
                m["commands"] += 1
                if not o2.ok:
                    outcome = "softlock:end_turn"
                    break
                pt = o2.state
        if outcome.startswith("softlock"):
            break
        if _explored_count(pt) > explored0:
            meaningful = True
        m["hero_turns"] += 1
        ex.idle[scene_at_start] = 0 if meaningful else ex.idle[scene_at_start] + 1
        if meaningful:
            empty_streak = 0
        else:
            m["empty_turns"] += 1
            empty_streak += 1
            max_empty = max(max_empty, empty_streak)
    else:
        outcome = "command_cap"
    if ep_loss is not None:
        episodes.append(ep_loss / total_hp)
    tot = sum(chosen.values()) or 1
    entropy = -sum(c / tot * math.log2(c / tot) for c in chosen.values() if c)
    return {"campaign": cid, "run": r, "heroes": picks, "outcome": outcome, "rounds": pt.turn.round,
            "scenes_visited": len(ex.visits), "scenes_total": len(v.campaign.scenes),
            "hero_turns": m["hero_turns"], "empty_turns": m["empty_turns"], "max_empty_streak": max_empty,
            "fights": m["fights"], "episode_hp_loss": [round(x, 3) for x in episodes],
            "variety_mean": round(sum(variety) / len(variety), 3) if variety else 0,
            "choice_entropy_bits": round(entropy, 3), "chosen": dict(chosen), "commands": m["commands"],
            "rejections": m["rejections"], "pauses": m["pauses"], "travels": m["travels"],
            "rejection_codes": {k[4:]: v for k, v in m.items() if k.startswith("rej:")}}


def main():
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    from app.game.builtin_campaigns import builtin_ids
    t0 = time.time()
    jobs = [(cid, r, 1 + r % 2) for cid in builtin_ids() for r in range(runs)]
    with Pool(workers) as pool:
        rows = pool.map(run_campaign, jobs)
    R = out_dir()
    with open(R / "R06_s9_runs.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {}
    for cid in builtin_ids():
        rs = [x for x in rows if x["campaign"] == cid and "error" not in x]
        if not rs:
            summary[cid] = {"error": [x.get("error") for x in rows if x["campaign"] == cid][:1]}
            continue
        oc = Counter(x["outcome"] for x in rs)
        eps = sorted(e for x in rs for e in x["episode_hp_loss"])
        turns = sum(x["hero_turns"] for x in rs) or 1
        summary[cid] = {"runs": len(rs), "outcomes": dict(oc),
                        "victory_ci": [round(c, 3) for c in wilson(oc.get("victory", 0), len(rs))],
                        "hero_turns_mean": round(turns / len(rs), 1),
                        "empty_turn_share": round(sum(x["empty_turns"] for x in rs) / turns, 3),
                        "max_empty_streak_p95": sorted(x["max_empty_streak"] for x in rs)[int(0.95 * (len(rs) - 1))],
                        "max_empty_streak_max": max(x["max_empty_streak"] for x in rs),
                        "fights_mean": round(sum(x["fights"] for x in rs) / len(rs), 2),
                        "episode_loss_p50": eps[len(eps) // 2] if eps else None,
                        "episode_loss_p95": eps[int(0.95 * (len(eps) - 1))] if eps else None,
                        "variety_mean": round(sum(x["variety_mean"] for x in rs) / len(rs), 2),
                        "entropy_bits_mean": round(sum(x["choice_entropy_bits"] for x in rs) / len(rs), 2),
                        "scenes_visited_mean": round(sum(x["scenes_visited"] for x in rs) / len(rs), 2),
                        "scenes_total": rs[0]["scenes_total"],
                        "rejections_per_run": round(sum(x["rejections"] for x in rs) / len(rs), 1)}
    (R / "R06_s9_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    meta = {"experiment": EXP, "git": git_sha(), "runs_per_campaign": runs, "campaigns": builtin_ids(),
            "seconds": round(time.time() - t0, 1),
            "command": "backend/.venv/Scripts/python tools/balance/engine_sim/r2_s9_campaigns.py " + " ".join(sys.argv[1:])}
    (R / "R06_manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
