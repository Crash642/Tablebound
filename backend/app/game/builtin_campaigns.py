"""Built-in original campaigns (rules v2): load from ``content/campaigns/<id>/`` and publish them.

Layout of one campaign folder (all original content, no third-party media; media fields hold local
asset ids only, everything works without the media pack):

    campaign.json        world.Campaign (draft; ``seed`` fixes the publication)
    maps/<map id>.json   world.MapDef, one file per map version used by the scenes
    defs.json            {"campaign": <id>, "definitions": [...]} — campaign-bound definitions (boss, story
                         NPCs/dialogues/items, quests, own events/groups) in the catalog schema
    variants/<name>.json optional campaign drafts used as fixtures (e.g. a NEGATIVE variant that validation
                         must reject); never installed or published

Every definition name is unique against the core corpus and every other built-in campaign by
``catalog.normalize_name``; ids never collide. ``publish_builtin`` is pure (same files + seed -> same
content hash). ``install_builtin(store)`` imports the definitions/maps/drafts into a format-2 store
through the store services and publishes each campaign once (idempotent; existing entries are kept).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from pydantic import TypeAdapter

from app.game import rules as rules_mod
from app.game.catalog import Catalog, Definition, normalize_name
from app.game.world import Campaign, CampaignVersion, Issue, MapDef

ROOT = Path(__file__).resolve().parents[2] / "content"
CAMPAIGNS_DIR = ROOT / "campaigns"
CORE_DIR = ROOT / "library" / "core"
# Extra campaign folders searched after CAMPAIGNS_DIR. Empty in the product; the regression suite adds its
# fixture campaigns (backend/tests/fixtures/campaigns) here, so they are never shipped or installed for players.
# The end-to-end suites pass the same folder to a real server through TABLETOP_EXTRA_CAMPAIGNS (os.pathsep list).
EXTRA_DIRS: list[Path] = [Path(x) for x in os.environ.get("TABLETOP_EXTRA_CAMPAIGNS", "").split(os.pathsep) if x]
# Extra corpus folders read after CORE_DIR, the same way: empty in the product; the regression suite adds the legacy
# story templates its fixture campaigns need (backend/tests/fixtures/library/core, TABLETOP_EXTRA_CORE).
EXTRA_CORE_DIRS: list[Path] = [Path(x) for x in os.environ.get("TABLETOP_EXTRA_CORE", "").split(os.pathsep) if x]
_DEF = TypeAdapter(Definition)


class BuiltinError(ValueError):
    """A built-in campaign folder is malformed or collides with the corpus / another campaign."""


@dataclass(frozen=True)
class Builtin:
    id: str
    path: Path
    campaign: Campaign
    maps: dict[str, MapDef]                 # "<id>@<version>" -> map
    defs: list[dict] = field(default_factory=list)   # canonical JSON of the campaign definitions

    def def_ids(self) -> list[str]:
        return [d["id"] for d in self.defs]


# ------------------------------------------------------------------------------ corpus

def _entries(raw: Any) -> list[dict]:
    if isinstance(raw, dict) and "kind" not in raw:
        raw = raw.get("definitions", raw.get("items", []))
    if isinstance(raw, dict):
        raw = [raw]
    return list(raw)


def core_files(core_dir: Path | None = None, *, extras: bool | None = None) -> list[Path]:
    """The corpus definition files of ``core_dir`` (default CORE_DIR), then of every EXTRA_CORE_DIRS folder when
    ``extras`` (default: only when no folder was named). manifest.json is metadata, not definitions."""
    if extras is None:
        extras = core_dir is None
    dirs = [core_dir or CORE_DIR, *(EXTRA_CORE_DIRS if extras else [])]
    return [p for d in dirs if d.is_dir() for p in sorted(d.glob("*.json")) if p.name != "manifest.json"]


@lru_cache(maxsize=1)
def _core_raw() -> tuple[str, ...]:
    out: list[str] = []
    for path in core_files():
        for e in _entries(json.loads(path.read_text(encoding="utf-8"))):
            out.append(json.dumps(e, ensure_ascii=False, sort_keys=True))
    return tuple(out)


def core_definitions() -> list[dict]:
    """Canonical JSON of every valid core corpus definition (invalid entries are skipped, as the store does)."""
    out = []
    for s in _core_raw():
        try:
            out.append(json.loads(_DEF.validate_python(json.loads(s)).model_dump_json()))
        except ValueError:
            continue
    return out


def core_catalog() -> Catalog:
    return Catalog(defs={d["id"]: _DEF.validate_python(d) for d in core_definitions()})


# ------------------------------------------------------------------------------ loading

def _dirs(root: Path | None) -> list[Path]:
    return [root] if root is not None else [CAMPAIGNS_DIR, *EXTRA_DIRS]


def builtin_ids(root: Path | None = None) -> list[str]:
    out: set[str] = set()
    for r in _dirs(root):
        if r.is_dir():
            out |= {p.name for p in r.iterdir() if (p / "campaign.json").is_file()}
    return sorted(out)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BuiltinError(f"{path.name}: unreadable ({type(e).__name__})") from None


def load_builtin(cid: str, root: Path | None = None, *, variant: str | None = None) -> Builtin:
    """Load one campaign folder (or one of its ``variants/<name>.json`` drafts with the same maps/defs)."""
    d = next((r / cid for r in _dirs(root) if (r / cid).is_dir()), _dirs(root)[0] / cid)
    src = d / "campaign.json" if variant is None else d / "variants" / f"{variant}.json"
    if not src.is_file():
        raise BuiltinError(f"campaign '{cid}'{'' if variant is None else ' variant ' + variant} not found")
    campaign = Campaign.model_validate(_read(src))
    if variant is None and campaign.id != cid:
        raise BuiltinError(f"campaign id '{campaign.id}' differs from its folder '{cid}'")
    maps: dict[str, MapDef] = {}
    for mp in sorted((d / "maps").glob("*.json")) if (d / "maps").is_dir() else []:
        m = MapDef.model_validate(_read(mp))
        key = f"{m.id}@{m.version}"
        if key in maps:
            raise BuiltinError(f"map {key} defined twice in '{cid}'")
        maps[key] = m
    defs: list[dict] = []
    if (d / "defs.json").is_file():
        for i, e in enumerate(_entries(_read(d / "defs.json"))):
            try:
                defs.append(json.loads(_DEF.validate_python(e).model_dump_json()))
            except ValueError as err:
                raise BuiltinError(f"{cid}/defs.json[{i}]: {str(err).splitlines()[0]}") from None
    ids = [x["id"] for x in defs]
    if len(ids) != len(set(ids)):
        raise BuiltinError(f"{cid}/defs.json: duplicate ids")
    return Builtin(id=campaign.id, path=d, campaign=campaign, maps=maps, defs=defs)


def load_all(root: Path | None = None) -> list[Builtin]:
    return [load_builtin(cid, root) for cid in builtin_ids(root)]


def catalog_for(builtins: Iterable[Builtin], base: Catalog | None = None) -> Catalog:
    """Corpus (or ``base``) + the campaigns' own definitions. Id or normalized-name collisions are refused."""
    cat = core_catalog() if base is None else base
    defs: dict[str, Any] = dict(cat.defs)
    names: dict[str, str] = {normalize_name(d.name): d.id for d in defs.values()}
    for b in builtins:
        for raw in b.defs:
            if raw["id"] in defs:
                if json.loads(defs[raw["id"]].model_dump_json()) == raw:
                    continue          # the same definition already present (e.g. the store already holds it)
                raise BuiltinError(f"{b.id}: definition id '{raw['id']}' already exists")
            key = normalize_name(raw["name"])
            if key in names:
                raise BuiltinError(f"{b.id}: name '{raw['name']}' is already used by {names[key]}")
            names[key] = raw["id"]
            defs[raw["id"]] = _DEF.validate_python(raw)
    return Catalog(defs=defs)


