"""Corpus generator entry point (pure stdlib, deterministic from seed + generator version).

    python -m tools.corpus.generate                 # writes the shipped core (backend/content/library/core), the
                                                    # fixture library (backend/tests/fixtures/library/core: legacy
                                                    # templates + records left out of the package, tools/corpus/
                                                    # shipping.py) and the scifi set (backend/tests/fixtures/library/
                                                    # testsets/scifi)
    python -m tools.corpus.generate --check         # regenerate in memory and compare with committed files
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from . import characters, dialogues, effects, encounters, events, flavor, items, npcs, quests, shipping, testset, worldobjects
from .core import DEFAULT_SEED, CorpusError, Registry, propagate_status, refs_of, write_library

ROOT = Path(__file__).resolve().parents[2]
CORE_OUT = ROOT / "backend" / "content" / "library" / "core"
# The incompatible-setting test set only serves the setting-filter tests: a test fixture, never shipped.
TESTSET_OUT = ROOT / "backend" / "tests" / "fixtures" / "library" / "testsets" / "scifi"
# Story templates of the first corpus (generic quests, their dialogues and NPCs, the out-of-balance bosses, the
# not-recommended ready heroes) and everything built on them, plus the records the U33 cleanup leaves out of the
# shipped package (tools/corpus/shipping.py). They are not shipped: the regression suite keeps them as a fixture
# library for its old test campaigns (loaded through TABLETOP_EXTRA_CORE / EXTRA_CORE_DIRS).
LEGACY_OUT = ROOT / "backend" / "tests" / "fixtures" / "library" / "core"
LEGACY_KINDS = {"quest", "dialogue", "npc"}

NON_MECHANICAL = {"id", "name", "description", "flavor", "tags", "sets", "media", "seed", "family", "origin", "version", "status", "material"}
NESTED_TEXT = {"name", "text", "speaker"}
STRICT_KINDS = {"weapon", "gear", "consumable", "enemy", "effect", "class", "ability", "encounter", "quest", "event",
                "hero_template", "npc"}
JUSTIFY = {
    "item": "обычные вещи без механики по контракту: различаются материалом, ролью в группах наполнения/наград и целями заданий",
    "tool": "взаимозаменяемые инструменты одной группы с одинаковым бонусом: разные находки для разных групп наполнения, добычи и стартовых наборов",
    "dialogue": "одинаковая структура узлов, разный текст и контекст разговора (разные NPC и сведения)",
    "group": "одинаковый состав в разных назначениях",
}


# Records whose rules changed after a release. A library that was installed earlier takes the new text of an entry its
# owner never touched only when the version is higher than the one it has (Library.seed_core).
REVISED = {
    "world_object.trap.gas_crude": 3,       # 0.3.3: the effect was aimed at an «area», which the engine cannot apply
    "world_object.trap.gas_fine": 3,
    "event.negative.spores_forest": 2,
}


def build_core(seed: int) -> Registry:
    reg = Registry(seed)
    E = effects.build(reg)
    W = items.build_weapons(reg, E)
    G = items.build_gear(reg)
    C = items.build_consumables(reg, E)
    T = items.build_tools(reg)
    I = items.build_items(reg)
    WO = worldobjects.build(reg, E, I, C, W, G, T)
    grp = WO.pop("_groups")
    keys = WO.pop("_keys")
    A = characters.build_abilities(reg, E)
    characters.build_classes_heroes(reg, A, W, G, C, T, I)
    EN = characters.build_enemies(reg, E, A, I, C, W, T)
    EN.pop("_loot")
    ENC = encounters.build(reg, EN, grp["reward"])
    EV = events.build(reg, E, ENC, grp["fill"], grp["reward"], I, C, WO, keys, grp["tool"])
    D = dialogues.build(reg, E, grp["reward"], grp["fill"], grp["tool"], grp["open"], I, C)
    quests.build(reg, E, EN, I, C, WO, D, EV, grp["reward"], grp["fill"])
    npcs.build(reg, D)
    flavor.apply(reg.records)     # D28: player-facing text, separate from the technical description
    for rid, version in REVISED.items():
        reg.records[rid]["version"] = version
    finalize(reg)
    return reg


def _legacy_root(rec: dict) -> bool:
    return (rec["kind"] in LEGACY_KINDS or rec.get("role") == "boss" or bool(rec.get("campaign_bound"))
            or (rec["kind"] == "hero_template" and "recommended" not in rec["tags"]))


def split_legacy(reg: Registry) -> Registry:
    """Move the legacy story templates (and every record that needs one) out of ``reg`` into a new registry.
    A group only loses its legacy members; it moves too when nothing is left."""
    return _split(reg, {rid for rid, rec in reg.records.items() if _legacy_root(rec)})


def split_retired(reg: Registry) -> tuple[Registry, dict[str, str]]:
    """U33: move the records ``shipping.retired`` leaves out of the shipped package into a new registry.
    Returns it with id -> reason key. Only a group may follow its members (it empties); any other record that
    would have to follow is an error — the rules must name it explicitly."""
    reasons = shipping.retired(reg.records)
    mem = membership(reg.records)
    for dup, kept in sorted(shipping.TOOL_DUPLICATES.items()):
        if signature(reg.records[dup], tuple(mem.get(dup, ()))) != signature(reg.records[kept], tuple(mem.get(kept, ()))):
            raise CorpusError(f"{dup} is not a mechanical duplicate of {kept}")
    out = _split(reg, set(reasons))
    for rid in sorted(set(out.records) - set(reasons)):
        rec = out.records[rid]
        if rec["kind"] != "group":
            raise CorpusError(f"{rid} needs a retired record ({sorted(refs_of(rec) & set(out.records))}): name it in shipping.py")
        why = {reasons.get(m) for m in rec.get("members", [])}
        reasons[rid] = why.pop() if len(why) == 1 and None not in why else "emptied_group"
    return out, reasons


def _split(reg: Registry, roots: set[str]) -> Registry:
    legacy = set(roots)
    original = {rid: list(rec.get("members", [])) for rid, rec in reg.records.items() if rec["kind"] == "group"}
    changed = True
    while changed:
        changed = False
        for rid in sorted(set(reg.records) - legacy):
            rec = reg.records[rid]
            if rec["kind"] == "group":
                keep = [m for m in rec.get("members", []) if m not in legacy]
                if keep != rec.get("members", []):
                    rec["members"] = keep
                    changed = True
                if not keep and not rec.get("query"):
                    legacy.add(rid)
                    changed = True
            elif refs_of(rec) & legacy:
                legacy.add(rid)
                changed = True
    out = Registry(reg.seed, reg.setting, reg.id_prefix)
    for rid in sorted(legacy):
        out.records[rid] = reg.records.pop(rid)
        if rid in original:                       # a group that moved keeps its whole original membership
            out.records[rid]["members"] = original[rid]
        if rid in reg.reasons:
            out.reasons[rid] = reg.reasons.pop(rid)
    return out


def build_testset(seed: int) -> Registry:
    reg = Registry(seed, setting="scifi", id_prefix="scifi_")
    testset.build(reg)
    finalize(reg)
    return reg


def finalize(reg: Registry) -> None:
    for rec in reg.records.values():
        if rec["kind"] == "event":
            rec["impact"] = events.impact(rec["ops"], reg.records)
    for rid, rec in reg.records.items():
        for ref in refs_of(rec):
            if ref not in reg.records:
                raise CorpusError(f"{rid} -> missing {ref}")
    propagate_status(reg)
    # universal groups never contain campaign-bound or unsupported members
    for rid in sorted(reg.records):
        rec = reg.records[rid]
        if rec["kind"] != "group" or "story" in rec["sets"]:
            continue
        keep = [m for m in rec.get("members", []) if reg.records[m]["status"] == "supported"
                and not reg.records[m].get("campaign_bound", False)
                and reg.records[m].get("universal", True) is not False]
        rec["members"] = keep
        if not keep and not rec.get("query"):
            raise CorpusError(f"group {rid} is empty after pruning")


def signature(rec: dict, member_of: tuple = ()) -> str:
    """Mechanical identity: typed fields without display text, plus open/tool group membership
    (a key or tool is defined by the groups that accept it)."""
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in NESTED_TEXT}
        if isinstance(o, list):
            return [strip(x) for x in o]
        return o
    body = {k: strip(v) for k, v in rec.items() if k not in NON_MECHANICAL}
    body["_member_of"] = list(member_of)
    return json.dumps(body, sort_keys=True, ensure_ascii=False)


def membership(records: dict) -> dict:
    out = defaultdict(list)
    for rid in sorted(records):
        g = records[rid]
        if g["kind"] == "group" and g["purpose"] in ("open", "tool"):
            for m in g.get("members", []):
                out[m].append(rid)
    return out


def equivalence(reg: Registry) -> list[dict]:
    mem = membership(reg.records)
    by = defaultdict(list)
    for rid in sorted(reg.records):
        rec = reg.records[rid]
        by[(rec["kind"], signature(rec, tuple(mem.get(rid, ()))))].append(rid)
    out = []
    for (kind, _sig), ids in sorted(by.items(), key=lambda kv: (kv[0][0], kv[1][0])):
        if len(ids) > 1:
            reason = JUSTIFY.get(kind, "")
            subtypes = {reg.records[i].get("subtype") for i in ids}
            if kind == "world_object" and subtypes == {"transition"}:
                reason = "простой переход без условий: связь точек и сцен задаёт кампания; разные варианты оформления"
            elif kind == "tool" and all(reg.records[i]["status"] != "supported" for i in ids):
                reason = "инструменты без поддерживаемого взаимодействия (needs_mechanic): одинаковая заглушка, не входят в группы"
            elif kind in STRICT_KINDS:
                reason = ""
            out.append({"kind": kind, "ids": ids, "reason": reason})
    return out


def distribution(reg: Registry) -> dict:
    fam = defaultdict(Counter)
    props = Counter()
    profiles = Counter()
    roles = Counter()
    objective = Counter()
    ops = Counter()
    interactions = Counter()
    subtypes = Counter()
    for rec in reg.records.values():
        fam[rec["kind"]][rec["family"]] += 1
        for t in rec["tags"]:
            props[f"{rec['kind']}:{t}"] += 1
        if rec["kind"] == "enemy":
            profiles[rec["behaviour"]["profile"]] += 1
            roles[rec["role"]] += 1
        if rec["kind"] == "quest":
            objective[rec["objective"]["type"]] += 1
        if rec["kind"] == "world_object":
            subtypes[rec["subtype"]] += 1
            for it in rec["interactions"]:
                interactions[it["action"]] += 1

        def walk(o):
            if isinstance(o, dict):
                if "op" in o and isinstance(o["op"], str):
                    ops[o["op"]] += 1
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk({k: v for k, v in rec.items() if k not in NON_MECHANICAL})
    return {"families": {k: dict(sorted(v.items())) for k, v in sorted(fam.items())},
            "family_count": {k: len(v) for k, v in sorted(fam.items())},
            "tags": dict(sorted(props.items())), "enemy_profiles": dict(sorted(profiles.items())), "enemy_roles": dict(sorted(roles.items())),
            "objective_types": dict(sorted(objective.items())), "ops": dict(sorted(ops.items())),
            "interactions": dict(sorted(interactions.items())), "world_object_subtypes": dict(sorted(subtypes.items()))}


def emit(seed: int, core_out: Path, test_out: Path, legacy_out: Path) -> tuple[dict, dict]:
    core = build_core(seed)
    legacy = split_legacy(core)
    retired, why = split_retired(core)
    for rid in sorted(retired.records):
        legacy.records[rid] = retired.records[rid]
        if rid in retired.reasons:
            legacy.reasons[rid] = retired.reasons[rid]
    by_reason: dict[str, list[str]] = defaultdict(list)
    for rid in sorted(why):
        by_reason[why[rid]].append(rid)
    m1 = write_library(core, core_out, {"equivalence_clusters": equivalence(core), "distribution": distribution(core)})
    write_library(legacy, legacy_out, {
        "purpose": "legacy story templates of the first corpus and the records left out of the shipped package "
                   "(retired_from_shipping): test fixtures only, never shipped (they need the shipped core)",
        "retired_from_shipping": {k: {"reason": shipping.REASONS[k], "ids": v} for k, v in sorted(by_reason.items())}})
    ts = build_testset(seed)
    m2 = write_library(ts, test_out, {"purpose": "incompatible setting test set (scifi) for setting filters"})
    return m1, m2


def _norm(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


def check(seed: int) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        emit(seed, t / "core", t / "scifi", t / "legacy")
        bad = 0
        for gen_dir, real in ((t / "core", CORE_OUT), (t / "scifi", TESTSET_OUT), (t / "legacy", LEGACY_OUT)):
            for f in sorted(gen_dir.iterdir()):
                committed = real / f.name
                if not committed.exists() or _norm(committed.read_bytes()) != f.read_bytes():
                    print(f"DIFF {committed}")
                    bad += 1
            for committed in sorted(real.glob("*.json")) if real.is_dir() else []:
                if not (gen_dir / committed.name).exists():
                    print(f"STALE {committed}")
                    bad += 1
        return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--out", type=Path, default=None, help="alternative root for core/ and scifi/ (testing)")
    a = ap.parse_args(argv)
    if a.check:
        bad = check(a.seed)
        print("OK: committed corpus matches the generator" if not bad else f"{bad} file(s) differ")
        return 1 if bad else 0
    core_out, test_out, legacy_out = ((a.out / "core", a.out / "scifi", a.out / "legacy") if a.out
                                      else (CORE_OUT, TESTSET_OUT, LEGACY_OUT))
    m1, m2 = emit(a.seed, core_out, test_out, legacy_out)
    print(json.dumps({"core": m1["totals"], "corpus_sha256": m1["corpus_sha256"], "testset": m2["totals"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
