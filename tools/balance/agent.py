"""Balance auto-players for the shipped campaigns (audit GPT-01/02, C-ENG-06/09; rework task §9).

One decision code, two kinds of knowledge — never mixed in one table:

* ``observable`` — decides ONLY from what the server sends a player: each living hero's own
  ``app.game.views.hero_view`` (as each player reads their own phone; the players talk at the table, so the party
  plans together), the legal moves and action sets inside it (``legal_moves``, ``actions_by_hero``,
  ``ability_options``, ``item_options``, ``interaction_options``), the dialogue as rendered for the speaker, the
  exits it shows, plus the rules of the hero's OWN abilities and carried items (a player reads their class card and
  the potion label). Unexplored cells are unknown (assumed walkable until seen), enemies and objects under the fog
  or author-hidden do not exist for it, an enemy that slipped out of sight is searched for at its last seen cell.
  No world flags, no dialogue definitions (which answer leads on, which needs an item), no future scenes.
* ``omniscient`` — a debug agent: the same code fed with ``hero_view`` of a COPY of the state where every cell is
  explored and no enemy/NPC is author-hidden, and with world flags in its «has anything changed» signature. It sees
  through the fog; its numbers are labelled ``omniscient`` and are never pooled with the observable ones.

Both send every command through the reducer (``campaign_driver.Driver.try_``); the state is never edited by hand,
nobody is moved for the players. The decisions:

* exploration: the party picks one goal (an object action, an item to take, a conversation, the nearest unexplored
  edge of the map, an exit) by distance; the hero best suited does it (a check goes to the hero with the highest
  stat for it, the one who carries a key opens), the others keep close; an exit is taken when the whole party
  stands at it; memory (tried cells, tried actions, used exits, last seen enemies) is scoped by scene;
* combat: free actions first — heal the most hurt ally with an ability or a healing item when it makes sense (no
  limit on potions; never while a check is pending — the engine refuses it anyway, §23.4–5), cleanse a debuff, a
  buff before the clash — then focus fire (the lowest-health enemy in reach, a class attack ability before the
  weapon), a ranged hero keeps out of melee when it can, a badly hurt hero steps back behind healthier companions;
* «success» of an action is counted only with a real change the table can see (an object state, an item, a quest,
  a new exit); a refused or empty action is remembered and tried again only once the world changes.

Limits (an auto-player, not a person): no long-term planning, no reading of hints in texts, dialogue answers are
tried in the order shown, no deliberate stealth. See test-results/rework/balance/method.md of a run.
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "backend", ROOT / "backend" / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.game import grid  # noqa: E402
from app.game.catalog import AbilityDef, ConsumableDef, EffectDef  # noqa: E402
from app.game.engine import log_visible  # noqa: E402
from app.game.views import hero_view  # noqa: E402
from app.game.world import CampaignVersion  # noqa: E402
from game.campaign_driver import Driver, template_hero  # noqa: E402

OBSERVABLE = "observable"
OMNISCIENT = "omniscient"
KNOWLEDGE = (OBSERVABLE, OMNISCIENT)

ACTION_ORDER = ("take", "unlock", "open", "read", "search", "use", "pull", "pick_lock", "force", "disarm", "talk")
SKIP_REASONS = {"not_available", "already_done", "already_tried", "needs_key", "condition_unmet", "needs_tool"}
FAR = 10 ** 6


class Unfinished(Exception):
    """The auto-player stops the run: neither a win nor a loss (reason code + detail)."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass
class Goal:
    kind: str                       # interact | take | talk | explore | exit
    doer: str
    target: tuple                   # interact: (oid, action, state); take: (oid, item); talk: (npc,);
    cell: tuple[int, int] | None    # explore: (cell,); exit: (transition,)
    cost: int = 0
    tries: int = 0                  # own turns spent walking to it without getting closer
    best: int = FAR
    choice: str | None = None       # a meaningful decision this goal carries (counted once, when it is done)


@dataclass
class Notes:
    decisions: Counter = field(default_factory=Counter)      # meaningful decisions by type
    actions: Counter = field(default_factory=Counter)        # commands sent by type
    rejected: Counter = field(default_factory=Counter)       # engine refusals by code
    delta_ok: int = 0                                        # world actions with a visible change
    delta_none: int = 0                                      # world actions that changed nothing visible
    steps: list[str] = field(default_factory=list)

    def note(self, s: str) -> None:
        self.steps.append(s)
        if len(self.steps) > 120:
            del self.steps[:40]


