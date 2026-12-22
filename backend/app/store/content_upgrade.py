"""Built-in content upgrade of an EXISTING store (P0 of the 2026-12-17 manual test round).

A store keeps what an earlier build installed: the core library at its seeded versions and every built-in
campaign published once against it. A newer build that corrects built-in content (e.g. the D13 stat fixes of
the ready-made heroes: corpus revision 2) used to reach only a NEW data folder, so on an existing one the
launch catalog kept offering versions whose pinned templates the current rules refuse.

On every start of the application on an existing store this module

1. compares a stamp of the shipped content (core corpus, built-in campaign folders, rulesets) with the one the
   store last saw; nothing else happens when it is unchanged;
2. takes a consistent backup (``db.backup``) before the first write; without a backup nothing is changed;
3. imports core entries that are NEW to the corpus since the last seed (an entry the owner deleted is not
   brought back) and upgrades built-in entries still at the version a build wrote (``managed``) — an owner's
   edit (a higher version) is never overwritten;
4. per built-in campaign: imports missing campaign definitions, upgrades changed untouched ones, creates
   missing maps, refreshes the draft when the owner never edited it, and publishes a NEW version only when the
   resolved content differs from the latest published one (the version number is not part of the hash).

Published versions are immutable: a playthrough keeps the version (and ruleset snapshot) it pinned; only new
games use the new version. A campaign the owner edited is reported, never republished behind their back.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.store.db import DefinitionRow, Store, StoreMeta, backup

log = logging.getLogger("tablebound.store")

META_STAMP = "builtin_stamp"
META_MANAGED = "builtin_managed"
META_RETIRED = "builtin_retired"


def retired_campaigns(store: Store) -> set[str]:
    """Built-in campaigns an earlier build shipped and this one no longer does: kept with every published
    version (a save pinned to one keeps working), only no longer offered for a new game."""
    raw = _meta(store, META_RETIRED)
    try:
        return set(json.loads(raw)) if raw else set()
    except ValueError:
        return set()
RULESETS_DIR = Path(__file__).resolve().parents[1] / "game" / "data"


def _canon(d: Any) -> str:
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_stamp(core_dir: Path | None = None, campaigns_dir: Path | None = None) -> str:
    """sha256 over every shipped content file (path + bytes, line endings normalised): core corpus, built-in
    campaigns, rulesets."""
    from app.game.builtin_campaigns import CAMPAIGNS_DIR, EXTRA_CORE_DIRS
    from app.store.library import CORE_DIR

    h = hashlib.sha256()
    extra = EXTRA_CORE_DIRS if core_dir is None else []
    for root in (core_dir or CORE_DIR, *extra, campaigns_dir or CAMPAIGNS_DIR, RULESETS_DIR):
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*.json")):
            h.update(p.relative_to(root).as_posix().encode())
            h.update(b"\0")
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))   # a CRLF checkout is the same content
    return h.hexdigest()


def _meta(store: Store, key: str) -> str | None:
    with store.sm() as db:
        r = db.get(StoreMeta, key)
        return r.value if r else None


def _set_meta(store: Store, **values: str) -> None:
    with store.lock, store.sm() as db:
        for k, v in values.items():
            r = db.get(StoreMeta, k)
            if r is None:
                db.add(StoreMeta(key=k, value=v))
            else:
                r.value = v
        db.commit()


def load_managed(store: Store) -> dict | None:
    raw = _meta(store, META_MANAGED)
    if raw is None:
        return None
    try:
        m = json.loads(raw)
    except ValueError:
        return None
    return m if isinstance(m, dict) else None


def _core_ids(core_dir: Path | None) -> set[str]:
    from app.game.builtin_campaigns import core_files
    from app.store.library import CORE_DIR

    ids: set[str] = set()
    for p in core_files(core_dir or CORE_DIR, extras=core_dir is None):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = raw.get("definitions", raw.get("items")) if isinstance(raw, dict) and "kind" not in raw else raw
        for e in entries if isinstance(entries, list) else [entries]:
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                ids.add(e["id"])
    return ids


def _core_entries(core_dir: Path | None) -> dict[str, dict]:
    """The valid core entries of this build in the form the store keeps them, by id."""
    from app.game.builtin_campaigns import _entries, core_files
    from app.store.errors import StoreError
    from app.store.library import CORE_DIR, validate_definition

    out: dict[str, dict] = {}
    for p in core_files(core_dir or CORE_DIR, extras=core_dir is None):
        try:
            raw = _entries(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        for e in raw:
            try:
                d = validate_definition(e)
            except StoreError:
                continue
            out[d["id"]] = d
    return out


def record_fresh_install(store: Store, core_dir: Path | None = None, campaigns_dir: Path | None = None) -> None:
    """A newly created store: everything was just written by this build — remember what and from which content."""
    from app.store.campaigns import Campaigns

    with store.sm() as db:
        defs = {r.id: r.version for r in db.scalars(select(DefinitionRow).where(DefinitionRow.superseded == 0))
                if r.origin in ("builtin", "procedural")}
    drafts = {c["id"]: Campaigns(store).get(c["id"])["rev"] for c in Campaigns(store).list()}
    managed = {"core_ids": sorted(_core_ids(core_dir)), "defs": defs, "drafts": drafts}
    _set_meta(store, **{META_MANAGED: _canon(managed), META_STAMP: content_stamp(core_dir, campaigns_dir)})


def _free_name(name: str, taken: set[str]) -> str:
    """``name`` itself, or a marked one when another entry already holds it: the map or definition an earlier
    build shipped under another id, or the owner's own. A taken title never keeps the new content away."""
    from app.game.catalog import normalize_name

    n, out = 1, name
    while normalize_name(out) in taken:
        tail = " (новая)" if n == 1 else f" (новая {n})"
        out, n = name[:80 - len(tail)].rstrip() + tail, n + 1
    return out


