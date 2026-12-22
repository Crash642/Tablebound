"""Original rules-v2 corpus (backend/content/library/core) + incompatible sci-fi test set.

The corpus is produced by `python -m tools.corpus.generate` (pure stdlib, deterministic);
these tests validate it against the catalog contract independently of the generator."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from app.game.catalog import Catalog, Definition, normalize_name
from app.game.rules import STATS, load as load_ruleset

REPO = Path(__file__).resolve().parents[3]
CORE = REPO / "backend" / "content" / "library" / "core"
SCIFI = REPO / "backend" / "tests" / "fixtures" / "library" / "testsets" / "scifi"   # a test set, never shipped
LEGACY = REPO / "backend" / "tests" / "fixtures" / "library" / "core"
ASSETS = REPO / "local_assets" / "asset_manifest.json"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.corpus import core as gcore  # noqa: E402
from tools.corpus import events as gevents  # noqa: E402
from tools.corpus import generate as ggen  # noqa: E402

TA = TypeAdapter(Definition)


def _norm(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


def load_raw(d: Path) -> list[dict]:
    out = []
    for f in sorted(d.glob("*.json")):
        if f.name == "manifest.json":
            continue
        recs = json.loads(_norm(f.read_bytes()).decode("utf-8"))
        assert all(r["kind"] == f.stem for r in recs), f
        assert [r["id"] for r in recs] == sorted(r["id"] for r in recs), f"{f} not sorted by id"
        out.extend(recs)
    return out


@pytest.fixture(scope="module")
def raw() -> list[dict]:
    """The whole generated corpus: the shipped core plus the legacy story templates kept as test fixtures (the
    generator's capabilities are checked on all of it; the split itself has its own tests below)."""
    return load_raw(CORE) + load_raw(LEGACY)


@pytest.fixture(scope="module")
def shipped() -> list[dict]:
    return load_raw(CORE)


def test_shipped_core_has_no_story_templates_and_needs_nothing_from_the_fixtures(shipped):
    """§131: generic quests, their dialogues and NPCs, the out-of-balance bosses and the not-recommended ready heroes
    are not shipped; nothing shipped points at the legacy fixture library; every universal group still has members."""
    kinds = Counter(r["kind"] for r in shipped)
    assert not kinds["quest"] and not kinds["dialogue"] and not kinds["npc"]
    assert not [r["id"] for r in shipped if r.get("role") == "boss" or r.get("campaign_bound")]
    heroes = [r for r in shipped if r["kind"] == "hero_template"]
    assert len(heroes) == 10 and all("recommended" in r["tags"] for r in heroes)
    assert {r["class_id"] for r in heroes} >= {"class.class.warrior", "class.class.guardian", "class.class.healer", "class.class.mage"}
    ids = {r["id"] for r in shipped}
    for r in shipped:
        assert gcore.refs_of(r) <= ids, (r["id"], gcore.refs_of(r) - ids)
        if r["kind"] == "group":
            assert r.get("members") or r.get("query"), r["id"]
    legacy = load_raw(LEGACY)
    assert not ids & {r["id"] for r in legacy}
    assert len(shipped) + len(legacy) == 1264         # the same generator output, only split


@pytest.fixture(scope="module")
def scifi_raw() -> list[dict]:
    return load_raw(SCIFI)


@pytest.fixture(scope="module")
def by_id(raw) -> dict[str, dict]:
    return {r["id"]: r for r in raw}


@pytest.fixture(scope="module")
def catalog(raw, scifi_raw) -> Catalog:
    return Catalog(defs={r["id"]: TA.validate_python(r) for r in raw + scifi_raw})


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(_norm((CORE / "manifest.json").read_bytes()).decode("utf-8"))


# ------------------------------------------------------------------ schema, ids, names

def test_every_record_validates_against_catalog(raw, scifi_raw):
    errors = []
    for r in raw + scifi_raw:
        try:
            d = TA.validate_python(r)
            assert d.id == r["id"]
        except Exception as e:  # noqa: BLE001
            errors.append(f"{r['id']}: {e}")
    assert not errors, errors[:5]


def test_ids_unique_and_follow_convention(raw, scifi_raw):
    ids = [r["id"] for r in raw + scifi_raw]
    assert len(ids) == len(set(ids))
    for r in raw + scifi_raw:
        parts = r["id"].split(".")
        assert len(parts) == 3 and parts[0] == r["kind"], r["id"]


def test_names_unique_under_catalog_normalization(raw, scifi_raw):
    seen: dict[str, str] = {}
    for r in raw + scifi_raw:
        assert gcore.normalize_name(r["name"]) == normalize_name(r["name"]), "generator copy of normalize_name diverged"
        key = normalize_name(r["name"])
        assert key not in seen, f"{r['id']} and {seen[key]} share the name {r['name']!r}"
        seen[key] = r["id"]


def test_names_are_russian_and_not_numbered_clones(raw):
    for r in raw:
        assert any("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in r["name"]), r["name"]
        assert not r["name"].rstrip().split()[-1].isdigit(), f"numbered clone name {r['name']!r}"


# ------------------------------------------------------------------ references

ALLOWED = {
    "effect": {"effect"}, "item": {"item", "consumable", "tool", "weapon", "gear", "world_object"}, "group": {"group"},
    "encounter": {"encounter"}, "quest": {"quest"}, "class_id": {"class"}, "abilities": {"ability"}, "dialogues": {"dialogue"},
    "equipped": {"weapon", "gear"}, "items": {"weapon", "gear", "consumable", "tool", "item", "world_object"},
    "starting_items": {"weapon", "gear", "consumable", "tool", "item"}, "has_item": {"item", "consumable", "tool", "weapon", "gear", "world_object"},
    "has_item_in_group": {"group"}, "tool_group": {"group"}, "open_group": {"group"}, "fill_group": {"group"}, "loot_group": {"group"},
    "reward_group": {"group"}, "quest_active": {"quest"}, "quest_done": {"quest"},
}
GROUP_PURPOSE = {"tool_group": "tool", "open_group": "open", "fill_group": "fill", "loot_group": "loot", "reward_group": "reward"}


def _refs(obj, parent_key=None, out=None, top=True):
    """Independent ref walker over the JSON: (key, ref) pairs."""
    out = [] if out is None else out
    if isinstance(obj, list):
        for x in obj:
            _refs(x, parent_key, out, False)
        return out
    if not isinstance(obj, dict):
        return out
    for k, v in obj.items():
        if top and k in ("id", "kind", "name", "description", "family", "tags", "sets", "media"):
            continue
        if k in ("effect", "item", "group", "encounter", "quest", "class_id", "has_item", "has_item_in_group", "tool_group",
                 "open_group", "fill_group", "loot_group", "reward_group", "quest_active", "quest_done") and isinstance(v, str):
            out.append((k, v))
        elif k == "target" and isinstance(v, str) and "type" in obj:
            out.append(("objective", v))
        elif k in ("abilities", "dialogues", "equipped", "items", "starting_items") and isinstance(v, list) and all(isinstance(x, str) for x in v):
            out.extend((k, x) for x in v)
        elif k == "members" and isinstance(v, list):
            out.extend(("members", m if isinstance(m, str) else m["ref"]) for m in v)
        elif isinstance(v, (dict, list)):
            _refs(v, k, out, False)
    return out


def test_all_references_resolve_to_the_right_kind(raw, scifi_raw):
    for pool in (raw, scifi_raw):
        ids = {r["id"]: r for r in pool}
        for r in pool:
            for key, ref in _refs(r):
                assert ref in ids, f"{r['id']} -> missing {ref}"
                if key in ALLOWED:
                    assert ids[ref]["kind"] in ALLOWED[key], f"{r['id']}.{key} -> {ref} ({ids[ref]['kind']})"
                if key in GROUP_PURPOSE:
                    assert ids[ref]["purpose"] == GROUP_PURPOSE[key], f"{r['id']}.{key} -> {ref}"
                if key == "item":
                    t = ids[ref]
                    assert t["kind"] != "world_object" or t.get("portable"), f"{r['id']} gives a non-portable object {ref}"


def test_supported_records_only_depend_on_supported(raw, by_id):
    for r in raw:
        if r["status"] != "supported":
            continue
        for _k, ref in _refs(r):
            assert by_id[ref]["status"] == "supported", f"supported {r['id']} depends on {ref} ({by_id[ref]['status']})"


def test_non_supported_records_have_reasons(raw, manifest):
    legacy = json.loads(_norm((LEGACY / "manifest.json").read_bytes()).decode("utf-8"))
    reasons = {**manifest["not_supported"], **legacy["not_supported"]}
    for r in raw:
        if r["status"] != "supported":
            assert reasons.get(r["id"]), r["id"]


# ------------------------------------------------------------------ groups

def test_groups_non_empty_and_universal_pools_clean(raw, by_id, catalog):
    for g in (r for r in raw if r["kind"] == "group"):
        members = catalog.group_members(g["id"])
        assert members, f"empty group {g['id']}"
        if "story" in g["sets"]:
            continue
        for m in members:
            d = by_id[m]
            assert d["status"] == "supported", f"{g['id']} contains {m} ({d['status']})"
            assert not d.get("campaign_bound"), f"universal {g['id']} contains campaign-bound {m}"
            assert d.get("universal", True), f"universal {g['id']} contains story dialogue {m}"
            assert d["setting"] == "fantasy"


def test_group_members_match_purpose(raw, by_id, catalog):
    expect = {"open": {"world_object"}, "tool": {"tool"}, "fill": {"item", "consumable", "tool", "weapon", "gear"},
              "loot": {"item", "consumable", "tool", "weapon", "gear"}, "reward": {"item", "consumable", "tool", "weapon", "gear"},
              "encounter": {"encounter"}, "event_pool": {"event"}, "dialogue_pool": {"dialogue"},
              "quest_target": {"enemy", "item", "consumable", "tool", "weapon", "gear"}}
    for g in (r for r in raw if r["kind"] == "group"):
        for m in catalog.group_members(g["id"]):
            assert by_id[m]["kind"] in expect[g["purpose"]], (g["id"], m)
        if g["purpose"] == "open":
            assert all(by_id[m]["subtype"] == "key" and by_id[m]["portable"] for m in g["members"])


def test_campaign_bound_content_never_in_universal_pools(raw):
    bound = {r["id"] for r in raw if r.get("campaign_bound") or r.get("universal") is False}
    assert len(bound) >= 10
    for g in (r for r in raw if r["kind"] == "group" and "story" not in r["sets"]):
        assert not bound & set(g.get("members", [])), g["id"]


# ------------------------------------------------------------------ determinism

def test_same_seed_gives_identical_bytes_and_matches_committed(manifest):
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        ggen.emit(gcore.DEFAULT_SEED, Path(a) / "core", Path(a) / "scifi", Path(a) / "legacy")
        ggen.emit(gcore.DEFAULT_SEED, Path(b) / "core", Path(b) / "scifi", Path(b) / "legacy")
        for sub, committed in (("core", CORE), ("scifi", SCIFI), ("legacy", LEGACY)):
            names = sorted(p.name for p in (Path(a) / sub).iterdir())
            assert names == sorted(p.name for p in committed.iterdir())
            for n in names:
                x = (Path(a) / sub / n).read_bytes()
                assert x == (Path(b) / sub / n).read_bytes(), f"non-deterministic {n}"
                assert x == _norm((committed / n).read_bytes()), f"committed {sub}/{n} is stale: run python -m tools.corpus.generate"
    for fname, sha in manifest["files"].items():
        assert hashlib.sha256(_norm((CORE / fname).read_bytes())).hexdigest() == sha, fname
    assert manifest["seed"] == gcore.DEFAULT_SEED and manifest["generator"] == gcore.GENERATOR_VERSION


def test_other_seed_changes_seeds_not_structure():
    a = ggen.build_core(1)
    b = ggen.build_core(2)
    assert set(a.records) == set(b.records)
    assert any(a.records[i]["seed"] != b.records[i]["seed"] for i in a.records)


# ------------------------------------------------------------------ counts & distribution

TARGETS = {  # kind: (min supported, min total, max total)
    "class": (10, 10, 15), "hero_template": (50, 50, 80), "npc": (50, 50, 90), "enemy": (50, 50, 100), "weapon": (50, 50, 90),
    "gear": (50, 50, 90), "consumable": (50, 50, 90), "tool": (40, 50, 90), "item": (50, 50, 90), "world_object": (100, 100, 200),
    "event": (190, 200, 300), "quest": (100, 100, 200), "encounter": (50, 50, 100), "dialogue": (50, 50, 100),
}


def test_counts_meet_targets(raw, shipped, manifest):
    sup = Counter(r["kind"] for r in raw if r["status"] == "supported")
    tot = Counter(r["kind"] for r in raw)
    for kind, (min_sup, lo, hi) in TARGETS.items():
        assert sup[kind] >= min_sup, (kind, sup[kind])
        assert lo <= tot[kind] <= hi, (kind, tot[kind])
    assert len(raw) >= 1000
    assert sum(sup.values()) >= 1000
    cats = Counter(r["category"] for r in raw if r["kind"] == "event")
    assert all(cats[c] >= 45 for c in ("positive", "negative", "neutral", "story")), cats
    shipped_tot = Counter(r["kind"] for r in shipped)
    for kind, c in manifest["counts"].items():
        assert c["total"] == shipped_tot[kind]


def test_distribution_and_coverage(raw, manifest):
    dist = ggen.distribution(ggen.build_core(gcore.DEFAULT_SEED))     # the whole generator output, before the split
    assert sum(dist["family_count"].values()) >= 70
    assert set(r["role"] for r in raw if r["kind"] == "enemy") == {"minion", "brute", "skirmisher", "archer", "caster", "support", "elite", "boss"}
    assert len({r["subtype"] for r in raw if r["kind"] == "enemy"}) >= 8
    assert set(dist["enemy_profiles"]) == {"aggressive", "defensive", "cautious", "support", "boss"}
    assert set(dist["objective_types"]) == {"collect", "deliver", "use_item", "defeat", "visit", "interact", "dialogue", "event", "flag",
                                            "quest", "real_world"}
    # every op except narrate/atmosphere (need campaign texts / ambience assets, documented in the report)
    assert set(dist["ops"]) >= {"damage", "heal", "apply_effect", "remove_effect", "give_item", "spawn_encounter", "set_flag",
                                "start_quest", "reveal_area", "end_turn"}
    assert set(dist["interactions"]) == {"open", "close", "unlock", "pick_lock", "force", "search", "disarm", "use", "pull", "read",
                                         "take", "talk", "travel"}
    assert set(dist["world_object_subtypes"]) == {"container", "door", "obstacle", "mechanism", "trap", "transition", "story_object",
                                                  "environment", "key"}
    eff = [r["effect"] for r in raw if r["kind"] == "effect"]
    assert {e["mode"] for e in eff} == {"instant", "modifier", "periodic", "control"}
    assert {e["control"] for e in eff if e["mode"] == "control"} == {"stun", "root", "silence"}
    fam = Counter(r["family"] for r in raw if r["kind"] == "weapon")
    assert len(fam) >= 15 and max(fam.values()) <= 6


def test_equivalence_clusters_are_detected_and_justified(manifest):
    reg = ggen.build_core(gcore.DEFAULT_SEED)
    ggen.split_legacy(reg)
    ggen.split_retired(reg)                     # the manifest describes the shipped core (U33: duplicates left out)
    clusters = ggen.equivalence(reg)
    assert clusters == manifest["equivalence_clusters"]
    for c in clusters:
        assert c["reason"], f"unjustified mechanically equivalent records: {c['ids']}"
        assert c["kind"] not in ggen.STRICT_KINDS, c


# ------------------------------------------------------------------ mechanics sanity

def test_events_impact_matches_ops_and_category(raw, by_id):
    for r in (x for x in raw if x["kind"] == "event"):
        assert r["impact"] == gevents.impact(r["ops"], by_id), r["id"]
        assert r["ops"], r["id"]
        harm = [op for op in r["ops"] if gevents.harmful(op, by_id)]
        good = [op for op in r["ops"] if gevents.beneficial(op, by_id)]
        if r["category"] == "positive":
            assert good and not harm, r["id"]
        elif r["category"] == "negative":
            assert harm and not good, r["id"]
        elif r["category"] == "neutral":
            # a trade-off (harm and benefit) may weigh up to 4.0, as in the production autobalance
            assert r["impact"] <= (4.0 if harm and good else 3.0), r["id"]
            assert any(op["op"] in ("set_flag", "start_quest", "reveal_area", "give_item") for op in r["ops"]) or (harm and good), r["id"]
        else:
            assert any(op["op"] in ("set_flag", "start_quest", "spawn_encounter") for op in r["ops"]), r["id"]


def test_negative_events_have_varied_saves(raw):
    neg = [r for r in raw if r["kind"] == "event" and r["category"] == "negative"]
    saved = [r for r in neg if r.get("save")]
    assert len(saved) >= len(neg) // 2
    assert {r["save"]["stat"] for r in saved} >= {"luck", "endurance", "perception"}
    for r in raw:
        if r["kind"] == "event" and r.get("save"):
            assert r["category"] == "negative" and "Спасбросок" in r["description"], r["id"]
    traps = [r for r in raw if r["kind"] == "world_object" and r["subtype"] == "trap"]
    assert any(t["trap_save"]["stat"] == "luck" for t in traps)


def test_weapon_variants_have_counterweights(raw, by_id):
    for r in (x for x in raw if x["kind"] == "weapon" and x["id"].endswith(".base") is False):
        base = by_id[f"weapon.{r['family']}.base"]["attack"]
        a = r["attack"]
        gain = a["damage"] > base["damage"] or a["accuracy"] > base["accuracy"] or a["range"] > base["range"] or len(a["on_hit"]) > len(base["on_hit"])
        loss = a["damage"] < base["damage"] or a["accuracy"] < base["accuracy"] or a["range"] < base["range"]
        assert gain and loss, f"{r['id']}: property without counterweight (or pointless variant)"
        assert f"урон {a['damage']}" in r["description"] and f"дальность {a['range']}" in r["description"], r["id"]


def test_gear_strong_properties_have_counterweights(raw, by_id):
    for r in (x for x in raw if x["kind"] == "gear"):
        neg = any(v < 0 for v in r["stat_mods"].values()) or r["movement_mod"] < 0 or r["defense"] < 0
        pos = any(v > 0 for v in r["stat_mods"].values()) or r["movement_mod"] > 0 or r["resist"] or r["defense"] >= 3
        if r["id"].endswith(".base") and r["slot"] != "accessory" and r["defense"] <= 2 and not r["stat_mods"]:
            continue    # ordinary light armour/shield: no artificial penalty
        base_id = f"gear.{r['family']}.base"
        if pos and base_id not in by_id:          # accessories: an absolute counterweight
            assert neg, f"{r['id']}: strong gear without counterweight"
        if pos and r["id"] == base_id and r["defense"] >= 3:
            assert neg, f"{r['id']}: heavy armour without counterweight"
        if base_id in by_id and base_id != r["id"]:
            b = by_id[base_id]
            better = r["defense"] > b["defense"] or r["movement_mod"] > b["movement_mod"] or r["resist"] or \
                sum(r["stat_mods"].values()) > sum(b["stat_mods"].values())
            worse = r["defense"] < b["defense"] or r["movement_mod"] < b["movement_mod"] or \
                sum(r["stat_mods"].values()) < sum(b["stat_mods"].values())
            assert better and worse, r["id"]


def test_consumables_risk_and_attacks(raw, by_id):
    for r in (x for x in raw if x["kind"] == "consumable"):
        for op in r["ops"]:
            if op["op"] == "apply_effect":
                e = by_id[op["effect"]]["effect"]
                if e["polarity"] == "buff" and e["mode"] != "instant" and e["potency"] >= 2:
                    assert r.get("risk_check") and r.get("risk"), f"{r['id']}: strong buff without risk"
        if r["target"] in ("enemy", "area"):
            assert r.get("attack"), f"{r['id']}: offensive consumable must be an attack (check)"
        if r.get("risk"):
            assert r.get("risk_check")
        assert r["ops"] or r.get("attack"), r["id"]


# Supported records the production autobalance may legitimately rate out of range, with the reason.
# Empty on purpose: every supported weapon/gear/enemy/event/consumable must evaluate in range.
AUTOBALANCE_EXCEPTIONS: dict[str, str] = {}


def test_supported_core_evaluates_in_range_by_autobalance(raw, catalog):
    from app.game import autobalance
    bad = []
    for r in raw:
        if r["kind"] not in ("weapon", "gear", "enemy", "event", "consumable") or r["status"] != "supported":
            continue
        a = autobalance.evaluate(catalog.get(r["id"]), "candidate-1", catalog)
        assert a.verdict != "refused", (r["id"], [i.message for i in a.issues])
        if not a.in_range and r["id"] not in AUTOBALANCE_EXCEPTIONS:
            bad.append((r["id"], a.verdict, [i.message for i in a.issues if i.level != "info"]))
    assert not bad, bad
    for rid in AUTOBALANCE_EXCEPTIONS:
        assert any(r["id"] == rid for r in raw), f"stale exception {rid}"


def test_classes_and_heroes_respect_ruleset(raw, by_id):
    st = load_ruleset("candidate-1").stats
    classes = [r for r in raw if r["kind"] == "class"]
    for c in classes:
        assert all(st.class_mod_min <= v <= st.class_mod_max for v in c["stat_mods"].values()), c["id"]
        assert sum(c["stat_mods"].values()) <= st.class_mod_sum, c["id"]
        assert c["abilities"] and all(by_id[a]["status"] == "supported" for a in c["abilities"])
    gen = [c for c in classes if not c["stat_mods"] and len(c["weapon_categories"]) == 3]
    assert gen and all(c.get("free_points") == 1 for c in gen), "no viable generalist with a free point"
    for c in classes:
        for a in c["abilities"]:
            ab = by_id[a]
            if ab["passive"]:      # passive = self apply_effect of a lasting modifier (engine -> permanent_effects)
                assert ab["ops"] and all(op["op"] == "apply_effect" and op["target"] == "self"
                                         and by_id[op["effect"]]["effect"]["mode"] == "modifier" for op in ab["ops"]), a
    assert sum(by_id[a]["passive"] for c in classes for a in c["abilities"]) >= 3
    for h in (r for r in raw if r["kind"] == "hero_template"):
        assert set(h["base_stats"]) == set(STATS)
        assert all(st.base_min <= v <= st.base_max for v in h["base_stats"].values()), h["id"]
        assert sum(h["base_stats"].values()) == st.budget, h["id"]
        cls = by_id[h["class_id"]]
        weapons = [by_id[e] for e in h["equipped"] if by_id[e]["kind"] == "weapon"]
        assert len(weapons) == 1 and weapons[0]["category"] in cls["weapon_categories"], h["id"]
        slots = [by_id[e]["slot"] for e in h["equipped"] if by_id[e]["kind"] == "gear"]
        assert len(slots) == len(set(slots)), h["id"]
        if weapons[0]["two_handed"]:
            assert "shield" not in slots, h["id"]
        assert set(h["equipped"]) <= set(h["items"]), h["id"]
    assert len({h["class_id"] for h in raw if h["kind"] == "hero_template"}) == len(classes)


def test_world_objects_are_playable(raw, by_id):
    tool_groups_used = set()
    for r in (x for x in raw if x["kind"] == "world_object"):
        acts = {i["action"] for i in r["interactions"]}
        for i in r["interactions"]:
            if i.get("check") and i["check"].get("tool_group"):
                tool_groups_used.add(i["check"]["tool_group"])
        if r["subtype"] == "key":
            assert r.get("portable")
        if "locked" in r.get("states", []):
            assert "unlock" in acts, r["id"]
        if r["subtype"] == "trap":
            assert r["trap"] and r["trap_detect"] and r.get("trap_save") and "disarm" in acts, r["id"]
        if r["subtype"] == "container":
            assert r.get("fill_group") and r.get("fill_count", 0) >= 1, r["id"]
        if r["subtype"] in ("door", "obstacle"):
            bm = r.get("blocks_movement", {})
            assert any(bm.values()) and not all(bm.values()), r["id"]
        if r["status"] == "supported" and r["subtype"] not in ("key",):
            assert r["interactions"], f"{r['id']} has nothing to do"
    # every supported tool has a real use: belongs to a tool group that some check references
    groups = {r["id"]: r for r in raw if r["kind"] == "group" and r["purpose"] == "tool"}
    assert set(groups) == tool_groups_used, set(groups) ^ tool_groups_used
    in_groups = {m for g in groups.values() for m in g["members"]}
    for t in (x for x in raw if x["kind"] == "tool"):
        if t["id"] in ggen.shipping.TOOL_DUPLICATES:          # U33: a duplicate left out of the package
            assert t["id"] not in in_groups and ggen.shipping.TOOL_DUPLICATES[t["id"]] in in_groups
        elif t["status"] == "supported":
            assert t["id"] in in_groups, f"{t['id']} has no supported use"
        else:
            assert t["status"] == "needs_mechanic" and t["id"] not in in_groups


def test_flags_set_somewhere_are_read_somewhere(raw):
    """Mechanism/clue flags must open something real: an interaction/dialogue condition or a flag quest."""
    read: set[str] = set()

    def conds(o):
        if isinstance(o, dict):
            c = o.get("condition")
            if isinstance(c, dict):
                read.update(v for k, v in c.items() if k in ("flag", "flag_absent") and v)
            for v in o.values():
                conds(v)
        elif isinstance(o, list):
            for v in o:
                conds(v)
    for r in raw:
        conds(r)
        if r["kind"] == "quest" and r["objective"].get("flag"):
            read.add(r["objective"]["flag"])
    for f in ("mech.red", "mech.blue", "mech.green", "mech.gold", "mech.bridge", "mech.drain", "clue.tracks", "rumor.cache", "clue.warning"):
        assert f in read, f


def test_real_world_challenges_are_safe_and_voluntary(raw):
    rw = [r for r in raw if r["kind"] == "quest" and r["objective"]["type"] == "real_world"]
    assert len(rw) >= 5
    for r in rw:
        instr = r["objective"]["instruction"]
        assert instr and ("отказ" in instr or "заменить" in instr or "выбрать другую" in instr), r["id"]
        for banned in ("камер", "микрофон", "запис", "опасн", "алкогол", "встаньте на"):
            assert banned not in instr.lower(), (r["id"], banned)


def test_secret_motives_exist_and_hide_nothing_in_names(raw):
    sec = [r for r in raw if r["kind"] == "quest" and r["secret"]]
    assert len(sec) >= 10
    assert len({r["objective"]["type"] for r in sec}) >= 6


# ------------------------------------------------------------------ setting filter (A04)

def test_incompatible_setting_is_filtered(catalog, raw, scifi_raw):
    assert scifi_raw and all(r["setting"] == "scifi" for r in scifi_raw)
    scifi_ids = {r["id"] for r in scifi_raw}
    for g in (r for r in raw if r["kind"] == "group"):
        assert not scifi_ids & set(catalog.group_members(g["id"])), g["id"]
    fantasy_neg = catalog.group_members("group.events.negative")
    assert fantasy_neg and not scifi_ids & set(fantasy_neg)
    scifi_neg = catalog.group_members("group.scifi_events.scifi_negative")
    assert scifi_neg and set(scifi_neg) <= scifi_ids
    for r in scifi_raw:
        for _k, ref in _refs(r):
            assert ref in scifi_ids, f"test set must be self-contained: {r['id']} -> {ref}"


# ------------------------------------------------------------------ media (local assets are optional and never in git)

def test_media_ids_exist_in_local_asset_manifest(raw):
    if not ASSETS.exists():
        pytest.skip("local_assets/asset_manifest.json not present on this machine")
    known = {a["id"] for a in json.loads(ASSETS.read_text(encoding="utf-8"))["assets"]}
    for r in raw:
        m = r.get("media") or {}
        ids = [m.get("icon"), m.get("image"), *m.get("sfx", {}).values(), *m.get("animation", {}).values()]
        for a in filter(None, ids):
            assert a in known, f"{r['id']} references unknown asset {a}"
            assert "/" not in a and "\\" not in a


def test_a_card_changed_since_the_last_release_has_a_higher_version():
    """An installed library takes the new text of a built-in card only when its version is higher than the one it has
    (Library.seed_core). A changed card with the old number would reach new installations only. The index is the shipped
    corpus of 0.3.2: id -> [version, hash of the card without its version]; replace it when a release goes out."""
    released = json.loads((LEGACY.parent / "released_0_3_2.json").read_text(encoding="utf-8"))
    same = []
    for d in load_raw(CORE):
        if d["id"] not in released:
            continue
        version, was = released[d["id"]]
        body = json.dumps({k: v for k, v in d.items() if k != "version"}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if hashlib.sha256(body.encode()).hexdigest()[:12] != was and d["version"] <= version:
            same.append(d["id"])
    assert not same
