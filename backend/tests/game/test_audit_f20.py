"""Re-audit of 5b9ff77 (Astra), F20: «Царство теней», the garden, two heroes, the dragon armlet with Conan, Valeria's
turn. The exit to the study is judged for the hero who travels: it was correctly closed for Valeria, but the player
was only told «Условие не выполнено» — not whom to hand the turn to — and the autoplayer tried to travel with her and
learned from the refusal.

Now every hero view's exit carries ``can_pass`` (the living heroes it lets through, no item named) next to the
per-hero ``condition_met_by``; the shared display gets neither; the refusal stays the server's (state unchanged);
after handing the turn over, the armlet holder's «go» starts the real move and the party arrives in the study.
"""

from __future__ import annotations

from app.game import engine as E
from app.game.engine import Actor
from app.game.views import hero_view, public_view

from .test_audit_codex_f01_f03 import goto, shipped
from .world_factory import GM, must, refuse

ANN, BOB = Actor.player("ann"), Actor.player("bob")
VET = "hero_template.warrior.veteran"
ARMLET = "sk.obj.dragon_armlet"
EXIT = "garden_to_study"


def garden_with_armlet_on_ann():
    pt, ctx = shipped("shadow_kingdom", mode="test", heroes=(("ann", VET), ("bob", VET)))
    pt = goto(pt, ctx, "garden")
    for hid, (x, y) in (("ann", (14, 9)), ("bob", (13, 9))):
        out = E.apply(pt, {"type": "debug_teleport", "character": hid, "x": x, "y": y}, ctx.as_actor(GM))
        assert out.ok, out.rejection
        pt = out.state
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append(ARMLET)
    ss = pt.scenes["garden"]
    ss.explored = ["1" * len(row) for row in ss.explored]
    pt.turn.side, pt.turn.active, pt.turn.acted = "heroes", "bob", False
    return pt, ctx


def _exit(view):
    return next(e for e in view["exits"] if e["transition"] == EXIT)


def test_f20_the_view_says_who_can_pass_without_naming_the_item():
    pt, ctx = garden_with_armlet_on_ann()
    vb = hero_view(pt, ctx, "bob")
    e = _exit(vb)
    assert e["condition_met"] is False and e["condition_met_by"] == {"bob": False}
    assert e["can_pass"] == ["ann"]
    assert ARMLET not in str(e)                                   # the exit names a hero, never an item
    assert ARMLET not in str({k: v for k, v in vb.items() if k != "me"}.get("heroes"))
    va = hero_view(pt, ctx, "ann")
    assert _exit(va)["condition_met_by"] == {"ann": True}
    # the shared display: no per-hero verdicts at all
    pub = next(e for e in public_view(pt, ctx)["exits"] if e["transition"] == EXIT)
    assert "can_pass" not in pub and "condition_met_by" not in pub


def test_f20_valerias_travel_is_refused_by_the_server_and_nothing_changes():
    pt, ctx = garden_with_armlet_on_ann()
    out = refuse(pt, ctx, {"type": "travel", "hero": "bob", "transition": EXIT}, "condition_unmet", BOB)
    assert out.state is pt and pt.scene == "garden"


def test_f20_after_handing_the_turn_over_the_armlet_holder_leads_the_party_into_the_study():
    pt, ctx = garden_with_armlet_on_ann()
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "bob"}, BOB)
    assert pt.turn.active == "ann"
    pt, out = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": EXIT}, ANN)
    # D37: every living hero agrees — Valeria's consent completes the real move
    for _ in range(4):
        if pt.scene == "study" or pt.pause is None:
            break
        who = pt.pause.awaiting[0]
        pt, _ = must(pt, ctx, {"type": "ack", "hero": who, "accept": True}, Actor.player(who))
    assert pt.scene == "study"
    assert all(pt.characters[h].pos.scene == "study" for h in ("ann", "bob"))
