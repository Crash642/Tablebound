"""A party of the Seventh Spoon driven by the ordinary commands, for the tests of its present edition."""
from __future__ import annotations

from functools import lru_cache
from unittest import mock

from app.game.builtin_campaigns import load_builtin, publish_builtin
from game.campaign_driver import Driver, template_hero

CID = "witches_spoon"


@lru_cache(maxsize=1)
def edition():
    """The campaign as it is published. The long search of dead ends is a check of its own
    (``test_campaigns_install``): here it would only be repeated before every file of tests."""
    with mock.patch("app.game.publish.validate_campaign", return_value=[]):
        return publish_builtin(load_builtin(CID))


class Dice:
    """High or low faces on demand; ``faces``: what comes first."""

    def __init__(self):
        self.low, self.faces = False, []

    def draw(self, seed, cursor, lo, hi):
        if self.faces:
            return max(lo, min(hi, self.faces.pop(0)))
        return lo if self.low else hi


class Party(Driver):
    def __init__(self, size=1, mode=None, death="permadeath", heroes=("vityaz", "lovchiy", "znahar"), dice=None, read=True):
        self.dice, self.lines = dice or Dice(), []
        party = [template_hero(i, "sp.hero." + h) for i, h in zip("abc", heroes)]
        super().__init__(edition(), party[:size], mode=mode or ("solo" if size == 1 else "no_gm"), death_mode=death, rng=self.dice)
        if read:
            self.settle()

    def settle(self):
        """Read on: every narration that waits is acknowledged by everybody."""
        while self.pt.pause and not self.over:
            p = self.pt.pause
            who = p.awaiting[0]
            self.do({"type": "ack", "hero": None if who == "gm" else who, "accept": True, "pause": p.id,
                     **({"proposal": p.data["proposal"]} if p.kind == "transition" else {})})

    def told(self):
        texts = self.ctx.version.campaign.texts
        return [texts[e.data["text_id"]] for e in self.logged("narrative") if e.data.get("text_id") in texts]

    def reload(self):
        self.pt = type(self.pt).model_validate_json(self.pt.model_dump_json())

    def contact(self, name, scene=None):
        return self.pt.characters.get(f"{scene or self.pt.scene}.{name}")

    def here(self):
        return {c.placement for c in self.pt.characters.values() if c.side == "npc" and c.pos.scene == self.pt.scene}

    def node(self):
        return (self.dialogue() or {}).get("node")

    def choices(self):
        s = self.dialogue()
        return {o["id"] for o in s["render"]["options"] if o["available"]} if s else set()

    def select(self, option, read=True):
        assert option in self.choices(), (option, self.choices())
        s = self.dialogue()
        self.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": option})
        if read:
            self.settle()

    def forward(self):
        """Read on while the only answer is «Дальше»."""
        while len(ids := self.choices()) == 1 and (only := next(iter(ids))).startswith("n_"):
            self.select(only)

    def leave(self):
        if s := self.dialogue():
            self.do({"type": "dialogue_leave", "session": s["id"]})

    def open(self, hero, name, read=True):
        self.leave()
        target = self.contact(name)
        assert self.goto(hero, target.pos.cell(), near=True), name
        self.leave()
        self.act(hero, {"type": "dialogue_start", "hero": hero, "npc": target.id})
        if read:
            self.forward()
        return self.choices()

    def jump(self, scene, *flags, off=(), at=None):
        """Stand in a scene as if the party had just come there, with these facts behind it (a prepared state, not a
        proof of the way to it)."""
        from app.game.engine import Tx, _enter_scene
        self.leave()
        self.settle()
        for f in flags:
            self.pt.flags[f] = True
        for f in off:
            self.pt.flags.pop(f, None)
        tx = Tx(self.pt, self.ctx)
        _enter_scene(tx, scene, at or "in")
        self.logs.extend(tx.logs)
        self.settle()
