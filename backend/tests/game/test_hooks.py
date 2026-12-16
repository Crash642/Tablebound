"""Extension points the WORLD modules (events/quests/dialogue/narrative/triggers) will use."""

from typing import Literal

from app.game.engine import Actor, Cmd, Hooks, StepSignal, apply
from app.game.state import Pause

from .factory import hero, kinds, make_version, ok, rejected, start_game
from app.game.engine import build_context, new_playthrough
from app.game.rules import BUILTIN
from app.game.dice import ScriptedRng


class NarrateCmd(Cmd):
    type: Literal["test_narrate"] = "test_narrate"
    text_id: str


def installer(h: Hooks) -> None:
    def narrate(tx, cmd):
        tx.pt.pause = Pause(kind="narrative", id=cmd.text_id, awaiting=list(tx.pt.heroes))
        tx.log("narrate", "all", text_id=cmd.text_id)

    def resolve(tx, pause, accepted):
        tx.pt.world.setdefault("heard", []).append(pause.id)

    def area_trigger(tx, ch, cell):
        if cell == (3, 2):
            tx.log("trigger", "all", at=list(cell))
            return StepSignal(stop=True, reason="area_trigger")
        return None

    def on_round(tx, round):
        tx.pt.events["rounds_seen"] = tx.pt.events.get("rounds_seen", 0) + 1

    def quest_op(tx, op, source, primary, origin):
        tx.pt.quests[op.quest] = {"status": "active", "by": origin}

    h.register_command(NarrateCmd, narrate, allowed_in_pause=False)
    h.pause_resolvers["narrative"] = resolve
    h.move_step.append(area_trigger)
    h.on("round_started", on_round)
    h.op_handlers["start_quest"] = quest_op


def world_game():
    lever = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "mechanism",
             "interactions": [{"action": "pull", "ops": [{"op": "start_quest", "quest": "q.find"}]}]}
    v = make_version([{"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}}], extra_defs=[lever])
    ctx = build_context(v, Actor("system"), rng=ScriptedRng(), ruleset=BUILTIN, installers=[installer])
    pt = new_playthrough(ctx, "p", "no_gm", seed=1)
    pt = apply(pt, {"type": "start", "heroes": [hero("ann"), hero("bob")]}, ctx).state
    return pt, ctx


def test_custom_command_and_pause_resolution():
    pt, ctx = world_game()
    pt, _ = ok(pt, ctx, {"type": "test_narrate", "text_id": "intro"})
    assert pt.pause.kind == "narrative"
    rejected(pt, ctx, {"type": "end_turn", "hero": "ann"}, "paused")
    pt, _ = ok(pt, ctx, {"type": "ack", "hero": "ann"})
    pt, _ = ok(pt, ctx, {"type": "ack", "hero": "bob"})
    assert pt.pause is None and pt.world["heard"] == ["intro"] and pt.turn.active == "ann"


def test_move_step_trigger_stops_movement_and_op_override_and_listener():
    pt, ctx = world_game()
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert pt.characters["ann"].pos.cell() == (3, 2) and "trigger" in kinds(out)
    assert next(e for e in out.logs if e.kind == "moved").data["stopped"] == "area_trigger"
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"})
    assert pt.quests["q.find"] == {"status": "active", "by": "lever"}
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": "bob"})
    assert pt.events["rounds_seen"] == 1


def test_core_command_types_cannot_be_overridden():
    import pytest

    class Bad(Cmd):
        type: Literal["move"] = "move"

    with pytest.raises(ValueError):
        Hooks().register_command(Bad, lambda tx, c: None)


def test_unsupported_mechanic_rejects_instead_of_fake_success():
    bad = {"id": "pot.area", "kind": "consumable", "name": "Cloud", "target": "area",
           "ops": [{"op": "damage", "amount": 1, "target": "area"}]}
    v = make_version(extra_defs=[bad])
    pt, ctx = start_game(v, [hero("ann")])
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("pot.area")
    rejected(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.area"}, "unsupported_mechanic")