class PartyAgent:
    def __init__(self, version: CampaignVersion, templates: list[str], *, seed: int = 1, knowledge: str = OBSERVABLE,
                 heroes: list[dict] | None = None, mode: str | None = None, death_mode: str = "permadeath"):
        assert knowledge in KNOWLEDGE, knowledge
        self.knowledge = knowledge
        heroes = heroes or [template_hero(f"h{i + 1}", t, f"Герой {i + 1}") for i, t in enumerate(templates)]
        self.d = Driver(version, heroes, mode=mode or ("solo" if len(heroes) == 1 else "no_gm"), seed=seed,
                        death_mode=death_mode)
        self.ids = [h["id"] for h in heroes]
        self.adj = self.d.ctx.ruleset.combat.adjacent
        self.notes = Notes()
        self.goal: Goal | None = None
        # memory — everything keyed by scene (GPT-01)
        self.tried_cells: set[tuple[str, tuple[int, int]]] = set()
        self.done: set[tuple] = set()                 # (scene, oid, action, state[, hero]) tried
        self.refused: dict[tuple, str] = {}           # action key -> signature it was refused under
        self.unreachable: dict[tuple, str] = {}       # goal key -> signature it could not be reached under
        self.talked: dict[tuple[str, str], tuple[str, set]] = {}   # (scene, npc) -> (signature, speakers)
        self.greyed: set[tuple[str, str]] = set()     # (scene, npc): the last talk showed answers not open to us
        self.chosen: set[tuple] = set()               # (npc, node text, option) ever chosen
        self.used_exits: Counter = Counter()          # (scene, transition)
        self.exit_refused: dict[tuple, set] = {}      # (scene, transition, signature) -> heroes refused
        self.failed_gathers: Counter = Counter()
        self.last_seen: dict[tuple[str, str], tuple[int, int]] = {}   # (scene, enemy) -> cell
        self.blind_turns = 0                          # hero turns in combat without an enemy to fight
        self.hero_turns = 0
        self.stall = (None, 0)                        # (progress signature, hero turns without change)
        self._vcache: dict[str, dict] = {}
        self._vkey = -1
        self.watch: list[tuple[str, dict]] = []       # (hero, enemies it knew) at each attack — for the tests

    # ================================================================== what the agent may read
    def view(self, h: str) -> dict:
        """The one source of decisions: the server's hero view (observable) or the same view of a fully explored,
        unhidden copy (omniscient)."""
        if self._vkey != self.d.commands:
            self._vcache, self._vkey = {}, self.d.commands
        if h not in self._vcache:
            pt = self.d.pt
            if self.knowledge == OMNISCIENT:
                pt = pt.model_copy(deep=True)
                for ss in pt.scenes.values():
                    ss.explored = ["1" * len(r) for r in ss.explored]
                for ch in pt.characters.values():
                    if ch.side != "hero":
                        ch.hidden = False
            self._vcache[h] = hero_view(pt, self.d.ctx, h)
        return self._vcache[h]

    def _own_def(self, ref: str):
        """The rules of a hero's own ability or carried item (the class card, the label) — public rules text."""
        return self.d.ctx.catalog.defs.get(ref)

    def living(self, v: dict) -> list[dict]:
        return [c for c in v["heroes"] if c["alive"]]

    def any_view(self) -> dict | None:
        for h in self.ids:
            if self.d.pt.characters[h].alive:
                return self.view(h)
        return None

    # ================================================================== commands
    def send(self, cmd: dict) -> bool:
        out = self.d.try_(cmd)
        self.notes.actions[cmd["type"]] += 1
        if not out.ok:
            self.notes.rejected[out.rejection.code] += 1
            self.last_rejection = out.rejection.code
            return False
        self.d.settle()
        return True

    def my_turn(self, h: str) -> bool:
        v = self.view(h)
        return (v["outcome"] is None and v["pause"] is None and v["turn"]["active"] == h
                and v["turn"]["side"] == "heroes" and v["pending"] is None)

    def end_turn(self, h: str) -> None:
        if self.my_turn(h) and self.view(h)["world"].get("dialogue") is None:
            self.send({"type": "end_turn", "hero": h})

    # ================================================================== geometry from the view
    def dist(self, a, b) -> int:
        if a is None or b is None:
            return 0
        return grid.distance(tuple(a), tuple(b), self.adj)

    @staticmethod
    def cell(c: dict) -> tuple[int, int] | None:
        p = c["pos"]
        return None if p["x"] is None else (p["x"], p["y"])

    def space(self, v: dict, *, heroes_block: bool = False, me: str | None = None) -> grid.Space | None:
        """The map as this player knows it: walls only where explored (unexplored cells are assumed walkable),
        objects that block in their shown state, the visible characters."""
        sc = v["scene"]
        if sc is None or sc["grid"] is None:
            return None
        g = sc["grid"]
        walls = sc["terrain"]["walls"] if sc.get("terrain") else ["." * g["cols"]] * g["rows"]
        sp = grid.Space(cols=g["cols"], rows=g["rows"], mask=walls, adjacency=self.adj)
        sp.blocked_objects = {(o["x"], o["y"]) for o in v["objects"] if o.get("blocks") and o["x"] is not None}
        for c in v["enemies"] + v["npcs"] + (v["heroes"] if heroes_block else []):
            if c["alive"] and c["id"] != me and (cc := self.cell(c)) is not None and c["pos"]["scene"] == sc["id"]:
                sp.occupied.add(cc)
        return sp

    def explored(self, v: dict, c: tuple[int, int]) -> bool:
        rows = v["scene"]["explored"]
        return not rows or rows[c[1]][c[0]] == "1"

    def step_toward(self, h: str, goals: set[tuple[int, int]], *, avoid_enemies: bool = False) -> bool:
        """One legal move of ``h`` that gets closer to any of ``goals`` on the known map. False = no such move."""
        v = self.view(h)
        moves = [tuple(m) for m in v["legal_moves"]]
        me = next(c for c in v["heroes"] if c["id"] == h)
        here = self.cell(me)
        if not moves or here is None or not goals:
            return False
        for heroes_block in (False, True):
            sp = self.space(v, heroes_block=heroes_block, me=h)
            if sp is None:
                return False
            field_ = grid.distances_to(sp, goals)
            here_d = field_.get(here, FAR)
            foes = [self.cell(e) for e in v["enemies"] if e["alive"]] if avoid_enemies else []
            best = min(moves, key=lambda m: (field_.get(m, FAR),
                                             -min((self.dist(m, f) for f in foes), default=0), m[1], m[0]))
            if field_.get(best, FAR) < here_d:
                return self.send({"type": "move", "hero": h, "x": best[0], "y": best[1]})
        return False

    def move_to(self, h: str, cell: tuple[int, int]) -> bool:
        if cell is None or [cell[0], cell[1]] not in self.view(h)["legal_moves"]:
            return False
        return self.send({"type": "move", "hero": h, "x": cell[0], "y": cell[1]})

    # ================================================================== signatures and progress
    def signature(self) -> str:
        """What a player can see change: quests, what the party carries, the shown objects and exits.
        The omniscient agent also reads the world flags."""
        v = self.any_view()
        if v is None:
            return ""
        inv = sorted(i for h in self.ids if self.d.pt.characters[h].alive for i in self.view(h)["me"]["inventory"])
        sig = (v["scene"]["id"] if v["scene"] else None,
               tuple((q["id"], q.get("status"), str(q.get("goal", {}).get("done"))) for q in v["quests"]),
               tuple(inv), tuple(sorted((o["id"], o["state"], o["looted"]) for o in v["objects"])),
               tuple(sorted((e["transition"], e["condition_met"]) for e in v["exits"])))
        if self.knowledge == OMNISCIENT:
            sig += (tuple(sorted(k for k, val in self.d.pt.flags.items() if val)),)
        return repr(sig)

    def _visible_delta(self, before: str) -> bool:
        return self.signature() != before

    def _progress(self) -> None:
        v = self.any_view()
        if v is None:
            return
        sc = v["scene"]
        key = (self.signature(), sum(r.count("1") for r in (sc["explored"] if sc else [])),
               len([e for e in v["enemies"] if e["alive"]]), tuple(c["hp"] for c in v["heroes"]) if v["combat"] else ())
        last, n = self.stall
        self.stall = (key, 0) if key != last else (key, n + 1)
        if self.stall[1] > 240:
            raise Unfinished("no_progress", f"nothing visible changed for 240 hero turns in {self.d.pt.scene}")

    # ================================================================== main loop
    def play(self, max_hero_turns: int = 3000) -> dict:
        reason = detail = None
        try:
            while True:
                self.d.settle()
                if self.d.over:
                    break
                v = self.any_view()
                if v is None:
                    break
                if v["world"].get("dialogue") is not None:      # a conversation the story opened
                    self._converse(v["world"]["dialogue"]["hero"])
                    continue
                act = v["turn"]["active"]
                if act not in self.ids:
                    raise Unfinished("engine_wait", f"the game waits for {act}")
                self.hero_turns += 1
                if self.hero_turns > max_hero_turns:
                    raise Unfinished("budget", f"{max_hero_turns} hero turns")
                self._progress()
                turn = (v["round"], act)
                if v["combat"]:
                    self.combat_turn(act)
                else:
                    self.explore_turn(act)
                # end only the turn that was played: when everyone else died meanwhile, the same hero's NEXT turn
                # may already have begun, and it must be played, not passed
                w = self.view(act) if self.d.pt.characters[act].alive else None
                if w is not None and (w["round"], w["turn"]["active"]) == turn:
                    self.end_turn(act)
        except Unfinished as e:
            reason, detail = e.reason, e.detail
        except AssertionError as e:                    # the driver's own guards (a pause that never closes)
            reason, detail = "driver_guard", str(e)[:200]
        return {"outcome": self.d.pt.outcome, "unfinished": reason, "detail": detail}

    # ================================================================== free actions (heal, cleanse, buff, gear)
    def _heal_value(self, d) -> int:
        """Healing a definition does by its effect (op heal, or an effect that heals at once or over time)."""
        total = 0
        for op in getattr(d, "ops", []) or []:
            kind = getattr(op, "op", None)
            if kind == "heal":
                total += op.amount
            elif kind == "apply_effect":
                e = self._own_def(op.effect)
                if isinstance(e, EffectDef) and e.effect.heal:
                    total += e.effect.heal * max(1, e.effect.duration_turns)
        return total

    def _effect_of(self, d) -> list:
        out = []
        for op in getattr(d, "ops", []) or []:
            if getattr(op, "op", None) == "apply_effect" and isinstance(e := self._own_def(op.effect), EffectDef):
                out.append(e.effect)
        return out

    def _heal_options(self, h: str, v: dict) -> list[tuple[str, str, dict, Any]]:
        """(kind, ref, option, def) of usable heals of ``h``: abilities first, then items."""
        out = []
        for a in v["me"]["ability_options"]:
            d = self._own_def(a["id"])
            if a["usable"] and isinstance(d, AbilityDef) and not d.attack and not d.check and self._heal_value(d):
                out.append(("ability", a["id"], a, d))
        for it in v["me"]["item_options"]["carried"]:
            d = self._own_def(it["item"])
            for act in it["actions"]:
                if act["type"] == "use" and act["available"] and isinstance(d, ConsumableDef) and self._heal_value(d):
                    out.append(("item", it["item"], act, d))
        return out

    def _use(self, h: str, kind: str, ref: str, target: str | None, why: str) -> bool:
        cmd = ({"type": "use_ability", "hero": h, "ability": ref} if kind == "ability"
               else {"type": "use_item", "hero": h, "item": ref})
        if target is not None:
            cmd["target"] = target
        ok = self.send(cmd)
        if ok:
            self.notes.note(f"{h} {why} {ref} -> {target}")
        return ok

    def heal_step(self, h: str, combat: bool) -> bool:
        v = self.view(h)
        me = next(c for c in v["heroes"] if c["id"] == h)
        here = self.cell(me)
        scene = v["scene"]["id"] if v["scene"] else None
        hurt = sorted((c for c in self.living(v) if c["pos"]["scene"] == scene and c["max_hp"] - c["hp"] >= 2),
                      key=lambda c: (c["hp"] / c["max_hp"], c["id"]))
        # an ability costs nothing but its cooldown: used early; an item is spent: kept for a real need
        # (in combat at 40% or less, between fights at half or less); a risky brew only when nearly dead
        for c in hurt:
            ratio = c["hp"] / c["max_hp"]
            if ratio > (0.5 if combat else 0.75):
                break
            for kind, ref, opt, d in self._heal_options(h, v):
                tgt = opt["target"]
                rng = opt.get("range") or 0
                if kind == "item":
                    if d.risk_check is not None and ratio > 0.25:
                        continue
                    if ratio > (0.4 if combat else 0.5):
                        continue
                if tgt == "self" and c["id"] != h:
                    continue
                if tgt == "ally" and self.dist(here, self.cell(c)) > max(1, rng):
                    continue
                if tgt not in ("self", "ally", "party"):
                    continue
                target = c["id"] if tgt == "ally" else None
                if self._use(h, kind, ref, target, "лечит"):
                    if c["id"] != h:
                        self.notes.decisions["heal_ally"] += 1
                    return True
        return False

    def cleanse_step(self, h: str) -> bool:
        v = self.view(h)
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        bad = [(c, s["canonical"]) for c in self.living(v) for s in c["statuses"] if s["polarity"] == "debuff"]
        if not bad:
            return False
        opts = [("ability", a["id"], a) for a in v["me"]["ability_options"] if a["usable"]]
        opts += [("item", it["item"], act) for it in v["me"]["item_options"]["carried"] for act in it["actions"]
                 if act["type"] == "use" and act["available"]]
        for c, canon in bad:
            for kind, ref, opt in opts:
                d = self._own_def(ref)
                if getattr(d, "attack", None) or getattr(d, "check", None) or getattr(d, "risk_check", None):
                    continue
                if not any(canon in e.cleanses for e in self._effect_of(d)):
                    continue
                tgt = opt["target"]
                if tgt == "self" and c["id"] != h:
                    continue
                if tgt == "ally" and self.dist(here, self.cell(c)) > max(1, opt.get("range") or 0):
                    continue
                if self._use(h, kind, ref, c["id"] if tgt == "ally" else None, "снимает " + canon):
                    return True
        return False

    def buff_step(self, h: str) -> bool:
        """A buff before the clash: an ability without a check, or a non-risky elixir when several enemies are near.
        Only into an empty buff slot (one temporary buff at a time)."""
        v = self.view(h)
        me = next(c for c in v["heroes"] if c["id"] == h)
        here = self.cell(me)
        foes = [e for e in v["enemies"] if e["alive"]]
        if not foes:
            return False
        reach = v["me"]["movement"] + 2
        near = [e for e in foes if self.dist(here, self.cell(e)) <= reach]
        if not near:
            return False

        def free_slot(c):
            return not any(s["polarity"] == "buff" for s in c["statuses"])

        for a in v["me"]["ability_options"]:
            d = self._own_def(a["id"])
            if not a["usable"] or not isinstance(d, AbilityDef) or d.attack or d.check or self._heal_value(d):
                continue
            effs = self._effect_of(d)
            if not effs or not all(e.polarity == "buff" and e.mode in ("modifier", "periodic") for e in effs):
                continue
            if a["target"] in ("self", "party") and free_slot(me):
                if self._use(h, "ability", a["id"], None, "усиливается"):
                    return True
            elif a["target"] == "ally":
                mates = sorted((c for c in self.living(v) if free_slot(c)
                                and self.dist(here, self.cell(c)) <= max(1, a["range"] or 0)),
                               key=lambda c: (min(self.dist(self.cell(c), self.cell(e)) for e in foes), c["id"]))
                if mates and self._use(h, "ability", a["id"], mates[0]["id"], "усиливает"):
                    if mates[0]["id"] != h:
                        self.notes.decisions["buff_ally"] += 1
                    return True
        if len(near) >= 2 and free_slot(me):
            for it in v["me"]["item_options"]["carried"]:
                d = self._own_def(it["item"])
                if not isinstance(d, ConsumableDef) or d.risk_check or d.attack or self._heal_value(d):
                    continue
                effs = self._effect_of(d)
                if effs and all(e.polarity == "buff" and e.mode == "modifier" for e in effs) and d.target == "self":
                    if any(act["type"] == "use" and act["available"] for act in it["actions"]):
                        if self._use(h, "item", it["item"], None, "пьёт"):
                            return True
        return False

    def gear_step(self, h: str) -> bool:
        """Equip what is clearly better (the server tells the concrete changes)."""
        v = self.view(h)
        weights = {"defense": 2, "damage": 2, "accuracy": 1, "range": 0, "movement": 1}
        for it in v["me"]["item_options"]["carried"]:
            for act in it["actions"]:
                if act["type"] != "equip" or not act["available"]:
                    continue
                score = sum(weights.get(k, 0.5) * val for k, val in act["changes"].items())
                key = ("equip", h, it["item"], act.get("replaces"))
                if score > 0 and key not in self.done:
                    self.done.add(key)
                    if self.send({"type": "equip", "hero": h, "item": it["item"]}):
                        self.notes.note(f"{h} надевает {it['item']}")
                        return True
        return False

    # ================================================================== combat
    def _remember_enemies(self, v: dict) -> None:
        scene = v["scene"]["id"] if v["scene"] else None
        for e in v["enemies"]:
            if e["alive"] and (c := self.cell(e)) is not None:
                self.last_seen[(scene, e["id"])] = c
            else:
                self.last_seen.pop((scene, e["id"]), None)

    def _attack_options(self, h: str, v: dict) -> list[tuple[int, int, str, str | None, int]]:
        """(enemy hp, -damage, enemy id, ability or None, range) for every attack possible now."""
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        acts = v["actions_by_hero"][h]["characters"]
        out = []
        for e in v["enemies"]:
            if not e["alive"]:
                continue
            d_e = self.dist(here, self.cell(e))
            for a in v["me"]["ability_options"]:
                d = self._own_def(a["id"])
                if a["usable"] and a["target"] == "enemy" and isinstance(d, AbilityDef) and d.attack \
                        and d_e <= max(1, a["range"] or 1):
                    out.append((e["hp"], -d.attack.damage - 1, e["id"], a["id"], a["range"] or 1))
            for x in acts.get(e["id"], []):
                if x["type"] == "attack" and x["available"]:
                    out.append((e["hp"], 0, e["id"], None, x["range"]))
        return sorted(out)

    def _best_range(self, h: str, v: dict) -> int:
        rngs = [x["range"] for acts in v["actions_by_hero"][h]["characters"].values() for x in acts
                if x["type"] == "attack"]
        rngs += [a["range"] or 1 for a in v["me"]["ability_options"] if a["target"] == "enemy" and a["usable"]]
        return max(rngs, default=1)

    def _attack(self, h: str, opt) -> bool:
        hp, _, eid, ability, _ = opt
        v = self.view(h)
        self.watch.append((h, {e["id"] for e in v["enemies"]}))
        me = next(c for c in v["heroes"] if c["id"] == h)
        self.notes.note(f"[{self._scene()}] {h} ({me['hp']}/{me['max_hp']}) бьёт {eid} ({hp}) {ability or 'оружием'}")
        cmd = ({"type": "use_ability", "hero": h, "ability": ability, "target": eid} if ability
               else {"type": "attack", "hero": h, "target": eid})
        return self.send(cmd)

    def combat_turn(self, h: str) -> None:
        self._remember_enemies(self.view(h))
        for _ in range(6):                               # free actions do not end the turn (§23.4)
            if not self.my_turn(h):
                return
            if not (self.heal_step(h, True) or self.cleanse_step(h) or self.buff_step(h)):
                break
        if not self.my_turn(h):
            return
        v = self.view(h)
        me = next(c for c in v["heroes"] if c["id"] == h)
        here = self.cell(me)
        foes = [e for e in v["enemies"] if e["alive"]]
        opts = self._attack_options(h, v)
        ranged = self._best_range(h, v) >= 3
        if foes and len(opts) > 1 and len({o[2] for o in opts}) > 1:
            self.notes.decisions["focus_target"] += 1
        # a badly hurt hero steps back behind healthier companions (a party only; nothing to heal with)
        mates = [c for c in self.living(v) if c["id"] != h and c["hp"] / c["max_hp"] > 0.5]
        if foes and me["hp"] / me["max_hp"] <= 0.25 and mates and not self._heal_options(h, v):
            if self._retreat(h, v, foes):
                self.notes.decisions["retreat"] += 1
                return
        # a ranged hero keeps out of melee when it can still reach someone from the new cell
        if opts and ranged and any(self.dist(here, self.cell(e)) <= 1 for e in foes) and v["turn"]["movement_left"]:
            if self._kite(h, v, foes):
                self.notes.decisions["kite"] += 1
                v = self.view(h)
                opts = self._attack_options(h, v)
        if opts:
            self.blind_turns = 0
            self._attack(h, opts[0])
            return
        target = self._hunt_target(h, v, foes)
        if target is not None:
            moved = False
            entry = next((x for x in v["actions_by_hero"][h]["characters"].get(target[0], [])
                          if x["type"] == "attack"), None)
            if entry and entry.get("approach"):
                moved = self.move_to(h, tuple(entry["approach"]))
            elif entry and entry.get("toward"):
                moved = self.move_to(h, tuple(entry["toward"]))
            if not moved:
                rng = self._best_range(h, v)
                sp = self.space(v, me=h)
                goals = {c for c in sp.cells_within(target[1], rng) if sp.passable(c)} if sp else set()
                moved = self.step_toward(h, goals)
            if moved and self.my_turn(h):
                v = self.view(h)
                self._remember_enemies(v)
                opts = self._attack_options(h, v)
                if opts:
                    self.blind_turns = 0
                    self._attack(h, opts[0])
                    return
            if moved:
                self.blind_turns = 0
                return
        self.blind_turns += 1
        if not foes:
            self._explore_move(h)                       # search for the one that slipped out of sight
        if self.blind_turns > 60:
            raise Unfinished("combat_unreachable",
                             f"combat goes on in {self.d.pt.scene} but no enemy can be seen or reached (C-ENG-03?)")

    def _hunt_target(self, h: str, v: dict, foes: list[dict]) -> tuple[str, tuple[int, int]] | None:
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        if foes:
            e = min(foes, key=lambda e: (self.dist(here, self.cell(e)), e["hp"], e["id"]))
            return e["id"], self.cell(e)
        scene = v["scene"]["id"] if v["scene"] else None
        known = [(eid, c) for (sc, eid), c in self.last_seen.items() if sc == scene]
        for eid, c in sorted(known, key=lambda x: (self.dist(here, x[1]), x[0])):
            if self.dist(here, c) <= 1:
                self.last_seen.pop((scene, eid), None)   # not there any more
                continue
            return eid, c
        return None

    def _retreat(self, h: str, v: dict, foes: list[dict]) -> bool:
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        cells = [tuple(m) for m in v["legal_moves"]]

        def safety(c):
            return min(self.dist(c, self.cell(e)) for e in foes)
        best = max(cells, key=lambda c: (safety(c), -self.dist(here, c), c), default=None)
        if best is None or safety(best) <= safety(here):
            return False
        return self.move_to(h, best)

    def _kite(self, h: str, v: dict, foes: list[dict]) -> bool:
        rng = self._best_range(h, v)
        cells = [tuple(m) for m in v["legal_moves"]]
        ok = [c for c in cells if any(self.dist(c, self.cell(e)) <= rng for e in foes)
              and min(self.dist(c, self.cell(e)) for e in foes) >= 2]
        if not ok:
            return False
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        best = max(ok, key=lambda c: (min(self.dist(c, self.cell(e)) for e in foes), -self.dist(here, c), c))
        return self.move_to(h, best)

    # ================================================================== exploration
    def explore_turn(self, h: str) -> None:
        for _ in range(10):
            if not self.my_turn(h):
                return
            if self.heal_step(h, False) or self.cleanse_step(h) or self.gear_step(h):
                continue
            break
        for _ in range(6):
            if not self.my_turn(h) or self.d.pt.combat:
                return
            if self.goal is None or not self._goal_valid(self.goal):
                self.goal = self._pick_goal()
            g = self.goal
            if g is None:
                raise Unfinished("nothing_to_do", f"no action, conversation, unexplored edge or open exit in "
                                                  f"{self.d.pt.scene}")
            if g.kind == "exit":
                if not self._exit_turn(h, g):
                    return
                continue
            if g.doer != h:
                self._follow(h, g)
                return
            if not self._pursue(h, g):
                return

    def _alive_ids(self) -> list[str]:
        return [h for h in self.ids if self.d.pt.characters[h].alive]

    def _scene(self) -> str:
        return self.d.pt.scene or ""

    def _pick_goal(self) -> Goal | None:
        sig = self.signature()
        scene = self._scene()
        cands: list[Goal] = []
        views = {h: self.view(h) for h in self._alive_ids()}
        pos = {h: self.cell(next(c for c in views[h]["heroes"] if c["id"] == h)) for h in views}
        # object actions: grouped by (object, action) -> the best suited hero
        acts: dict[tuple, list] = {}
        takes: dict[tuple, list] = {}
        for h, v in views.items():
            objs = {o["id"]: o for o in v["objects"]}
            for oid, entry in v["actions_by_hero"][h]["objects"].items():
                o = objs.get(oid)
                if o is None:
                    continue
                for op in entry["interactions"]:
                    if op["action"] in ("close", "travel") or op.get("reason") in SKIP_REASONS \
                            or op.get("key") == "missing":
                        continue
                    key = (scene, oid, op["action"], o["state"])
                    if key in self.done or (key + (h,)) in self.done or self.refused.get(key + (h,)) == sig:
                        continue
                    if self.unreachable.get(("interact", key, h)) == sig:
                        continue
                    stat = v["me"]["effective_stats"].get(op["stat"], 0) if op["stat"] else 0
                    acts.setdefault(key, []).append((h, stat, op, (o["x"], o["y"]) if o["x"] is not None else None))
                for t in entry["take"]:
                    key = (scene, oid, t["item"])
                    if (key + (h,)) in self.done or self.unreachable.get(("take", key, h)) == sig:
                        continue
                    takes.setdefault(key, []).append((h, (o["x"], o["y"]) if o["x"] is not None else None))
        for key, who in acts.items():
            _, oid, action, state = key
            cell = who[0][3]
            h, stat, op, _ = max(who, key=lambda w: (w[1], -self.dist(pos[w[0]], cell), w[0] == self.ids[0]))
            rank = ACTION_ORDER.index(action) if action in ACTION_ORDER else len(ACTION_ORDER)
            picked = len(who) > 1 and op["kind"] == "check" and len({w[1] for w in who}) > 1
            cands.append(Goal("interact", h, (oid, action, state), cell, self.dist(pos[h], cell) * 10 + rank,
                              choice="check_doer" if picked else None))
        for key, who in takes.items():
            _, oid, item = key
            h, cell = min(who, key=lambda w: (self.dist(pos[w[0]], w[1]), w[0]))
            cands.append(Goal("take", h, (oid, item), cell, self.dist(pos[h], cell) * 10))
        # conversations
        lead = self._alive_ids()[0]
        v0 = views[lead]
        for npc in v0["npcs"]:
            if not npc["alive"]:
                continue
            if not any(x["type"] == "talk" for x in v0["actions_by_hero"][lead]["characters"].get(npc["id"], [])):
                continue
            last = self.talked.get((scene, npc["id"]))
            speakers = set() if last is None or last[0] != sig else last[1]
            if last is not None and last[0] == sig and (scene, npc["id"]) not in self.greyed:
                continue
            free = [h for h in self._alive_ids() if h not in speakers]
            if not free:
                continue
            h = free[0]
            if self.unreachable.get(("talk", (scene, npc["id"]), h)) == sig:
                continue
            cands.append(Goal("talk", h, (npc["id"],), self.cell(npc), self.dist(pos[h], self.cell(npc)) * 10 + 5))
        # the nearest unexplored edge of the map
        ex = self._frontier(lead, v0)
        if ex is not None:
            cands.append(Goal("explore", lead, (ex[1],), ex[1], 800 + ex[0]))
        # exits
        open_exits = []
        for e in v0["exits"]:
            # F20: an exit is judged per hero (the server's verdict in each hero's own view); it is open for the party
            # when some living hero meets it — that hero leads (it is the one who presses «go»)
            passers = self._passers(e["transition"])
            if not passers or e["x"] is None:
                continue
            lead_e = lead if lead in passers else passers[0]
            if self.exit_refused.get((scene, e["transition"], sig)) and \
                    set(self._alive_ids()) <= self.exit_refused[(scene, e["transition"], sig)]:
                continue
            k = (scene, e["transition"])
            if self.unreachable.get(("exit", k)) == sig:
                continue
            open_exits.append(e)
            cands.append(Goal("exit", lead_e, (e["transition"],), (e["x"], e["y"]),
                              1000 + 500 * self.used_exits[k] + self.dist(pos[lead_e], (e["x"], e["y"]))))
        if not cands:
            return None
        g = min(cands, key=lambda g: (g.cost, g.kind, str(g.target)))
        if g.kind == "exit" and len([e for e in open_exits if self.used_exits[(scene, e["transition"])] == 0]) > 1:
            g.choice = "route_choice"
        return g

    def _frontier(self, h: str, v: dict) -> tuple[int, tuple[int, int]] | None:
        """The nearest unexplored cell next to an explored floor cell that the hero could walk to (known map)."""
        sc = v["scene"]
        if sc is None or not sc["explored"]:
            return None
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        sp = self.space(v, me=h)
        if sp is None or here is None:
            return None
        field_ = grid.distances_to(sp, [here])
        rows = sc["explored"]
        best = None
        for y, row in enumerate(rows):
            for x, seen in enumerate(row):
                if seen != "0" or (self._scene(), (x, y)) in self.tried_cells or (x, y) not in field_:
                    continue
                if not any(sp.inside(n) and rows[n[1]][n[0]] == "1" for n in grid.neighbours((x, y), self.adj)):
                    continue
                if best is None or field_[(x, y)] < best[0]:
                    best = (field_[(x, y)], (x, y))
        return best

    def _goal_valid(self, g: Goal) -> bool:
        if g.kind == "explore":
            v = self.view(g.doer) if self.d.pt.characters[g.doer].alive else None
            return v is not None and not self.explored(v, g.cell) and (self._scene(), g.cell) not in self.tried_cells
        if not self.d.pt.characters[g.doer].alive:
            return False
        if g.kind == "exit":
            return any(e["transition"] == g.target[0] for e in self.view(g.doer)["exits"])
        return True

    def _drop(self, g: Goal, why: str) -> None:
        sig = self.signature()
        scene = self._scene()
        if g.kind == "interact":
            self.unreachable[("interact", (scene,) + g.target, g.doer)] = sig
        elif g.kind == "take":
            self.unreachable[("take", (scene,) + g.target, g.doer)] = sig
        elif g.kind == "talk":
            self.unreachable[("talk", (scene, g.target[0]), g.doer)] = sig
        elif g.kind == "explore":
            self.tried_cells.add((scene, g.cell))
        elif g.kind == "exit":
            self.unreachable[("exit", (scene, g.target[0]))] = sig
        self.notes.note(f"[{scene}] бросает цель {g.kind} {g.target}: {why}")
        self.goal = None

    def _walk(self, h: str, g: Goal, reach_entry: dict | None, rng: int = 1) -> bool:
        """Walk the doer one turn toward its goal: the server's own «approach/toward» cell when it gives one,
        else the known map. Gives the goal up after a few turns without getting closer."""
        v = self.view(h)
        here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
        d_now = self.dist(here, g.cell)
        if d_now < g.best:
            g.best, g.tries = d_now, 0
        else:
            g.tries += 1
        if g.tries > 4:
            self._drop(g, "не подойти")
            return False
        if reach_entry and reach_entry.get("approach") and self.move_to(h, tuple(reach_entry["approach"])):
            return True
        if reach_entry and reach_entry.get("toward") and self.move_to(h, tuple(reach_entry["toward"])):
            return True
        sp = self.space(v, me=h)
        if sp is None:
            return False
        goals = {c for c in sp.cells_within(g.cell, rng) if sp.passable(c) or c == here}
        if g.kind == "explore":
            goals = {g.cell} | goals
        if self.step_toward(h, goals):
            return True
        if not v["legal_moves"]:
            return False                                 # no movement left this turn
        g.tries += 2
        return False

    def _pursue(self, h: str, g: Goal) -> bool:
        """Work on the goal on the doer's own turn. True = the turn may go on (re-plan)."""
        v = self.view(h)
        scene = self._scene()
        if g.kind == "explore":
            here = self.cell(next(c for c in v["heroes"] if c["id"] == h))
            if self.dist(here, g.cell) <= 1:
                self.tried_cells.add((scene, g.cell))
                self.goal = None
                return True
            moved = self._walk(h, g, None)
            if self.goal is g and self.explored(self.view(h), g.cell):
                self.goal = None
            return moved and self.my_turn(h) and bool(self.view(h)["legal_moves"])
        if g.kind == "talk":
            npc = g.target[0]
            entry = next((x for x in v["actions_by_hero"][h]["characters"].get(npc, []) if x["type"] == "talk"), None)
            if entry is None:
                self._drop(g, "не с кем говорить")
                return True
            if entry["available"]:
                self._talk(h, npc)
                self.goal = None
                return True
            if entry["reason"] == "too_far":
                return self._walk(h, g, entry) and self.my_turn(h)
            return False
        oid = g.target[0]
        entry = v["actions_by_hero"][h]["objects"].get(oid)
        if entry is None:
            self.goal = None
            return True
        if g.kind == "take":
            item = g.target[1]
            t = next((x for x in entry["take"] if x["item"] == item), None)
            if t is None:
                self.goal = None
                return True
            if t["available"]:
                before = self.signature()
                ok = self.send({"type": "take_item", "hero": h, "object": oid, "item": item})
                self.done.add((scene, oid, item, h))
                self._count_delta(before, ok, f"{h} берёт {item}")
                self.goal = None
                return True
            if t["reason"] == "too_far":
                return self._walk(h, g, entry) and self.my_turn(h)
            return False
        action = g.target[1]
        op = next((x for x in entry["interactions"] if x["action"] == action), None)
        if op is None:
            self.goal = None
            return True
        if op["available"]:
            key = (scene, oid, action, g.target[2])
            before = self.signature()
            ok = self.send({"type": "interact", "hero": h, "object": oid, "action": action})
            if ok and g.choice:
                self.notes.decisions[g.choice] += 1
            if not ok:
                self.refused[key + (h,)] = before
                self.notes.note(f"[{scene}] {h} {action} {oid}: отказ {self.last_rejection}")
            else:
                self.done.add(key + (h,))
                if op["kind"] == "simple":
                    self.done.add(key)
                success = any(e.kind == "interacted" and e.data.get("object") == oid
                              and log_visible(e.audience, f"hero:{h}") for e in self.d.logs[-30:])
                self._count_delta(before, ok and success, f"{h} {action} {oid}")
            self.goal = None
            return True
        if op["reason"] == "too_far":
            return self._walk(h, g, entry) and self.my_turn(h)
        if op["reason"] == "turn_ending":
            return False
        self._drop(g, op["reason"] or "?")
        return True

    def _count_delta(self, before: str, ok: bool, what: str) -> None:
        if ok and self._visible_delta(before):
            self.notes.delta_ok += 1
            self.notes.note(f"[{self._scene()}] {what}: изменение")
        else:
            self.notes.delta_none += 1
            self.notes.note(f"[{self._scene()}] {what}: без видимого изменения")

    def _follow(self, h: str, g: Goal) -> None:
        """A companion walks with the party toward the goal (a story point «the whole party here» needs everyone),
        stopping two cells short of it — and so also clears a one-cell corridor the one who acts must pass."""
        v = self.view(h)
        doer = next((c for c in v["heroes"] if c["id"] == g.doer), None)
        me = next(c for c in v["heroes"] if c["id"] == h)
        sp = self.space(v, me=h)
        if doer is None or sp is None:
            return
        here = self.cell(me)
        aim = g.cell or self.cell(doer)
        if aim is None or self.dist(here, aim) <= 2:
            return
        goals = {c for c in sp.cells_within(aim, 2) if sp.passable(c)} or {aim}
        self.step_toward(h, goals)

    def _explore_move(self, h: str) -> None:
        v = self.view(h)
        ex = self._frontier(h, v)
        if ex is not None and not self.step_toward(h, {ex[1]}):
            self.tried_cells.add((self._scene(), ex[1]))

    # ------------------------------------------------------------------ exits
    def _passers(self, tid: str) -> list[str]:
        """F20: the living heroes whose own view says this exit's condition holds for them (``condition_met`` is
        judged for the viewing hero; ``condition_met_by`` when the view covers several heroes)."""
        out = []
        for h in self._alive_ids():
            e = next((x for x in self.view(h)["exits"] if x["transition"] == tid), None)
            if e is not None and (e.get("condition_met_by") or {}).get(h, e["condition_met"]):
                out.append(h)
        return out

    def _exit_turn(self, h: str, g: Goal) -> bool:
        """Everyone walks to the exit area; the hero whose turn it is presses it once the party stands there."""
        v = self.view(h)
        tid = g.target[0]
        e = next((x for x in v["exits"] if x["transition"] == tid), None)
        if e is None:
            self.goal = None
            return True
        scene = self._scene()
        sig = self.signature()
        me = next(c for c in v["heroes"] if c["id"] == h)
        here = self.cell(me)
        sp = self.space(v, me=h)
        point = (e["x"], e["y"])
        area = {c for c in sp.cells_within(point, 1) if grid.at_point(sp, c, point) and sp.static_free(c)
                and c not in sp.blocked_objects} if sp else set()
        at = h in e["party_near"]
        if at and not e["party_far"]:
            refused = self.exit_refused.setdefault((scene, tid, sig), set())
            if h in refused:
                return False
            mine = (e.get("condition_met_by") or {}).get(h, e["condition_met"])
            if not mine:
                # F20: this hero cannot pass (the bracelet is with another hero): it does not press a button the
                # server would refuse — it hands the turn on to a hero who can (the UI says who)
                self.notes.note(f"[{scene}] {h} не может пройти {tid}, ход передаётся: {', '.join(self._passers(tid))}")
                self.notes.decisions["exit_hand_over"] += 1
                return False
            before = self.d.pt.scene
            self.used_exits[(scene, tid)] += 1
            if self.send({"type": "travel", "hero": h, "transition": tid}):
                self.d.settle()
                if g.choice:
                    self.notes.decisions[g.choice] += 1
                self.notes.note(f"переход {tid}: {before} -> {self.d.pt.scene}")
                self.goal = None
                self.failed_gathers[tid] = 0
                return True
            self.used_exits[(scene, tid)] -= 1
            refused.add(h)
            self.notes.note(f"[{scene}] {h} не может пройти {tid}: {self.last_rejection}")
            if set(self._alive_ids()) <= refused:
                self.goal = None
            return False
        # gathering progress is measured over the whole party
        far = len(e["party_far"])
        if far < g.best:
            g.best, g.tries = far, 0
        else:
            g.tries += 1
        if g.tries > 12 * len(self._alive_ids()):
            self.failed_gathers[tid] += 1
            if self.failed_gathers[tid] >= 5:
                raise Unfinished("gather", f"the party could not gather at {tid} five times in {scene}")
            self._drop(g, "отряд не собрался у выхода")
            return False
        if at:
            # standing in the area: make room — step deeper (away from those still coming) if that is legal
            others = [self.cell(c) for c in self.living(v) if c["id"] != h and c["id"] in e["party_far"]]
            if others:
                free = [c for c in area if [c[0], c[1]] in v["legal_moves"]]
                deeper = [c for c in free if min(self.dist(c, o) for o in others) > min(self.dist(here, o) for o in others)]
                if deeper:
                    self.move_to(h, max(deeper, key=lambda c: (min(self.dist(c, o) for o in others), c)))
            return False
        goals = {c for c in area if not any(self.cell(x) == c for x in self.living(v) if x["id"] != h)} or area
        self.step_toward(h, goals)
        return False

    # ------------------------------------------------------------------ conversations
    def _talk(self, h: str, npc: str) -> None:
        sig = self.signature()
        scene = self._scene()
        last = self.talked.get((scene, npc))
        speakers = set(last[1]) if last is not None and last[0] == sig else set()
        speakers.add(h)
        self.talked[(scene, npc)] = (sig, speakers)
        self.greyed.discard((scene, npc))
        if not self.send({"type": "dialogue_start", "hero": h, "npc": npc}):
            self.notes.note(f"[{scene}] разговор {h} с {npc} не начался: {self.last_rejection}")
            return
        self._converse(h)

    def _converse(self, h: str) -> None:
        """Answer the conversation shown to ``h``: answers never chosen first (in this talk, then ever), plain
        before risky, in the order shown; leave when every answer has been heard."""
        in_talk: set[str] = set()
        scene = self._scene()
        for _ in range(30):
            v = self.view(h)
            dlg = v["world"].get("dialogue")
            if dlg is None:
                return
            if dlg.get("awaiting_check"):
                self.d.settle()
                continue
            npc = dlg["npc"]
            shown = dlg["options"]
            if any(not o.get("available") and not o.get("tried") for o in shown):
                self.greyed.add((scene, npc))
            opts = [o for o in shown if o.get("available") and not o.get("done")]
            fresh = [o for o in opts if o["id"] not in in_talk or o.get("more")]    # «go on» leads back to the rest
            if not fresh:
                break
            node = (npc, dlg.get("text") or "")

            def score(o):
                return ((node + (o["id"],)) in self.chosen, bool(o.get("risky")))
            pick = sorted(fresh, key=score)[0]
            if len([o for o in fresh if (node + (o["id"],)) not in self.chosen]) > 1:
                self.notes.decisions["dialogue_choice"] += 1
            in_talk.add(pick["id"])
            self.chosen.add(node + (pick["id"],))
            before = self.signature()
            ok = self.send({"type": "dialogue_choose", "session": dlg["session"], "step": dlg["step"],
                            "option": pick["id"]})
            self.notes.note(f"[{scene}] {h} говорит с {npc}: «{(pick.get('text') or pick['id'])[:40]}»"
                            + ("" if ok else f" (отказ {self.last_rejection})"))
            if ok and self._visible_delta(before):
                self.notes.delta_ok += 1
            if not ok:
                break
        v = self.view(h)
        dlg = v["world"].get("dialogue")
        if dlg is not None:
            if not self.send({"type": "dialogue_leave", "session": dlg["session"]}):
                raise Unfinished("dialogue_stuck", f"cannot leave the conversation with {dlg['npc']}")


