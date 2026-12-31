"""Local publication: draft Campaign + maps + catalog -> immutable CampaignVersion (master task §5.4, A05, U04).

1. resolve the fill layer (container contents, group gifts, event pools) with the seed — WITHOUT
   adding keys: a missing dependency must surface as a validation error, never be silently repaired;
2. make every door's open-group binding explicit;
3. shuffle every event pool with the seed (the playthrough draws in this fixed order);
4. validate (``published=True``); any ERROR -> ``PublishRefused`` (nothing is produced);
5. pin snapshots: the maps the scenes use (deep copies, keyed "<id>@<version>") and the definitions the
   campaign references, transitively (groups with their members);
6. ``content_hash`` = sha256 of the canonical (sorted keys, compact) JSON of campaign, maps, defs,
   ruleset id + version and seed. Same inputs + seed -> same hash. The version number is not hashed,
   so republishing unchanged content is recognisable.

``story_hash`` is the same without the book-keeping of the library an edition was published from: an upgraded store holds a
changed entry as version 2 and marks a new one whose name is taken with «(новая)», so its edition of the shipped campaign has
another ``content_hash`` and tells the very same story. What is made for a shipped edition (its finished check, its sound) asks
``tells`` and never compares the content hashes itself.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from app.game import rules as rules_mod
from app.game.catalog import Catalog
from app.game.fill import GroupRequest, _rng, bind_open_groups, fill_campaign
from app.game.proven import issues_of, story_of
from app.game.validate import anonymise, has_errors, map_key, referenced_defs, validate_campaign
from app.game.world import Campaign, CampaignVersion, Issue, MapDef


class PublishRefused(Exception):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        errs = [i for i in issues if i.level == "error"]
        super().__init__(f"publication refused: {len(errs)} error(s): " + "; ".join(f"{i.code}: {i.message}" for i in errs[:5]))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def content_hash(payload: dict) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def story_hash(version: dict) -> str:
    """The content of an edition (a stored version or the payload of its hash) without the numbers and titles its library gave
    to definitions and maps. Words, rules, maps, places, flags and the seed all count."""
    def plain(d: dict, *without: str) -> dict:
        return {k: v for k, v in d.items() if k not in without}
    return content_hash({"campaign": version["campaign"], "defs": {k: plain(d, "version", "name") for k, d in version["defs"].items()},
                         "maps": {k: plain(m, "name") for k, m in version["maps"].items()}, "seed": version["seed"],
                         "ruleset": version["ruleset"], "ruleset_version": version["ruleset_version"], "ruleset_hash": version.get("ruleset_hash")})


_stories: dict[str, str] = {}       # content hash of an edition (immutable) -> its story: this is asked with every view


def tells(version: dict, edition: str) -> bool:
    """Is this stored version the shipped edition with that content hash, as this very library has published it?"""
    h = version.get("content_hash")
    if not h or h == edition:
        return h == edition
    want = story_of(edition)
    if want is None:
        return False
    if h not in _stories:
        if len(_stories) > 200:     # test games of the workshop have a hash of their own each
            _stories.clear()
        _stories[h] = story_hash(version)
    return _stories[h] == want


def _shuffle_pools(c: Campaign, seed: int) -> Campaign:
    scenes = []
    for s in c.scenes:
        if s.event_pool is not None and s.event_pool.events:
            ev = list(s.event_pool.events)
            _rng(seed, s.id, "shuffle").shuffle(ev)
            s = s.model_copy(update={"event_pool": s.event_pool.model_copy(update={"events": ev})})
        scenes.append(s)
    upd: dict = {"scenes": scenes}
    if c.global_events is not None and c.global_events.events:
        ev = list(c.global_events.events)
        _rng(seed, "global", "shuffle").shuffle(ev)
        upd["global_events"] = c.global_events.model_copy(update={"events": ev})
    return c.model_copy(update=upd)


def prepare_for_publication(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog, *, seed: int | None = None,
                            ruleset: rules_mod.Ruleset | None = None,
                            requests: Iterable[GroupRequest] = ()) -> tuple[Campaign, list[Issue]]:
    """Steps 1–3 (no validation): the resolved campaign + the fill issues."""
    seed = campaign.seed if seed is None else seed
    fr = fill_campaign(campaign, maps, catalog, seed=seed, requests=requests, ruleset=ruleset, reserve_deps=False)
    c = bind_open_groups(fr.campaign, maps, catalog)
    c = _shuffle_pools(c, seed)
    return c.model_copy(update={"seed": seed}), fr.issues


def publish_campaign(campaign: Campaign, maps: dict[str, MapDef], catalog: Catalog, *, version: int = 1,
                     seed: int | None = None, ruleset: rules_mod.Ruleset | None = None, blind: bool = False,
                     requests: Iterable[GroupRequest] = (), proven: bool = True) -> CampaignVersion:
    """Resolve, validate and freeze a draft. Raises ``PublishRefused`` on any validation/fill error.
    proven: a shipped campaign takes the finished answer of the same check (``app.game.proven``)."""
    try:
        rs = ruleset or rules_mod.load(campaign.ruleset)
    except (KeyError, ValueError):
        raise PublishRefused([Issue(level="error", code="ruleset_unknown",
                                    message=f"ruleset '{campaign.ruleset}' cannot be loaded")])
    seed = campaign.seed if seed is None else seed
    c, fill_issues = prepare_for_publication(campaign, maps, catalog, seed=seed, ruleset=rs, requests=requests)
    fill_errors = [i for i in fill_issues if i.level == "error"]
    if blind:
        fill_errors = anonymise(fill_errors, c)
    known, payload = _snapshot(c, maps, catalog, rs, seed) if proven and not blind else (None, {})
    done = issues_of(known["content_hash"], story_hash(payload)) if known else None
    issues = fill_errors + (validate_campaign(c, maps, catalog, rs, blind=blind, published=True) if done is None else done)
    if has_errors(issues):
        raise PublishRefused(issues)
    known = known or _snapshot(c, maps, catalog, rs, seed)[0]
    return CampaignVersion(campaign_id=c.id, version=version, campaign=c, ruleset=rs.id, ruleset_version=rs.version, seed=seed,
                           issues=issues, **known)


def _snapshot(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, seed: int) -> tuple[dict | None, dict]:
    """Step 5–6: what the version pins with its hash, and what was hashed. None: a scene names a map there is not (the check says it)."""
    used = sorted({map_key(s.map_id, s.map_version) for s in c.scenes})
    if not all(k in maps for k in used):
        return None, {}
    map_snap = {k: maps[k].model_copy(deep=True) for k in used}
    found, _ = referenced_defs(c, maps, catalog)
    if not all(r in catalog.defs for r in found):
        return None, {}
    defs = {r: catalog.defs[r].model_dump(mode="json") for r in sorted(found)}
    snap = rs.model_dump(mode="json")
    rhash = rules_mod.ruleset_hash(rs)
    payload = {"campaign": c.model_dump(mode="json"), "maps": {k: m.model_dump(mode="json") for k, m in map_snap.items()},
               "defs": defs, "ruleset": rs.id, "ruleset_version": rs.version, "seed": seed,
               "ruleset_snapshot": snap, "ruleset_hash": rhash}
    return {"maps": map_snap, "defs": defs, "ruleset_snapshot": snap, "ruleset_hash": rhash, "content_hash": content_hash(payload)}, payload


def version_hash(v: CampaignVersion) -> str:
    """Recompute the content hash of a stored version (integrity check after load/import)."""
    return content_hash({"campaign": v.campaign.model_dump(mode="json"),
                         "maps": {k: m.model_dump(mode="json") for k, m in v.maps.items()},
                         "defs": v.defs, "ruleset": v.ruleset, "ruleset_version": v.ruleset_version, "seed": v.seed,
                         **({"ruleset_snapshot": v.ruleset_snapshot, "ruleset_hash": v.ruleset_hash}
                            if v.ruleset_snapshot is not None else {})})
