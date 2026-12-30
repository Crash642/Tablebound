"""The finished check of the campaigns the product ships.

Publication proves that a story can be played through: a search over every state its flags, doors and quests can reach. For the
shipped stories it takes minutes on a weak computer, and it used to run at the very first start, before the window opened. The answer
depends on the content and on the checker only, so the product brings it along: ``data/proven_campaigns.json`` holds the issues of the
full check for the content hash of each shipped campaign. Content with another hash, any campaign of the owner and any draft go through
the full check as before.

A run from the sources also compares the checker itself, so a changed rule of the check cannot be answered with an old proof; the test
``test_proven_campaigns.py`` holds both to the truth. After a change of a shipped campaign or of the checker, from ``backend/``:

    python -m app.game.proven
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from app import config
from app.game.world import Issue

FILE = Path(__file__).with_name("data") / "proven_campaigns.json"
CHECKER = ("validate", "capacity", "catalog", "fill", "grid", "reach", "rules", "sparring", "world", "world_ops")


def checker_hash() -> str:
    """The sources the answer of the check depends on (line ends aside: a checkout may turn them)."""
    h = hashlib.sha256()
    for name in CHECKER:
        h.update(name.encode() + b"\0" + Path(__file__).with_name(f"{name}.py").read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


@lru_cache(maxsize=1)
def _held() -> dict[str, list[dict]]:
    try:
        raw = json.loads(FILE.read_text(encoding="utf-8"))
        if not config.FROZEN and raw["checker"] != checker_hash():
            return {}
        return {c["content_hash"]: c["issues"] for c in raw["campaigns"].values()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def issues_of(content_hash: str) -> list[Issue] | None:
    """What the full check says of this very content; None: not known, check it."""
    found = _held().get(content_hash)
    return None if found is None else [Issue.model_validate(i) for i in found]


def build() -> dict:
    """The full check of every shipped campaign, whatever the file says now."""
    from app.game.builtin_campaigns import CAMPAIGNS_DIR, builtin_ids, load_builtin, publish_builtin

    out = {}
    for cid in builtin_ids(CAMPAIGNS_DIR):
        v = publish_builtin(load_builtin(cid, CAMPAIGNS_DIR), proven=False)
        out[cid] = {"content_hash": v.content_hash, "issues": [i.model_dump(mode="json") for i in v.issues]}
    return {"checker": checker_hash(), "campaigns": out}


if __name__ == "__main__":
    FILE.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FILE)
