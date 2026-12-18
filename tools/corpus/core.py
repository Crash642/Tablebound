"""Corpus registry: ids, unique names, deterministic seeds, refs, status propagation, output.

Pure stdlib. The generator never imports the backend; tests validate every record
against `app.game.catalog.Definition` and compare `normalize_name` with the copy here.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

GENERATOR_VERSION = "corpus-1.0.0"
CATALOG_CONTRACT = "rules-v2/catalog@a73542a"   # contract the records are written against
DEFAULT_SEED = 1217

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.\-]{0,95}$")
STATUS_RANK = {"supported": 0, "research_candidate": 1, "needs_mechanic": 2, "invalid": 3}
STATS = ("strength", "dexterity", "intellect", "endurance", "perception", "luck")


def normalize_name(name: str) -> str:
    """Exact copy of app.game.catalog.normalize_name (a test asserts equality on every name)."""
    s = unicodedata.normalize("NFKC", name).casefold().replace("ё", "е")
    for ch in "‐‑‒–—―−":
        s = s.replace(ch, "-")
    s = " ".join(s.split())
    s = s.replace(" -", "-").replace("- ", "-")
    return s


def stable_seed(master: int, rid: str) -> int:
    h = hashlib.sha256(f"{master}:{GENERATOR_VERSION}:{rid}".encode()).hexdigest()
    return int(h[:8], 16)


class CorpusError(Exception):
    pass


class Registry:
    """Collects records; enforces id format/uniqueness and normalized-name uniqueness on insert."""

    def __init__(self, seed: int, setting: str = "fantasy", id_prefix: str = ""):
        self.seed = seed
        self.setting = setting
        self.records: dict[str, dict] = {}
        self.names: dict[str, str] = {}
        self.reasons: dict[str, str] = {}      # id -> why it is not supported
        self.id_prefix = id_prefix

    def add(self, kind: str, family: str, variant: str, name: str, *, origin: str = "procedural",
            status: str = "supported", reason: str = "", description: str = "", tags=None, sets=None,
            archetype: str | None = None, **body) -> str:
        rid = f"{kind}.{self.id_prefix}{family}.{variant}"
        if not ID_RE.match(rid):
            raise CorpusError(f"bad id {rid!r}")
        if rid in self.records:
            raise CorpusError(f"duplicate id {rid}")
        key = normalize_name(name)
        if key in self.names:
            raise CorpusError(f"name collision {name!r}: {rid} vs {self.names[key]}")
        if len(name) > 80:
            raise CorpusError(f"name too long {name!r}")
        if status != "supported" and not reason:
            raise CorpusError(f"{rid}: non-supported status needs a reason")
        rec = {"id": rid, "kind": kind, "version": 1, "name": name, "description": description,
               "setting": self.setting, "tags": sorted(set(tags or [])), "sets": sorted(set(sets or [])),
               "status": status, "origin": origin, "seed": stable_seed(self.seed, rid), "family": archetype or family}
        rec.update(body)
        self.records[rid] = rec
        self.names[key] = rid
        if reason:
            self.reasons[rid] = reason
        return rid

    def ids(self, kind: str) -> list[str]:
        return sorted(r for r, d in self.records.items() if d["kind"] == kind)


# ------------------------------------------------------------------ refs

_LIST_REF_KEYS = ("items", "equipped", "abilities", "starting_items", "dialogues")
_SCALAR_REF_KEYS = ("item", "group", "encounter", "quest", "has_item", "has_item_in_group", "quest_active",
                    "quest_done", "tool_group", "open_group", "fill_group", "loot_group", "reward_group", "class_id")


def refs_of(obj, top: bool = True) -> set[str]:
    """Every definition id a record points to (structure-aware: op/attack `target` is not a ref)."""
    out: set[str] = set()
    if isinstance(obj, list):
        for x in obj:
            out |= refs_of(x, False)
        return out
    if not isinstance(obj, dict):
        return out
    for k, v in obj.items():
        if top and k in ("id", "kind", "name", "description", "family", "tags", "sets"):
            continue
        if k in _SCALAR_REF_KEYS and isinstance(v, str):
            out.add(v)
        elif k == "effect" and isinstance(v, str):
            out.add(v)
        elif k == "target" and isinstance(v, str) and "type" in obj:      # quest objective target
            out.add(v)
        elif k in _LIST_REF_KEYS and isinstance(v, list):
            out |= {x for x in v if isinstance(x, str)}
        elif k == "members" and isinstance(v, list):
            for m in v:
                if isinstance(m, str):
                    out.add(m)
                elif isinstance(m, dict) and "ref" in m:
                    out.add(m["ref"])
        elif isinstance(v, (dict, list)):
            out |= refs_of(v, False)
    return out


def propagate_status(reg: Registry) -> None:
    """A record referencing a weaker-status record inherits that status (fixpoint).

    Groups are the exception: universal groups list only supported members by construction,
    so a group is never downgraded here (a test checks that universal groups have no
    unsupported members)."""
    changed = True
    while changed:
        changed = False
        for rid in sorted(reg.records):
            rec = reg.records[rid]
            if rec["kind"] == "group":
                continue
            worst = rec["status"]
            cause = None
            for ref in sorted(refs_of(rec)):
                d = reg.records.get(ref)
                if d is None:
                    raise CorpusError(f"{rid} -> missing {ref}")
                if STATUS_RANK[d["status"]] > STATUS_RANK[worst]:
                    worst, cause = d["status"], ref
            if worst != rec["status"]:
                rec["status"] = worst
                reg.reasons[rid] = f"depends on {cause} ({reg.reasons.get(cause, worst)})"
                changed = True


# ------------------------------------------------------------------ output

def dump_json(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def write_library(reg: Registry, out_dir: Path, extra_manifest: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    by_kind: dict[str, list[dict]] = {}
    for rid in sorted(reg.records):
        rec = reg.records[rid]
        by_kind.setdefault(rec["kind"], []).append(rec)
    files = {}
    counts = {}
    for kind in sorted(by_kind):
        data = dump_json(by_kind[kind])
        fname = f"{kind}.json"
        (out_dir / fname).write_bytes(data)
        files[fname] = hashlib.sha256(data).hexdigest()
        st: dict[str, int] = {}
        for r in by_kind[kind]:
            st[r["status"]] = st.get(r["status"], 0) + 1
        counts[kind] = {"total": len(by_kind[kind]), **dict(sorted(st.items()))}
    total = {s: sum(c.get(s, 0) for c in counts.values()) for s in STATUS_RANK}
    total["total"] = len(reg.records)
    corpus_hash = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()).hexdigest()
    manifest = {"generator": GENERATOR_VERSION, "catalog_contract": CATALOG_CONTRACT, "seed": reg.seed,
                "setting": reg.setting, "counts": counts, "totals": total, "files": files,
                "corpus_sha256": corpus_hash,
                "not_supported": {rid: reg.reasons[rid] for rid in sorted(reg.reasons)
                                  if reg.records[rid]["status"] != "supported"},
                **extra_manifest}
    (out_dir / "manifest.json").write_bytes(dump_json(manifest))
    for stale in out_dir.glob("*.json"):          # a kind that is no longer generated here
        if stale.name != "manifest.json" and stale.name not in files:
            stale.unlink()
    return manifest