# ------------------------------------------------------------------------------ validate / publish

def validate_builtin(b: Builtin, catalog: Catalog | None = None, *, blind: bool = False) -> list[Issue]:
    """Validation of the RESOLVED draft (fill + pool shuffle with the campaign seed), as publication sees it."""
    from app.game.publish import prepare_for_publication
    from app.game.validate import validate_campaign

    cat = catalog or catalog_for([b])
    rs = rules_mod.load(b.campaign.ruleset)
    c, fill_issues = prepare_for_publication(b.campaign, b.maps, cat, ruleset=rs)
    return [i for i in fill_issues if i.level == "error"] + validate_campaign(c, b.maps, cat, rs, blind=blind)


def publish_builtin(b: Builtin, catalog: Catalog | None = None, *, version: int = 1, proven: bool = True) -> CampaignVersion:
    """Publish with the campaign's own seed (proven: see ``publish_campaign``). Raises ``publish.PublishRefused`` on any validation error."""
    from app.game.publish import publish_campaign

    cat = catalog or catalog_for([b])
    return publish_campaign(b.campaign, b.maps, cat, version=version, ruleset=rules_mod.load(b.campaign.ruleset), proven=proven)


# ------------------------------------------------------------------------------ store seeding

def import_media(store: Any, b: Builtin) -> dict | None:
    """The campaign's own media pack (``media/asset_manifest.json``: map backgrounds made by tools/llm/mapart.py,
    the narration voice-over made by tools/llm/voice.py) through the ordinary validated media import (format,
    size, sha256, safe paths, licence → exportable; idempotent). None when the campaign ships no media; the game
    draws its own terrain and shows the text only then."""
    from app.store import media

    manifest = b.path / "media" / "asset_manifest.json"
    if not manifest.is_file():
        return None
    rep = media.import_pack(store, manifest)
    return {"imported": rep.get("imported", 0), "unchanged": rep.get("unchanged", 0), "problems": rep.get("problems", [])}


