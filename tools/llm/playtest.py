"""A generic explorer that plays a published campaign on the REAL engine until it ends.

It knows nothing about the campaign's design: it reads only what a player could learn from the engine (objects and
their available actions, conversations, open exits, quests) and tries the most promising thing nearest to the hero:
take loose items, open/unlock/read/search/use objects, take container contents, talk to every NPC (choosing options
that start quests or pass checks first), fight what attacks, and leave through exits it has not used yet.
Every command goes through the reducer (campaign_driver.Driver); nothing is edited by hand.
"""

from __future__ import annotations

from collections import Counter

import sys
from dataclasses import dataclass, field
from pathlib import Path

from .config import BACKEND

if str(BACKEND / "tests") not in sys.path:
    sys.path.insert(0, str(BACKEND / "tests"))

from game.campaign_driver import Driver, Stuck, template_hero  # noqa: E402

from app.game.engine import interaction_options  # noqa: E402
from app.game.views import _exits  # noqa: E402
from app.game.world import CampaignVersion  # noqa: E402

ACTION_ORDER = ("take", "unlock", "open", "read", "search", "use", "pull", "pick_lock", "force", "disarm", "talk")
SKIP_REASONS = {"not_available", "already_done", "already_tried", "needs_key", "condition_unmet", "needs_tool"}


@dataclass
class Report:
    outcome: str | None = None
    steps: list[str] = field(default_factory=list)
    scenes: list[str] = field(default_factory=list)
    quests: dict = field(default_factory=dict)
    commands: int = 0
    error: str | None = None

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "scenes": self.scenes, "quests": self.quests, "commands": self.commands,
                "steps": self.steps[-80:], "error": self.error}


