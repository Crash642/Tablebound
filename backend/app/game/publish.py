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
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from app.game import rules as rules_mod
from app.game.catalog import Catalog
from app.game.fill import GroupRequest, _rng, bind_open_groups, fill_campaign
from app.game.proven import issues_of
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
    known = _snapshot(c, maps, catalog, rs, seed) if proven and not blind else None
    done = issues_of(known["content_hash"]) if known else None
    issues = fill_errors + (validate_campaign(c, maps, catalog, rs, blind=blind, published=True) if done is None else done)
    if has_errors(issues):
        raise PublishRefused(issues)
    known = known or _snapshot(c, maps, catalog, rs, seed)
    return CampaignVersion(campaign_id=c.id, version=version, campaign=c, ruleset=rs.id, ruleset_version=rs.version, seed=seed,
                           issues=issues, **known)


def _snapshot(c: Campaign, maps: dict[str, MapDef], catalog: Catalog, rs: rules_mod.Ruleset, seed: int) -> dict | None:
    """Step 5–6: what the version pins, and its hash. None: a scene names a map there is not (the check says it)."""
    used = sorted({map_key(s.map_id, s.map_version) for s in c.scenes})
    if not all(k in maps for k in used):
        return None
    map_snap = {k: maps[k].model_copy(deep=True) for k in used}
    found, _ = referenced_defs(c, maps, catalog)
    if not all(r in catalog.defs for r in found):
        return None
    defs = {r: catalog.defs[r].model_dump(mode="json") for r in sorted(found)}
    snap = rs.model_dump(mode="json")
    rhash = rules_mod.ruleset_hash(rs)
    payload = {"campaign": c.model_dump(mode="json"), "maps": {k: m.model_dump(mode="json") for k, m in map_snap.items()},
               "defs": defs, "ruleset": rs.id, "ruleset_version": rs.version, "seed": seed,
               "ruleset_snapshot": snap, "ruleset_hash": rhash}
    return {"maps": map_snap, "defs": defs, "ruleset_snapshot": snap, "ruleset_hash": rhash, "content_hash": content_hash(payload)}


def version_hash(v: CampaignVersion) -> str:
    """Recompute the content hash of a stored version (integrity check after load/import)."""
    return content_hash({"campaign": v.campaign.model_dump(mode="json"),
                         "maps": {k: m.model_dump(mode="json") for k, m in v.maps.items()},
                         "defs": v.defs, "ruleset": v.ruleset, "ruleset_version": v.ruleset_version, "seed": v.seed,
                         **({"ruleset_snapshot": v.ruleset_snapshot, "ruleset_hash": v.ruleset_hash}
                            if v.ruleset_snapshot is not None else {})})