def install_builtin(store: Any, ids: Iterable[str] | None = None, root: Path | None = None) -> dict:
    """Import + publish built-in campaigns into a format-2 store (idempotent).

    Order per campaign: definitions missing from the library (all-or-nothing batch through
    ``Library.batch_import``) -> maps missing from the store -> the campaign draft (if absent) ->
    one publication through ``Campaigns.publish`` when the campaign has no published version yet.
    An existing definition/map/draft is never overwritten; problems are reported per campaign.
    """
    from app.store.campaigns import Campaigns
    from app.store.errors import StoreError
    from app.store.library import Library
    from app.store.maps import Maps

    lib, maps_svc = Library(store), Maps(store)
    camps = Campaigns(store, lib, maps_svc)
    report: dict[str, Any] = {"campaigns": {}}
    wanted = list(ids) if ids is not None else builtin_ids(root)
    for cid in wanted:
        entry: dict[str, Any] = {"defs_imported": 0, "maps_created": 0, "draft": "kept", "published": None}
        report["campaigns"][cid] = entry
        try:
            b = load_builtin(cid, root)
            pics = import_media(store, b)
            if pics is not None:
                entry["media"] = pics
            have = set(lib.all_current())
            new_defs = [d for d in b.defs if d["id"] not in have]
            if new_defs:
                entry["defs_imported"] = lib.batch_import(new_defs)["imported"]
            existing_maps = {(m["id"], m["version"]) for m in maps_svc.list()}
            for m in sorted(b.maps.values(), key=lambda m: (m.id, m.version)):
                if (m.id, m.version) in existing_maps:
                    continue
                if m.version != 1:
                    raise BuiltinError(f"map {m.id} v{m.version}: only version 1 can be created in a fresh store")
                maps_svc.create(json.loads(m.model_dump_json()))
                entry["maps_created"] += 1
            if cid not in {c["id"] for c in camps.list()}:
                camps.create(json.loads(b.campaign.model_dump_json()))
                entry["draft"] = "created"
            if not camps.versions(cid):
                res = camps.publish(cid)
                entry["published"] = {"version": res["version"], "content_hash": res["content_hash"]}
            else:
                entry["published"] = "kept"
        except (BuiltinError, StoreError) as e:
            entry["error"] = getattr(e, "code", type(e).__name__)
            entry["message"] = str(getattr(e, "message", e))[:300]
    return report


__all__ = ["Builtin", "BuiltinError", "CAMPAIGNS_DIR", "builtin_ids", "load_builtin", "load_all", "catalog_for",
           "core_catalog", "core_definitions", "validate_builtin", "publish_builtin", "install_builtin", "import_media"]