class Explorer:
    def __init__(self, version: CampaignVersion, template: str, *, seed: int = 1, companion: str | None = None):
        """``companion``: a second hero template that travels and fights alongside (a party of two, the no-GM mode);
        the explorer still decides only for ``hero``."""
        heroes = [template_hero("hero", template, "Странник")]
        if companion:
            heroes.append(template_hero("mate", companion, "Спутник"))
        self.d = Driver(version, heroes, mode="no_gm" if companion else "solo", seed=seed, abilities=True)
        self.tried: set[tuple] = set()
        self.talked: dict[str, str] = {}          # npc -> world signature at the last talk (talk again when it changes)
        self.chosen: set[tuple[str, str, str]] = set()  # (dialogue, node, option) ever chosen
        self.used_exits: Counter[tuple[str, str]] = Counter()   # how often each exit was taken (round-robin)
        self.tried_cells: set[tuple[int, int]] = set()
        self.rep = Report()
        self.me = "hero"        # the hero the explorer decides for; the companion takes over if «hero» falls

    # ------------------------------------------------------------------ helpers
    def _dist(self, cell) -> int:
        here = self.d.hero(self.me).pos.cell()
        if here is None or cell is None:
            return 0
        return max(abs(here[0] - cell[0]), abs(here[1] - cell[1]))

    def _note(self, s: str) -> None:
        self.rep.steps.append(f"[{self.d.pt.scene}] {s}")

    def _objects(self):
        sc = self.d.pt.scenes[self.d.pt.scene]
        return [o for o in sc.objects.values() if not o.hidden and not o.removed and o.kind == "world_object"]

    # ------------------------------------------------------------------ candidates
    def _object_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        for o in self._objects():
            opts = interaction_options(self.d.pt, self.d.ctx, self.me, o.id)
            for op in opts:
                key = (self.d.pt.scene, o.id, op["action"], o.state)
                if key in self.tried or op["action"] in ("close", "travel"):
                    continue
                if op.get("reason") in SKIP_REASONS or op.get("key") == "missing":
                    continue
                rank = ACTION_ORDER.index(op["action"]) if op["action"] in ACTION_ORDER else len(ACTION_ORDER)
                out.append((self._dist((o.x, o.y)) * 10 + rank, "interact", (o.id, op["action"], key)))
            if o.contents and not o.looted and ("take", o.id, o.state) not in self.tried:
                out.append((self._dist((o.x, o.y)) * 10, "loot", (o.id,)))
        return out

    def _explore_moves(self) -> list[tuple[int, str, tuple]]:
        """The nearest reachable floor cell nobody has seen yet (exits and objects there are still unknown)."""
        sc = self.d.pt.scenes[self.d.pt.scene]
        if not sc.explored:
            return []
        m = self.d.ctx.map_for(self.d.ctx.scene_def(self.d.pt.scene))
        here = self.d.hero(self.me).pos.cell()
        dist = self.d._dist_field({here}) if here else {}
        best = None
        for y, row in enumerate(sc.explored):
            for x, seen in enumerate(row):
                if seen == "0" and not m.is_blocked(x, y) and (x, y) in dist and (x, y) not in self.tried_cells:
                    if best is None or dist[(x, y)] < best[0]:
                        best = (dist[(x, y)], (x, y))
        return [(800 + best[0], "explore", (best[1],))] if best else []

    def _npc_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        for ch in self.d.pt.characters.values():
            if ch.side != "npc" or not ch.alive or self.talked.get(ch.id) == self._world() or ch.pos.scene != self.d.pt.scene:
                continue
            d = self.d.ctx.catalog.defs.get(ch.ref)
            if d is not None and getattr(d, "dialogues", None):
                out.append((self._dist(ch.pos.cell()) * 10 + 5, "talk", (ch.id,)))
        return out

    def _exit_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        for e in _exits(self.d.pt, self.d.ctx, "hero:hero"):
            if not e["condition_met"] or e["x"] is None:
                continue
            key = (self.d.pt.scene, e["transition"])
            out.append((1000 + 500 * self.used_exits[key] + self._dist((e["x"], e["y"])), "exit",
                        (e["transition"], (e["x"], e["y"]), key)))
        return out

    # ------------------------------------------------------------------ actions
    def _world(self) -> str:
        """What can change a conversation: flags, quests and what the hero carries."""
        pt = self.d.pt
        return repr((sorted(k for k, v in pt.flags.items() if v), sorted((q, v.get("status")) for q, v in pt.quests.items()),
                     sorted(self.d.hero(self.me).inventory)))

    def _talk(self, npc: str) -> None:
        self.talked[npc] = self._world()
        d = self.d
        ch = d.pt.characters[npc]
        d.goto(self.me, ch.pos.cell(), near=True)
        out = d.try_act(self.me, {"type": "dialogue_start", "hero": self.me, "npc": npc})
        if not out.ok:
            self._note(f"разговор с {npc} не начался: {out.rejection.code}")
            return
        chosen: set[str] = set()
        for _ in range(12):
            s = d.dialogue()
            if s is None:
                break
            ddef = d.ctx.catalog.defs[s["dialogue"]]
            node = next(n for n in ddef.nodes if n.id == s["node"])
            spec = {o.id: o for o in node.options}
            opts = [o for o in (s.get("render") or {}).get("options", []) if o.get("available") and not o.get("done")]
            if not opts:
                break

            def score(o):
                full = spec[o["id"]]
                return (o["id"] in chosen, (s["dialogue"], s["node"], o["id"]) in self.chosen,
                        not (full.ops or full.check or full.next), full.next is None)
            o = sorted(opts, key=score)[0]
            chosen.add(o["id"])
            self.chosen.add((s["dialogue"], s["node"], o["id"]))
            r = d.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": o["id"]})
            d.settle()
            self._note(f"говорит с {npc}: «{o.get('text', o['id'])[:50]}»" + ("" if r.ok else f" (отказ {r.rejection.code})"))
            if not r.ok:
                break
            if d.pt.pending is not None:          # a risky answer waits for the hero's dice
                d.settle()
        if d.dialogue() is not None:
            s = d.dialogue()
            d.try_({"type": "dialogue_leave", "session": s["id"]})
            d.settle()

    def step(self) -> bool:
        d = self.d
        d.settle()
        if d.over:
            return False
        if not d.hero(self.me).alive:
            rest = [h for h in d.living()]
            if not rest:
                return False
            self._note(f"{d.hero(self.me).name} пал — дальше ведёт {d.hero(rest[0]).name}")
            self.me = rest[0]
        if d.pt.combat:
            d.fight_step()
            return True
        if d.pt.scene not in self.rep.scenes:
            self.rep.scenes.append(d.pt.scene)
        moves = sorted(self._object_moves() + self._npc_moves() + self._explore_moves() + self._exit_moves(),
                       key=lambda m: m[0])
        if not moves:
            raise Stuck(f"nothing left to try in scene {d.pt.scene}")
        _, kind, arg = moves[0]
        try:
            self._do(kind, arg)
        except Stuck as e:                      # the target is out of reach for now: try something else
            self._note(f"недостижимо: {str(e)[:80]}")
        except AssertionError as e:             # the engine refused (a condition the hero cannot see yet)
            self._note(f"отказ движка: {str(e)[:100]}")
        return True

    def _do(self, kind: str, arg: tuple) -> None:
        d = self.d
        if kind == "interact":
            oid, action, key = arg
            self.tried.add(key)
            ok = d.interact(self.me, oid, action)
            self._note(f"{action} {oid}: {'успех' if ok else 'не вышло'}")
        elif kind == "loot":
            oid = arg[0]
            self.tried.add(("take", oid, d.obj(oid).state))
            o = d.obj(oid)
            d.goto(self.me, (o.x, o.y), near=True)
            r = d.try_act(self.me, {"type": "take_item", "hero": self.me, "object": oid, "item": None})
            self._note(f"забирает из {oid}" + ("" if r.ok else f" — отказ {r.rejection.code}"))
        elif kind == "talk":
            self._talk(arg[0])
        elif kind == "explore":
            self.tried_cells.add(arg[0])
            try:
                d.goto(self.me, arg[0], near=True, max_turns=15)
            except Stuck:
                self._note(f"не дошёл до {arg[0]}")
        else:
            tid, cell, key = arg
            self.used_exits[key] += 1
            before = d.pt.scene
            try:
                d.travel(self.me, tid, cell)
            except AssertionError as e:
                self._note(f"переход {tid} отклонён: {str(e)[:80]}")
                return
            self._note(f"переход {tid}: {before} → {d.pt.scene} (HP {d.hero('hero').hp})")

    def play(self, budget: int = 400) -> Report:
        try:
            for _ in range(budget):
                if not self.step():
                    break
            else:
                self.rep.error = "step budget exhausted"
        except Stuck as e:
            self.rep.error = f"stuck: {e}"
        except AssertionError as e:
            self.rep.error = f"engine refused: {str(e)[:300]}"
        self.rep.outcome = self.d.pt.outcome
        self.rep.quests = {q: v.get("status") for q, v in self.d.pt.quests.items()}
        self.rep.commands = self.d.commands
        return self.rep


def play(version: CampaignVersion, template: str = "hero_template.warrior.veteran", seeds: range = range(1, 4)) -> list[dict]:
    out = []
    for s in seeds:
        out.append(Explorer(version, template, seed=s).play().as_dict() | {"seed": s, "template": template})
    return out


def play_builtin(cid: str, root: Path | None = None, **kw) -> list[dict]:
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    return play(publish_builtin(load_builtin(cid, root)), **kw)
