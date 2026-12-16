"""Invariants over many seeds: the turn always advances, nobody is locked by control forever,
replays from the same state are deterministic, rejections never change state."""

import random

from app.game.dice import CounterRng
from app.game.engine import apply
from app.game.views import hero_view

from .factory import hero, make_version

ARENA = [
    {"id": "s1", "ref": "en.stunner", "cell": {"x": 3, "y": 1}},
    {"id": "s2", "ref": "en.stunner", "cell": {"x": 3, "y": 3}},
    {"id": "g1", "ref": "en.goblin", "cell": {"x": 4, "y": 2}},
    {"id": "c1", "ref": "en.coward", "cell": {"x": 5, "y": 0}},
]


def play(seed, dice_mode="digital", steps=150):
    from .factory import start_game
    pt, ctx = start_game(make_version(ARENA), [hero("ann"), hero("bob", cls="cls.rogue")], seed=seed,
                         rng=CounterRng(), dice_mode=dice_mode, death_mode="lenient")
    rnd = random.Random(seed)
    stun_streak: dict[str, int] = {}
    last_round = pt.turn.round
    for _ in range(steps):
        if pt.outcome:
            break
        assert pt.turn.active is not None or pt.pending is not None
        if pt.pending is not None:
            p = pt.pending
            cmd = {"type": "roll", "hero": p.hero, "check_id": p.id,
                   "faces": [rnd.randint(1, p.dice_sides) for _ in range(p.dice_count)]}
        else:
            h = pt.turn.active
            assert pt.turn.side == "heroes"
            view = hero_view(pt, ctx, h)
            foes = [e for e in view["enemies"] if e["alive"]]
            me = pt.characters[h].pos.cell()
            near = [e for e in foes if max(abs(e["pos"]["x"] - me[0]), abs(e["pos"]["y"] - me[1])) <= 1]
            r = rnd.random()
            if near and r < 0.6:
                cmd = {"type": "attack", "hero": h, "target": rnd.choice(near)["id"]}
            elif view["legal_moves"] and r < 0.85:
                x, y = rnd.choice(view["legal_moves"])
                cmd = {"type": "move", "hero": h, "x": x, "y": y}
            else:
                cmd = {"type": "end_turn", "hero": h}
        before = pt.model_dump()
        out = apply(pt, cmd, ctx)
        if not out.ok:
            assert pt.model_dump() == before and out.state is pt
            cmd = {"type": "end_turn", "hero": pt.turn.active} if pt.pending is None else cmd
            out = apply(pt, cmd, ctx)
            assert out.ok, out.rejection
        # determinism: applying the same command to the same state gives the same result
        again = apply(pt, cmd, ctx)
        assert again.state.model_dump() == out.state.model_dump()
        assert [e.model_dump() for e in again.logs] == [e.model_dump() for e in out.logs]
        for e in out.logs:
            if e.kind == "check" and e.data["kind"] == "stun_exit":
                a = e.data["actor"]
                stun_streak[a] = stun_streak.get(a, 0) + 1
                assert stun_streak[a] <= ctx.ruleset.statuses.max_control_turns, "infinite stun lock"
                if e.data["success"]:
                    stun_streak[a] = 0
            if e.kind == "status_ended" and e.data["canonical"] == "stun":
                stun_streak[e.data["target"]] = 0
        assert out.state.turn.round >= last_round
        last_round = out.state.turn.round
        pt = out.state
    return pt


def test_many_seeds_turns_always_advance_and_no_infinite_control():
    rounds = []
    for seed in range(40):
        pt = play(seed)
        rounds.append(pt.turn.round)
        assert pt.outcome in (None, "defeat", "victory")
    assert max(rounds) > 3


def test_many_seeds_physical_mode():
    for seed in range(15):
        play(seed, dice_mode="physical", steps=120)


def test_auto_enemy_rounds_terminate_when_heroes_only_end_turns():
    from .factory import start_game, ok
    pt, ctx = start_game(make_version(ARENA), [hero("ann")], rng=CounterRng(), seed=3)
    for _ in range(60):
        if pt.outcome:
            break
        pt, _ = ok(pt, ctx, {"type": "end_turn", "hero": pt.turn.active})
    assert pt.outcome == "defeat" or pt.turn.active == "ann"
