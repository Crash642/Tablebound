"""Hero balance on the real engine: the ready-made heroes' numbers at the start and seeded runs of «Чёрная башня».

The single reproducible source of the tables in docs/BALANCE.md. Nothing is modelled: the numbers come from
``app.game.engine.hero_preview`` (the code that makes a hero in a game) and the runs are the scripted player
routes of the campaign tests (``tests/game/bt_routes.py``) — the engine rolls the dice, moves the enemies and fires
the events. The routes play like a careful player: fight with the weapon, use a class ability when it helps (heal
at half health, the longest attack that reaches), sneak through the dry well when asked.

    backend/.venv/Scripts/python -X utf8 tools/balance/heroes.py                 # recommended heroes, 10 seeds
    backend/.venv/Scripts/python -X utf8 tools/balance/heroes.py --all --seeds 20
    backend/.venv/Scripts/python -X utf8 tools/balance/heroes.py --baseline      # fights without party scaling

``--baseline`` plays every encounter line regardless of party size (min_heroes ignored): the state before the
fights were scaled to the party, kept for comparison. Seeds are 3001..3000+N, the same for every hero.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

from app.game.builtin_campaigns import load_builtin, publish_builtin  # noqa: E402
from app.game import builtin_campaigns as _bc  # noqa: E402
_bc.EXTRA_DIRS[:] = [ROOT / "backend" / "tests" / "fixtures" / "campaigns"]   # measured on the regression fixtures
_bc.EXTRA_CORE_DIRS[:] = [ROOT / "backend" / "tests" / "fixtures" / "library" / "core"]
from app.game.catalog import EncounterDef  # noqa: E402
from app.game.engine import Actor, build_context, hero_preview  # noqa: E402

from game import bt_routes as routes  # noqa: E402
from game.campaign_driver import Stuck, template_hero  # noqa: E402

LEAD = "hero_template.warrior.veteran"   # the companion who leads the two-hero runs


def _run(route, version, seed: int, heroes: list[dict]) -> tuple[bool, float]:
    """(victory, health left of the rated hero «h» as a share of its maximum). The first hero leads the route."""
    try:
        d = route(version, seed=seed, heroes=heroes, abilities=True, mode="solo" if len(heroes) == 1 else "no_gm")
    except (Stuck, AssertionError):
        return False, 0.0
    h = d.hero("h")
    return d.pt.outcome == "victory", (h.hp / h.max_hp if h.alive else 0.0)


def _rate(route, version, seeds: range, make) -> str:
    wins, left = 0, 0.0
    for s in seeds:
        won, hp = _run(route, version, s, make())
        wins += won
        left += hp if won else 0.0
    return f"{wins}/{len(seeds)}" + (f" ({left / wins:.0%})" if wins else "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--all", action="store_true", help="every ready-made hero, not only the recommended ones")
    ap.add_argument("--baseline", action="store_true", help="ignore min_heroes: every encounter line fights")
    ap.add_argument("--no-runs", action="store_true", help="only the numbers at the start")
    a = ap.parse_args()
    if a.baseline:
        EncounterDef.members_for = lambda self, heroes: list(self.members)  # type: ignore[method-assign]

    version = publish_builtin(load_builtin("black_tower"))
    ctx = build_context(version, Actor(role="system"))
    defs = json.loads(version.model_dump_json())["defs"]
    ids = [t for t in version.campaign.party.hero_templates if a.all or "recommended" in defs[t].get("tags", [])]
    seeds = range(3001, 3001 + a.seeds)

    cols = ["Герой", "Подходит", "ОЗ", "Защита", "Ход", "Урон / дальность"]
    if not a.no_runs:
        cols += ["Бой в одиночку", "Скрытно в одиночку", "Бой вдвоём с ветераном"]
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for tid in ids:
        d = defs[tid]
        p = hero_preview(ctx, tid)
        fit = next((t for t in ("solo", "party") if t in d.get("tags", [])), "—")
        cells = [d["name"], fit, p["hp"], p["defense"], p["movement"], f"{p['damage']} / {p['range']}"]
        if not a.no_runs:
            solo = lambda: [template_hero("h", tid, "H")]  # noqa: E731
            duo = lambda: [template_hero("v", LEAD, "V"), template_hero("h", tid, "H")]  # noqa: E731
            cells += [_rate(routes.fight_route, version, seeds, solo), _rate(routes.sneak_route, version, seeds, solo),
                      _rate(routes.fight_route, version, seeds, duo)]
        print("| " + " | ".join(str(c) for c in cells) + " |", flush=True)
    print(f"\nseeds {seeds.start}..{seeds.stop - 1}; party scaling {'OFF (baseline)' if a.baseline else 'on'}; "
          "a cell: victories / runs (health left of the hero on a victory)")


if __name__ == "__main__":
    main()
