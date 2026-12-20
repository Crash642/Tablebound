"""LEGACY hero balance on the shipped campaigns with the old explorer of tools/llm/playtest.py. That explorer is
OMNISCIENT (it reads objects and enemies under the fog, dialogue definitions and flags — audit GPT-02/C-ENG-06) and
heals only with two potion families (C-ENG-09); its tables are kept for comparison with earlier reports only. The
balance matrix with the player-observable agent is tools/balance/matrix.py.

Every ready-made hero plays every shipped story campaign alone on the REAL engine (every command through the
reducer), over several seeds. ``--companion`` measures a hero in a party of two (the companion fights and travels,
the explorer decides for the hero).

    python tools/balance/campaigns.py [--seeds 3] [--heroes id,id] [--campaigns id,id] [--out file.json]

Prints a table (wins / runs, scenes reached, where heroes fell) and writes the raw runs as JSON.
The explorer is a simple player (no retreat, no kiting): its win rate is a floor for a person, not a target.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

PARTY = ROOT / "tools" / "llm" / "plans" / "party.json"
CAMPAIGNS = ("witches_spoon", "shadow_kingdom")


def _one(job: tuple[str, str, int, int, str]) -> dict:
    cid, template, seed, budget, companion = job
    try:
        return _play(cid, template, seed, budget, companion)
    except Exception as e:                      # one broken run is a finding, not the end of the matrix
        return {"campaign": cid, "template": template, "companion": companion, "seed": seed, "outcome": None,
                "error": f"{type(e).__name__}: {e}"[:300], "scenes": [], "last_scene": None, "hp": 0, "max_hp": 0,
                "commands": 0, "quests_done": 0, "mate_alive": False, "crashed": True}


def _play(cid: str, template: str, seed: int, budget: int, companion: str) -> dict:
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from tools.llm import playtest
    version = publish_builtin(load_builtin(cid))
    e = playtest.Explorer(version, template, seed=seed, companion=[c for c in companion.split(",") if c] or None)
    r = e.play(budget)
    hero = e.d.hero("hero")
    mate = e.d.hero("mate") if "mate" in e.d.pt.heroes else None
    return {"campaign": cid, "template": template, "companion": companion, "seed": seed,
            "hero_alive": hero.alive, "mate_alive": bool(mate and mate.alive), "outcome": r.outcome, "error": r.error,
            "scenes": r.scenes, "last_scene": e.d.pt.scene, "hp": hero.hp, "max_hp": hero.max_hp,
            "commands": r.commands, "quests_done": sum(1 for v in r.quests.values() if v == "done"), "crashed": False}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--heroes", default="")
    ap.add_argument("--campaigns", default=",".join(CAMPAIGNS))
    ap.add_argument("--budget", type=int, default=1500)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--companion", default="", help="hero templates playing alongside, comma-separated (a party)")
    ap.add_argument("--out", default="")
    ap.add_argument("--table", default="", help="print the table of a saved --out file instead of playing")
    a = ap.parse_args()
    if a.table:
        runs = json.loads(Path(a.table).read_text(encoding="utf-8"))
        heroes = list(dict.fromkeys(r["template"] for r in runs))
        camps = list(dict.fromkeys(r["campaign"] for r in runs))
        a.companion = runs[0].get("companion", "") if runs else ""
    else:
        heroes = [h for h in a.heroes.split(",") if h] or json.loads(PARTY.read_text(encoding="utf-8"))["hero_templates"]
        camps = a.campaigns.split(",")
        jobs = [(c, h, s, a.budget, a.companion) for c in camps for h in heroes for s in range(1, a.seeds + 1)]
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            runs = list(ex.map(_one, jobs))
        if a.out:
            Path(a.out).write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    # cell: victories / runs; with a companion also "alive N" (victories in which the measured hero still stood);
    # "u N" = unfinished (budget spent or the explorer stuck: neither a win nor a loss), "x N" = crashed runs
    print(f"{'hero':40} " + " ".join(f"{c[:14]:>26}" for c in camps) + "  falls at")
    for h in heroes:
        cells, falls = [], Counter()
        for c in camps:
            rs = [r for r in runs if r["template"] == h and r["campaign"] == c]
            wins = [r for r in rs if r["outcome"] == "victory"]
            cell = f"{len(wins)}/{len(rs)}"
            if a.companion:
                cell += f" alive {sum(1 for r in wins if r.get('hero_alive'))}"
            unf = sum(1 for r in rs if r["outcome"] is None and not _crashed(r))
            bad = sum(1 for r in rs if r["outcome"] is None and _crashed(r))
            cell += (f" u{unf}" if unf else "") + (f" x{bad}" if bad else "")
            cells.append(cell)
            falls.update(f"{c[:2]}:{r['last_scene']}" for r in rs if r["outcome"] == "defeat")
        print(f"{h:40} " + " ".join(f"{x:>26}" for x in cells) + "  "
              + ", ".join(f"{k}x{v}" for k, v in falls.most_common(3)))
    n = len(runs)
    total = sum(r["outcome"] == "victory" for r in runs)
    lo, hi = _wilson(total, n)
    print(f"victories {total}/{n} (95% interval {lo:.0%}-{hi:.0%}); defeats "
          f"{sum(r['outcome'] == 'defeat' for r in runs)}; unfinished {sum(1 for r in runs if r['outcome'] is None)}")


def _crashed(r: dict) -> bool:
    """A run the tool broke on (an exception), apart from one the explorer left unfinished (stuck, budget spent,
    a command the engine refused: those it reports in ``error`` too)."""
    if "crashed" in r:
        return bool(r["crashed"])
    return bool(r.get("error")) and not str(r["error"]).startswith(("stuck", "step budget", "engine refused"))


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval of a win rate: with a few seeds per cell the share alone says little."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, mid - half), min(1.0, mid + half)


if __name__ == "__main__":
    main()
