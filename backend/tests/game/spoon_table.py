"""What everybody sees: a walk (``spoon_walk``) that looks at the shared table after every command, line by line.
The scene is a prepared state (``jump``); every answer, move and turn in it is an ordinary command of a player."""
from __future__ import annotations

import json
from functools import lru_cache

from app.game import stage
from app.game.engine import Tx, _enter_scene
from app.game.views import hero_view, public_view
from game.spoon_party import edition
from game.spoon_walk import Walk


@lru_cache(maxsize=1)
def body() -> dict:
    return json.loads(edition().model_dump_json())


def shown(pt, ctx, hero=None) -> dict:
    """The view of the table (or of one hero's phone) with its looks, exactly as the server sends it."""
    v = hero_view(pt, ctx, hero) if hero else public_view(pt, ctx)
    return stage.dress(v, json.loads(pt.model_dump_json()), body(), "hero" if hero else "public", None)


class Table(Walk):
    """``frames``: one record for every line that opened and for every change of the picture between the lines."""

    def __init__(self, scene, *flags, size=1, seed=3, everything=True, halt=None, **kw):
        self.frames, self.watch, self.halt = [], False, halt        # ``halt``: from this fact on nothing is read by itself
        super().__init__(size, seed=seed, **kw)
        self.leave()
        self.settle()
        for f in flags:
            self.pt.flags[f] = True
        tx = Tx(self.pt, self.ctx)
        _enter_scene(tx, scene, "in")
        if everything:                  # a look round the whole map, as the reference cases have it; else what the server opens
            ss = self.pt.scenes[scene]
            ss.explored = ["1" * len(row) for row in ss.explored]
        self.logs.extend(tx.logs)
        self.watch = True
        self.look()
        self.settle()

    def settle(self):
        while self.pt.pause and not self.over and not (self.halt and self.pt.flags.get(self.halt)):
            self.read()

    def read(self):
        """Acknowledge the open line, by everybody."""
        play = self.pt.pause.data.get("play")
        while self.pt.pause and self.pt.pause.data.get("play") == play:
            self.do({"type": "ack", "hero": self.pt.pause.awaiting[0], "accept": True, "pause": self.pt.pause.id})

    def do(self, cmd):
        out = super().do(cmd)
        if self.watch:
            self.look()
        return out

    def ref(self):
        """The script's own name of the open line (the GM's; no player's screen gets it)."""
        p, d = self.pt.pause, self.dialogue()
        return p.data.get("ref") if p is not None and p.kind == "narrative" else f"d:{d['dialogue']}#{d['node']}" if d else None

    def look(self):
        v = shown(self.pt, self.ctx)
        s = v["scene"]
        now = {"scene": s["id"], "look": tuple(s.get("look") or ()), "score": s.get("score"),
               "who": frozenset(c["id"].split(".", 1)[1] for c in v["npcs"]),
               "foes": sum(e["alive"] for e in v["enemies"]), "exits": frozenset(e["point"] for e in v["exits"] if e["condition_met"]),
               "tasks": tuple((q["name"], q["status"]) for q in v["quests"])}
        play = (v["pause"] or {}).get("play")
        if not self.frames or self.frames[-1]["now"] != now or self.frames[-1]["play"] != play:
            self.frames.append({"ref": self.ref(), "play": play, "now": now, "view": v})

    def at(self, ref):
        """What the table showed while this line stood open (the last time it did)."""
        return next(f["now"] for f in reversed(self.frames) if f["ref"] == ref)

    def heard(self, prefix=""):
        """Every line that opened, in the order of the story."""
        out, plays = [], set()
        for f in self.frames:
            if f["ref"] and f["play"] and f["play"] not in plays and f["ref"].startswith(prefix):
                plays.add(f["play"])
                out.append(f["ref"])
        return out

    @property
    def now(self):
        return self.frames[-1]["now"]


# ------------------------------------------------------------------ the two scenes and the ways through them
UP = ("braidout", "access")                          # how the party stands at the foot of the hill
PASS = "guard:hit guard:strike "
BREAK = "yav:hey pot:board +t4 pot:knock +t5 pot:find +t7 pot:call +lastring"
DEAL = "pool:hail pool:deal "
WHEEL = DEAL + "pool:t1 pool:p1 "
KNOT = DEAL + "pool:t2 pool:p2 mom:warn mom:push "
WAYS = {                                             # name: scene, facts behind the party, steps
    "seven": ("hill", UP + ("trust",), PASS + "yav:hey +lastring"),
    "stay": ("hill", UP + ("trust",), PASS + BREAK),
    "leave": ("hill", UP, PASS + BREAK),
    "jerk": ("hill", UP + ("trust", "ate"), PASS + BREAK),
    "washed": ("hill", UP + ("trust", "ate"), PASS + BREAK.replace("pot:board", "pot:board bucket:take +t2 pot:wash")),
    "bypass": ("mill", ("remorse", "resolve"), WHEEL + "lever:see lever:hook wheel:calm lever:turn pool:pay"),
    "force": ("mill", ("catahead",), WHEEL + "wheel:force pool:pay"),
    "serve_k": ("mill", (), WHEEL + "wheel:force*"),
    "serve_f": ("mill", ("resolve", "remorse"), DEAL + "pool:terms pool:t1 pool:p1 lever:see lever:hook wheel:calm*"),
    "serve_both": ("mill", ("resolve", "remorse"), WHEEL + "wheel:force*"),
    "loop": ("mill", (), KNOT + "stone:good"),
    "hair": ("mill", (), KNOT + "stone:ill"),
}


def way(name, stop=None, **kw):
    """Walk one of the ways, or only to the step ``stop`` (not taken)."""
    scene, flags, steps = WAYS[name]
    steps = steps.split()
    return Table(scene, *flags, **kw).walk(" ".join(steps if stop is None else steps[:steps.index(stop)]))
