"""The library: resolve `<pack>:<asset>` refs, search by context, pin versions (A1.2, A1.3, A1.5, A1.8).

Built-in `tb.core` is virtual: the existing DEMO_MAPS become `tb.core:map.<key>` (files stay in
assets/demo and keep their URLs) plus neutral fallbacks per category (no file: a missing image
shows nothing, it never turns into another map).

Context ("world tree") is a dotted path: fantasy.kingdom.village. An asset fits a requested
context when one is a prefix of the other (the village sees kingdom-wide and tavern-level
assets, never scifi.station); `core` fits everywhere. Anything else needs an explicit, per-ref
`allow` entry written by the author of a set or scenario — there is no global "allow all".

Search results and refs never contain file paths. Spoiler assets are left out of search unless
the caller is an authoring surface.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import config
from app.demo import DEMO_MAPS
from app.domain.state import ContentLock, LockedAsset
from app.library.manifest import REF, Problem, parse_version
from app.storage.db import LibraryAssetRow, PackRow

CORE = "tb.core"
CORE_VERSION = "1.0.0"
CORE_FALLBACK_CATEGORIES = ("map", "tile", "portrait", "token", "item_icon", "ability_icon", "illustration",
                            "vfx", "music", "ambience", "sfx")


@dataclass(frozen=True)
class Asset:
    ref: str
    pack: str
    version: str
    asset_id: str
    category: str
    sha256: str | None
    mime: str | None
    meta: dict[str, Any] = field(default_factory=dict)
    path: Path | None = None  # server-side only, never returned to a client

    @property
    def contexts(self) -> list[str]:
        return list(self.meta.get("context") or [])

    @property
    def tags(self) -> list[str]:
        return list(self.meta.get("tags") or [])

    def public(self, lang: str = "ru") -> dict[str, Any]:
        """What a client may see: no path, no file name."""
        from app.library.manifest import loc
        m = self.meta.get("map")
        return {"ref": self.ref, "category": self.category, "pack": self.pack, "version": self.version,
                "title": loc(self.meta.get("title"), lang) or self.asset_id, "tags": self.tags,
                "context": self.contexts, "map": m, "spoiler": bool(self.meta.get("spoiler"))}

    def url(self) -> str | None:
        if self.pack == CORE:
            return self.meta.get("url")
        return f"/api/library/blob/{self.sha256}" if self.sha256 else None


def context_fits(asset_contexts: list[str], wanted: str | None) -> bool:
    if wanted is None:
        return True
    for c in asset_contexts:
        if c == "core" or c == wanted or wanted.startswith(c + ".") or c.startswith(wanted + "."):
            return True
    return False


def _core_assets() -> dict[str, Asset]:
    out: dict[str, Asset] = {}
    for key, d in DEMO_MAPS.items():
        p = config.DEMO_ASSETS_DIR / Path(d.url).name
        sha = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
        ref = f"{CORE}:map.{key}"
        out[ref] = Asset(ref=ref, pack=CORE, version=CORE_VERSION, asset_id=f"map.{key}", category="map",
                         sha256=sha, mime="image/png", path=p,
                         meta={"title": {"ru": key}, "tags": ["demo", key], "context": ["fantasy.demo"],
                               "url": d.url, "legacy_key": key,
                               "map": {"width_px": d.w, "height_px": d.h, "cell_px": d.cell, "grid_baked": False,
                                       "origin_px": [0, 0]},
                               "license": {"spdx": "MIT", "author": "Tablebound", "original": True}})
    for cat in CORE_FALLBACK_CATEGORIES:
        ref = f"{CORE}:fallback.{cat}"
        out[ref] = Asset(ref=ref, pack=CORE, version=CORE_VERSION, asset_id=f"fallback.{cat}", category=cat,
                         sha256=None, mime=None, meta={"title": {"ru": "нейтральная замена"}, "context": ["core"],
                                                       "tags": ["fallback"], "fallback_only": True})
    return out


class Library:
    def __init__(self, sm: sessionmaker[Session], data_dir: Path):
        self.sm = sm
        self.packs_dir = data_dir / "packs"
        self._core = _core_assets()
        self.lock = threading.Lock()  # one import at a time in this process

    # --- lookups --------------------------------------------------------------------------
    def core_categories(self) -> dict[str, str]:
        return {r: a.category for r, a in self._core.items()}

    def _from_row(self, r: LibraryAssetRow, pack_dir: str) -> Asset:
        return Asset(ref=f"{r.pack_id}:{r.asset_id}", pack=r.pack_id, version=r.version, asset_id=r.asset_id,
                     category=r.category, sha256=r.sha256, mime=r.mime, meta=json.loads(r.meta_json),
                     path=self.packs_dir / pack_dir / r.file)

    def installed_versions(self, db: Session, pack_id: str) -> list[str]:
        if pack_id == CORE:
            return [CORE_VERSION]
        vs = db.scalars(select(PackRow.version).where(PackRow.id == pack_id, PackRow.enabled == 1)).all()
        return sorted(vs, key=parse_version)

    def get(self, ref: str, version: str | None = None, db: Session | None = None) -> Asset | None:
        m = REF.match(ref or "")
        if not m:
            return None
        pack, aid = m.group(1), m.group(2)
        if pack == CORE:
            return self._core.get(ref)
        own = db is None
        db = db or self.sm()
        try:
            versions = self.installed_versions(db, pack)
            if version is None:
                if not versions:
                    return None
                version = versions[-1]
            elif version not in versions:
                return None
            row = db.get(LibraryAssetRow, (pack, version, aid))
            prow = db.get(PackRow, (pack, version))
            return self._from_row(row, prow.dir) if row and prow else None
        finally:
            if own:
                db.close()

    def by_sha(self, sha: str) -> Asset | None:
        with self.sm() as db:
            row = db.scalar(select(LibraryAssetRow).where(LibraryAssetRow.sha256 == sha).limit(1))
            if row is None:
                return None
            prow = db.get(PackRow, (row.pack_id, row.version))
            return self._from_row(row, prow.dir) if prow else None

    def all_assets(self, db: Session, latest_only: bool = True) -> list[Asset]:
        rows = db.scalars(select(LibraryAssetRow)).all()
        packs = {(p.id, p.version): p for p in db.scalars(select(PackRow).where(PackRow.enabled == 1)).all()}
        out = list(self._core.values())
        latest: dict[str, str] = {}
        for (pid, ver) in packs:
            if pid not in latest or parse_version(ver) > parse_version(latest[pid]):
                latest[pid] = ver
        for r in rows:
            p = packs.get((r.pack_id, r.version))
            if p is None or (latest_only and latest.get(r.pack_id) != r.version):
                continue
            out.append(self._from_row(r, p.dir))
        return out

    # --- A1.8: asset_search / asset_ref ---------------------------------------------------
    def search(self, category: str | None = None, context: str | None = None, tags_all: tuple[str, ...] = (),
               tags_any: tuple[str, ...] = (), exclude: tuple[str, ...] = (), allow: tuple[str, ...] = (),
               limit: int = 50, include_spoilers: bool = False, include_fallbacks: bool = False) -> list[Asset]:
        """Deterministic: filtered, then ordered by (number of matched tags_any desc, ref)."""
        with self.sm() as db:
            items = self.all_assets(db)
        out = []
        for a in items:
            if category and a.category != category:
                continue
            if a.meta.get("fallback_only") and not include_fallbacks:
                continue
            if a.meta.get("spoiler") and not include_spoilers:
                continue
            if a.ref in exclude:
                continue
            if not (context_fits(a.contexts, context) or a.ref in allow):
                continue
            if tags_all and not set(tags_all) <= set(a.tags):
                continue
            if tags_any and not set(tags_any) & set(a.tags):
                continue
            out.append(a)
        out.sort(key=lambda a: (-len(set(tags_any) & set(a.tags)), a.ref))
        return out[:max(1, min(limit, 200))]

    def check_ref(self, ref: Any, category: str | None = None, context: str | None = None,
                  allow: tuple[str, ...] = (), path: str = "ref", db: Session | None = None) -> Problem | None:
        """Server-side validation of a ref from any source (author, template, AI): format, existence,
        category, context or explicit per-ref allow. Paths and URLs fail the format check."""
        if not isinstance(ref, str) or not REF.match(ref):
            return Problem(path=path, code="bad_ref", message="ссылка вида pack:asset; пути и адреса запрещены")
        a = self.get(ref, db=db)
        if a is None:
            return Problem(path=path, code="unknown_asset", message=f"ресурс {ref} не установлен")
        if category and a.category != category:
            return Problem(path=path, code="wrong_category", message=f"{ref}: нужен {category}, а это {a.category}")
        if a.meta.get("fallback_only"):
            return Problem(path=path, code="fallback_only", message=f"{ref} — только нейтральная замена")
        if not (context_fits(a.contexts, context) or ref in allow):
            return Problem(path=path, code="out_of_context",
                           message=f"{ref} не относится к контексту {context}; добавьте его явно в исключения")
        return None

    # --- A1.5: pin versions ---------------------------------------------------------------
    def pin(self, refs: list[str], db: Session | None = None) -> dict[str, LockedAsset]:
        out = {}
        for ref in refs:
            a = self.get(ref, db=db)
            if a is None or a.sha256 is None:
                raise KeyError(ref)
            m = a.meta.get("map") or {}
            out[ref] = LockedAsset(pack=a.pack, version=a.version, category=a.category, sha256=a.sha256,
                                   width_px=m.get("width_px"), height_px=m.get("height_px"), cell_px=m.get("cell_px"))
        return out

    def make_lock(self, source: str, refs: list[str], allowed_maps: list[str], allowed_entities: list[str],
                  db: Session | None = None) -> ContentLock:
        assets = self.pin(sorted(set(refs)), db=db)
        packs = {a.pack: a.version for a in assets.values()}
        return ContentLock(source=source, packs=packs, assets=assets, allowed_maps=sorted(set(allowed_maps)),
                           allowed_entities=sorted(set(allowed_entities)))

    def locked(self, lock: ContentLock, ref: str) -> Asset | None:
        """The exact pinned version; None (never a silent substitute) if it is no longer installed."""
        pin = lock.assets.get(ref)
        if pin is None:
            return None
        a = self.get(ref, version=pin.version)
        return a if a is not None and a.sha256 == pin.sha256 else None


# Process-wide access for pure validators (scenario map geometry). Set by create_app.
_current: Library | None = None


def set_current(lib: Library) -> None:
    global _current
    _current = lib


def current() -> Library | None:
    return _current
