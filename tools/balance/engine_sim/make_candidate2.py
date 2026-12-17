"""Write the RESEARCH candidate-2 bundle (NOT shipped, NOT wired as default).

* tools/balance/candidates/ruleset_candidate_2_research.json  — a full Ruleset (validated by app.game.rules.Ruleset)
  = candidate-1 + the ruleset-level parts of the chosen variant (effective_min 0, spell bonus floor(INT/2),
  optionally movement 5 + 0.25*DEX);
* tools/balance/candidates/candidate_2_research.md is written by hand; the non-ruleset parts (template
  re-distribution, melee by weapon category, pure-control attacks, encounter cap by party size) are engine /
  content changes and exist only as research variants in variants.py.

Run: TB_BACKEND=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/make_candidate2.py [variant]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sim  # noqa: E402,F401  (puts the backend on sys.path, honours TB_BACKEND)
from variants import ruleset_for  # noqa: E402

DEFAULT = "floor0+int+meleeprop+ctrlzero+tmplweap+cap1+move5+gearcap1"


def main():
    variant = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    rs = ruleset_for(variant)
    d = rs.model_dump(mode="json")
    d["id"] = "candidate-2-research"
    d["version"] = 1
    d["status"] = "research_candidate"
    d["notes"] = ("RESEARCH candidate-2 (stabilization study 2026-12-17), generated from variant '" + variant + "' by "
                  "tools/balance/engine_sim/make_candidate2.py. Ruleset-level changes vs candidate-1: stats.effective_min 0; "
                  "derived.spell_damage_bonus floor(INT/2) 0..4; movement 5 + 0.25*DEX (3..7) if 'move5'. Engine/content parts "
                  "(comp, tmplweap, meleeprop, ctrlzero, cap1, gearcap1) are NOT expressible here - see candidate_2_research.md. "
                  "Not approved by the owner; not loaded by the app (lives outside backend/app/game/data).")
    from app.game.rules import Ruleset
    Ruleset.model_validate(d)
    out = Path(__file__).resolve().parents[1] / "candidates"
    out.mkdir(exist_ok=True)
    (out / "ruleset_candidate_2_research.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out / "ruleset_candidate_2_research.json")


if __name__ == "__main__":
    main()