def upgrade_builtin_content(store: Store, *, core_dir: Path | None = None, campaigns_dir: Path | None = None,
                            ids: list[str] | None = None, force: bool = False) -> dict:
    """See the module docstring. Returns a report; never raises for content problems (they are reported)."""
    from app.game.builtin_campaigns import builtin_ids, import_media, load_builtin
    from app.game.catalog import normalize_name
    from app.store.campaigns import Campaigns, validate_campaign
    from app.store.errors import StoreError
    from app.store.library import Library, validate_definition
    from app.store.maps import Maps

    stamp = content_stamp(core_dir, campaigns_dir)
    report: dict[str, Any] = {"changed": False, "backup": None, "core": None, "campaigns": {}}
    if not force and _meta(store, META_STAMP) == stamp:
        return report
    report["changed"] = True
    managed = load_managed(store)
    legacy = managed is None
    corpus_ids = _core_ids(core_dir)
    if legacy:
        # A store from a build that kept no record: every core id the corpus had then is in the store or was
        # deleted by its owner -> import nothing missing; versions default to 1 (the seeded one), drafts to rev 1.
        managed = {"core_ids": sorted(corpus_ids), "defs": {}, "drafts": {}}
    mdefs: dict[str, int] = {k: int(v) for k, v in (managed.get("defs") or {}).items()}
    mdrafts: dict[str, int] = {k: int(v) for k, v in (managed.get("drafts") or {}).items()}

    try:
        report["backup"] = backup(store, "content-upgrade").name
    except Exception as e:  # noqa: BLE001 - without a backup the existing data is not touched
        log.exception("content upgrade skipped: no backup")
        report["error"] = f"backup_failed: {type(e).__name__}"
        return report

    lib, maps_svc = Library(store), Maps(store)
    camps = Campaigns(store, lib, maps_svc)

    # An upgrade that was cut (a closed window, a power cut) has written some entries without noting them down: what
    # is stored exactly as this build writes it is this build's own work, not the owner's edit.
    with store.sm() as db:
        for did, d in _core_entries(core_dir).items():
            row = lib._current(db, did)
            if row is not None and row.version == d.get("version") and row.version != mdefs.get(did, 1) \
                    and _canon({**json.loads(row.data_json), "version": 0}) == _canon({**d, "version": 0}):
                mdefs[did] = row.version
    new_core = corpus_ids - set(managed.get("core_ids") or [])
    core = lib.seed_core(core_dir, import_ids=new_core, managed=mdefs)
    with store.sm() as db:
        for did in core.get("upgraded", []):
            row = lib._current(db, did)
            if row is not None:
                mdefs[did] = row.version
    report["core"] = {"imported": core.get("imported", 0), "upgraded": len(core.get("upgraded", [])),
                      "conflicts": len(core.get("conflicts", []))}

    for cid in (ids if ids is not None else builtin_ids(campaigns_dir)):
        entry: dict[str, Any] = {"defs_imported": 0, "defs_upgraded": 0, "maps_created": 0, "draft": "kept",
                                 "published": None}
        report["campaigns"][cid] = entry
        try:
            b = load_builtin(cid, campaigns_dir)
            pics = import_media(store, b)          # the campaign's own map backgrounds (idempotent)
            if pics is not None:
                entry["media"] = pics
            # campaign definitions: changed and untouched -> new version; then missing -> import (an entry
            # renamed by this build has freed its old name by then)
            have = lib.all_current()
            names = {i: normalize_name(d["name"]) for i, d in have.items()}
            renamed: list[str] = []

            def titled(d: dict, names: dict[str, str] = names, renamed: list[str] = renamed) -> dict:
                free = _free_name(d["name"], {n for i, n in names.items() if i != d["id"]})
                if free != d["name"]:
                    renamed.append(d["id"])
                    d = dict(d, name=free)
                return d

            with store.lock, store.sm() as db:
                rows = []
                for d in b.defs:
                    cur = lib._current(db, d["id"])
                    if cur is None:
                        continue
                    stored = json.loads(cur.data_json)
                    want = validate_definition(titled(d))
                    if _canon({**stored, "version": 0}) == _canon({**want, "version": 0}):
                        mdefs[d["id"]] = cur.version        # as this build writes it: a cut upgrade left it here
                        continue
                    if cur.version != mdefs.get(d["id"], 1) or cur.kind != want["kind"]:
                        entry.setdefault("defs_owner_edited", []).append(d["id"])
                        continue
                    rows.append(lib._new_version(db, cur, want))
                    names[d["id"]] = normalize_name(want["name"])
                if rows:
                    lib._commit(db, rows)
                    for r in rows:
                        mdefs[r.id] = r.version
                    entry["defs_upgraded"] = len(rows)
            missing = []
            for d in b.defs:
                if d["id"] not in have:
                    missing.append(titled(d))
                    names[d["id"]] = normalize_name(missing[-1]["name"])
            if missing:
                entry["defs_imported"] = lib.batch_import(missing)["imported"]
            listed = maps_svc.list()
            existing_maps = {(m["id"], m["version"]) for m in listed}
            map_names = {normalize_name(m["name"]) for m in listed}
            for m in sorted(b.maps.values(), key=lambda m: (m.id, m.version)):
                if (m.id, m.version) in existing_maps:
                    with store.sm() as db:
                        snap = maps_svc.snapshot(db, m.id, m.version)
                    if snap is not None and _canon({**snap, "version": 0, "name": ""}) != _canon(
                            {**json.loads(m.model_dump_json()), "version": 0, "name": ""}):
                        entry.setdefault("maps_differ", []).append(f"{m.id}@{m.version}")
                    continue
                if m.version != 1 or any(i == m.id for i, _ in existing_maps):
                    entry.setdefault("maps_not_created", []).append(f"{m.id}@{m.version}")
                    continue
                made = json.loads(m.model_dump_json())
                made["name"] = _free_name(m.name, map_names)
                if made["name"] != m.name:
                    renamed.append(m.id)
                maps_svc.create(made)
                map_names.add(normalize_name(made["name"]))
                entry["maps_created"] += 1
            if renamed:
                entry["renamed"] = renamed
            # the draft: created when absent, refreshed only when the owner never edited it
            want_draft = json.loads(b.campaign.model_dump_json())
            if cid not in {c["id"] for c in camps.list()}:
                camps.create(want_draft)
                entry["draft"] = "created"
            cur = camps.get(cid)
            # the draft of a cut upgrade: already this build's text, not yet noted down and perhaps not published
            untouched = cur["rev"] == mdrafts.get(cid, 1) or _canon(validate_campaign(want_draft)) == _canon(cur["campaign"])
            if untouched:
                if _canon(validate_campaign(want_draft)) != _canon(cur["campaign"]):
                    cur = camps.update(cid, want_draft, expected_rev=cur["rev"])
                    entry["draft"] = "refreshed"
                mdrafts[cid] = cur["rev"]
                res = camps.publish(cid, only_if_changed=True)
                entry["published"] = ("kept" if res.get("unchanged")
                                      else {"version": res["version"], "content_hash": res["content_hash"]})
            else:
                entry["draft"] = "owner_edited"
                entry["published"] = "kept"
        except StoreError as e:
            entry["error"] = e.code
            entry["message"] = str(e.message)[:300]
        except Exception as e:  # noqa: BLE001 - one broken campaign folder never blocks the others or startup
            log.exception("built-in campaign %s not upgraded", cid)
            entry["error"] = type(e).__name__
            entry["message"] = str(e)[:300]

    # 5. a built-in campaign this build no longer ships leaves the new-game catalog (the owner's edited ones stay)
    shipped = set(ids if ids is not None else builtin_ids(campaigns_dir))
    retired = set(retired_campaigns(store))
    for cid in sorted(set(mdrafts) - shipped):
        try:
            if camps.get(cid)["rev"] == mdrafts[cid]:
                retired.add(cid)
        except StoreError:
            continue
    retired -= shipped
    report["retired"] = sorted(retired)
    managed = {"core_ids": sorted(set(managed.get("core_ids") or []) | corpus_ids), "defs": mdefs,
               "drafts": mdrafts}
    values = {META_MANAGED: _canon(managed), META_RETIRED: _canon(sorted(retired))}
    if not any("error" in e for e in report["campaigns"].values()):
        values[META_STAMP] = stamp        # a failed campaign is retried at the next start
    _set_meta(store, **values)
    log.info("built-in content upgrade: %s", _canon({k: v for k, v in report.items() if k != "campaigns"}))
    return report