# ====================================================================== metrics (read by the harness, not the agent)
def run_metrics(a: PartyAgent, result: dict) -> dict:
    """Per-run report from the engine logs and the final state (measurement only; no decision reads it)."""
    pt = a.d.pt
    scene = None
    rnd = 0
    heroes = {h: {"template": pt.characters[h].template_id, "class": pt.characters[h].class_id,
                  "alive": pt.characters[h].alive, "hp": pt.characters[h].hp, "max_hp": pt.characters[h].max_hp,
                  "damage_dealt": 0, "damage_taken": 0, "heal_given": 0, "heal_self": 0, "kills": 0,
                  "attacks": 0, "attack_hits": 0, "checks": 0, "checks_passed": 0, "abilities": 0,
                  "consumables": Counter(), "died_scene": None, "died_round": None,
                  "spectator_rounds": 0, "spectator_turns": 0} for h in a.ids}
    enemies = {cid for cid, c in pt.characters.items() if c.side == "enemy"}
    scenes: list[str] = []
    revisits = 0
    dead_at: dict[str, int] = {}
    turns_after: Counter = Counter()
    for e in a.d.logs:
        k, dd = e.kind, e.data
        if k == "scene_entered":
            scene = dd.get("scene")
            scenes.append(scene)
            if not dd.get("first", True):
                revisits += 1
        elif k == "round_started":
            rnd = dd.get("round", rnd)
            for h in dead_at:
                heroes[h]["spectator_rounds"] += 1
        elif k == "turn_started" and dd.get("character") in heroes:
            for h in dead_at:
                if h != dd["character"]:
                    turns_after[h] += 1
        elif k == "damage":
            src, tgt = dd.get("source"), dd.get("target")
            if src in heroes and tgt in enemies:
                heroes[src]["damage_dealt"] += dd.get("amount", 0)
            if tgt in heroes:
                heroes[tgt]["damage_taken"] += dd.get("amount", 0)
        elif k == "heal":
            src, tgt = dd.get("source"), dd.get("target")
            if src in heroes:
                heroes[src]["heal_self" if src == tgt else "heal_given"] += dd.get("amount", 0)
        elif k == "death":
            src, tgt = dd.get("source"), dd.get("target")
            if tgt in enemies and src in heroes:
                heroes[src]["kills"] += 1
            if tgt in heroes and dd.get("permanent", True):
                heroes[tgt]["died_scene"] = scene
                heroes[tgt]["died_round"] = rnd
                dead_at[tgt] = rnd
        elif k == "check" and dd.get("actor") in heroes:
            hh = heroes[dd["actor"]]
            if dd.get("kind") == "attack":
                hh["attacks"] += 1
                hh["attack_hits"] += bool(dd.get("success"))
            else:
                hh["checks"] += 1
                hh["checks_passed"] += bool(dd.get("success"))
        elif k == "item_used" and dd.get("hero") in heroes:
            heroes[dd["hero"]]["consumables"][dd.get("item")] += 1
        elif k == "ability" and dd.get("user") in heroes:
            heroes[dd["user"]]["abilities"] += 1
    for h, n in turns_after.items():
        heroes[h]["spectator_turns"] = n
    for hh in heroes.values():
        hh["consumables"] = dict(hh["consumables"])
    n = a.notes
    return {
        "outcome": result["outcome"], "unfinished": result["unfinished"], "detail": result["detail"],
        "party_victory": result["outcome"] == "victory",
        "all_alive": result["outcome"] == "victory" and all(h["alive"] for h in heroes.values()),
        "heroes": heroes, "last_scene": pt.scene, "scenes": list(dict.fromkeys(scenes)),
        "scene_entries": len(scenes), "map_revisits": revisits, "rounds": rnd, "hero_turns": a.hero_turns,
        "commands": a.d.commands, "actions": dict(n.actions), "rejected": dict(n.rejected),
        "decisions": dict(n.decisions), "meaningful_decisions": sum(n.decisions.values()),
        "world_actions_with_change": n.delta_ok, "world_actions_without_change": n.delta_none,
        "quests_done": sum(1 for q in pt.quests.values() if q.get("status") == "done"),
        "quests_failed": sum(1 for q in pt.quests.values() if q.get("status") == "failed"),
        "tail": n.steps[-25:],
    }
