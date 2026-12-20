"""Local media pack import (master task §8.1, R07/V9/U12): an OPTIONAL, owner-provided, git-ignored pack.

The pack is a folder with ``asset_manifest.json`` (schema ``tablebound.local_asset_manifest/1``) whose
``assets`` entries name a file relative to the folder, its sha256/size, kind, tags, author, licence and
attribution. Only entries with ``status == "selected"`` are imported. Nothing in the game requires the pack:
without it every surface shows its placeholder.

Import discipline:
  * the manifest path is given explicitly (CLI argument) or configured (``TABLEBOUND_MEDIA_PACK``, else the
    repository's ``local_assets/asset_manifest.json`` in a development checkout); the HTTP API never takes a path;
  * every file is checked BEFORE anything is written: relative path inside the pack folder (no absolute path,
    no ``..``, no symlink/junction), size limit, declared size, sha256, content sniffed to an allowed format
    (PNG / JPEG / WebP decoded with the pixel limits of services.assets; OGG / WAV by signature);
  * copies go to ``<data>/media/<asset id>.<ext>`` (the file name comes from the validated id and sniffed
    format, never from the manifest path); one transaction for the rows, files written through a temp name
    and rolled back on failure; re-import of unchanged entries changes nothing (idempotent);
  * licence, author, attribution and source are recorded per asset. A licence outside
    ``transfer.DISTRIBUTABLE`` (or a CC BY entry without attribution) is imported for local play only and
    marked ``exportable = False``; ``export_check`` refuses such assets for export.

Media bytes are served by id only (api/media.py); there is no directory listing and no path input.

CLI: ``python -m app.store.media import <path-to-asset_manifest.json> [--data DIR] [--dry-run]``
     ``python -m app.store.media list [--data DIR]``
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import Float, Integer, String, Text, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.store.db import Store, utcnow
from app.store.errors import Invalid, NotFound
from app.store.transfer import DISTRIBUTABLE

MANIFEST_SCHEMA = "tablebound.local_asset_manifest/1"
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MEDIA_DIR = "media"
ASSET_ID = r"^[a-z0-9]+(?:[._\-][a-z0-9]+){0,15}$"
_ID_RE = re.compile(ASSET_ID)
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KINDS = frozenset({"icon", "sprite", "object", "vfx", "ui", "sfx", "music", "ambience", "tileset", "map",
                   "portrait", "illustration", "voice"})
MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "ogg": "audio/ogg", "wav": "audio/wav"}
ATTRIBUTION_REQUIRED = ("cc-by",)   # prefix: cc-by-3.0, cc-by-4.0, cc-by-sa-*


class MediaBase(DeclarativeBase):
    pass


class MediaAssetRow(MediaBase):
    """One imported media asset, keyed by its stable semantic id (e.g. ``icon.item.potion_health``)."""

    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    mime: Mapped[str] = mapped_column(String(32), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    rel_path: Mapped[str] = mapped_column(String(160), nullable=False)      # inside <data>/media
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    license: Mapped[str] = mapped_column(String(40), nullable=False)         # lower-case licence id
    license_url: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    author: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    attribution: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    source_url: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    changes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    exportable: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_at: Mapped[str] = mapped_column(String(32), nullable=False)


def ensure_tables(store: Store) -> None:
    MediaBase.metadata.create_all(store.engine)   # new table only; idempotent


def media_dir(store: Store) -> Path:
    return store.data_dir / MEDIA_DIR


def default_pack_path() -> Path | None:
    """The configured pack manifest, or None. Never required."""
    env = os.environ.get("TABLEBOUND_MEDIA_PACK")
    if env:
        return Path(env)
    from app import config

    p = config.REPO_ROOT / "local_assets" / "asset_manifest.json"
    return p if p.is_file() else None


# ------------------------------------------------------------------ validation helpers

def _norm_license(raw: Any) -> tuple[str, str]:
    if isinstance(raw, dict):
        lic, url = raw.get("id"), raw.get("url")
    else:
        lic, url = raw, ""
    lic = str(lic or "").strip().lower()[:40] or "unknown"
    return lic, str(url or "")[:300]


def is_exportable(license_id: str, attribution: str, author: str) -> bool:
    if license_id not in DISTRIBUTABLE:
        return False
    if license_id.startswith(ATTRIBUTION_REQUIRED) and not (attribution.strip() and author.strip()):
        return False
    return True


def _sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"OggS"):
        return "ogg"
    return None


def _check_content(data: bytes) -> tuple[str, int | None, int | None]:
    """(ext, width, height); images are decoded with the global pixel limits (services.assets)."""
    ext = _sniff(data)
    if ext is None:
        raise ValueError("unsupported_format")
    if ext in ("png", "jpg", "webp"):
        from app.services.assets import AssetError, inspect_image

        try:
            _, w, h = inspect_image(data)
        except AssetError as e:
            raise ValueError(e.code) from None
        return ext, w, h
    return ext, None, None


def _safe_file(root: Path, rel: Any) -> Path:
    """The pack file for a manifest path: relative, inside root, no symlink/junction on the way."""
    if not isinstance(rel, str) or not rel or len(rel) > 200 or "\x00" in rel:
        raise ValueError("bad_path")
    if rel.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel) or "\\" in rel:
        raise ValueError("bad_path")
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError("bad_path")
    cur = root
    for p in parts:
        cur = cur / p
        try:
            st = os.lstat(cur)
        except OSError:
            raise ValueError("missing_file") from None
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:  # symlink / reparse point
            raise ValueError("symlink")
    if not stat.S_ISREG(os.lstat(cur).st_mode):
        raise ValueError("not_a_file")
    real = cur.resolve()
    if root.resolve() not in real.parents:
        raise ValueError("bad_path")
    return cur


@dataclass
class _Planned:
    row: dict[str, Any]
    data: bytes
    status: str            # new | updated | unchanged


@dataclass
class ImportReport:
    manifest: str
    dry_run: bool
    selected: int = 0
    skipped_not_selected: int = 0
    imported: int = 0
    updated: int = 0
    unchanged: int = 0
    not_exportable: list[str] = field(default_factory=list)
    problems: list[dict[str, str]] = field(default_factory=list)

    def dump(self) -> dict[str, Any]:
        return {"manifest": self.manifest, "dry_run": self.dry_run, "selected": self.selected,
                "skipped_not_selected": self.skipped_not_selected, "imported": self.imported,
                "updated": self.updated, "unchanged": self.unchanged,
                "not_exportable": sorted(self.not_exportable), "problems": self.problems}


def _load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise NotFound("media_pack_absent", "Файл описи медиа не найден; игра работает с заглушками")
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise Invalid("media_manifest_too_large", "Опись медиа слишком большая")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise Invalid("media_manifest_invalid", "Опись медиа не является корректным JSON") from None
    if not isinstance(doc, dict) or doc.get("schema") != MANIFEST_SCHEMA or not isinstance(doc.get("assets"), list):
        raise Invalid("media_manifest_invalid", f"Ожидается опись формата {MANIFEST_SCHEMA}")
    if len(doc["assets"]) > MAX_ENTRIES:
        raise Invalid("media_manifest_too_large", "Слишком много записей в описи медиа")
    return doc


def import_pack(store: Store, manifest_path: Path | str, *, dry_run: bool = False) -> dict[str, Any]:
    """Import the selected entries of a local pack. Invalid entries are skipped with a problem each;
    valid ones are written together (all-or-nothing for the write phase)."""
    ensure_tables(store)
    manifest_path = Path(manifest_path)
    doc = _load_manifest(manifest_path)
    root = manifest_path.parent
    rep = ImportReport(manifest=manifest_path.name, dry_run=dry_run)
    planned: list[_Planned] = []
    seen: set[str] = set()
    total = 0
    with store.sm() as db:
        existing = {r.id: r for r in db.scalars(select(MediaAssetRow))}
    for e in doc["assets"]:
        if not isinstance(e, dict):
            rep.problems.append({"id": "?", "code": "bad_entry"})
            continue
        aid = e.get("id")
        if e.get("status") != "selected":
            rep.skipped_not_selected += 1
            continue
        rep.selected += 1

        def bad(code: str) -> None:
            rep.problems.append({"id": str(aid)[:96], "code": code})

        if not isinstance(aid, str) or not _ID_RE.match(aid) or len(aid) > 96:
            bad("bad_id")
            continue
        if aid in seen:
            bad("duplicate_id")
            continue
        seen.add(aid)
        kind = e.get("kind")
        if kind not in KINDS:
            bad("unknown_kind")
            continue
        sha = e.get("sha256")
        if not isinstance(sha, str) or not _SHA_RE.match(sha):
            bad("bad_sha256")
            continue
        try:
            src = _safe_file(root, e.get("file"))
        except ValueError as x:
            bad(str(x))
            continue
        size = src.stat().st_size
        if size > MAX_FILE_BYTES:
            bad("too_large")
            continue
        if isinstance(e.get("bytes"), int) and e["bytes"] != size:
            bad("size_mismatch")
            continue
        if total + size > MAX_TOTAL_BYTES:
            bad("pack_too_large")
            continue
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            bad("sha256_mismatch")
            continue
        try:
            ext, w, h = _check_content(data)
        except ValueError as x:
            bad(str(x))
            continue
        total += size
        lic, lic_url = _norm_license(e.get("license"))
        author = str(e.get("author") or "")[:160]
        attribution = str(e.get("attribution") or "")[:4000]
        source = e.get("source") if isinstance(e.get("source"), dict) else {}
        tags = [str(t)[:40] for t in e.get("tags", []) if isinstance(t, (str, int))][:30] \
            if isinstance(e.get("tags"), list) else []
        changes = [str(t)[:300] for t in e.get("transformations", []) if isinstance(t, str)][:20] \
            if isinstance(e.get("transformations"), list) else []
        dur = e.get("duration_s")
        row = dict(id=aid, kind=kind, mime=MIME[ext], sha256=sha, size_bytes=size, rel_path=f"{aid}.{ext}",
                   width=w, height=h, duration_s=float(dur) if isinstance(dur, (int, float)) else None,
                   tags_json=json.dumps(tags, ensure_ascii=False), license=lic, license_url=lic_url, author=author,
                   attribution=attribution, source_title=str(source.get("title") or "")[:200],
                   source_url=str(source.get("url") or "")[:300], changes_json=json.dumps(changes, ensure_ascii=False),
                   exportable=int(is_exportable(lic, attribution, author)))
        if not row["exportable"]:
            rep.not_exportable.append(aid)
        old = existing.get(aid)
        target = media_dir(store) / row["rel_path"]
        if old is not None and all(getattr(old, k) == v for k, v in row.items()) and target.is_file() \
                and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            planned.append(_Planned(row, b"", "unchanged"))
        else:
            planned.append(_Planned(row, data, "updated" if old is not None else "new"))

    rep.unchanged = sum(p.status == "unchanged" for p in planned)
    rep.imported = sum(p.status == "new" for p in planned)
    rep.updated = sum(p.status == "updated" for p in planned)
    if dry_run or not any(p.status != "unchanged" for p in planned):
        return rep.dump()

    mdir = media_dir(store)
    mdir.mkdir(parents=True, exist_ok=True)
    written: list[tuple[Path, Path | None]] = []   # (target, backup of the previous file or None)
    with store.lock, store.sm() as db:
        try:
            for p in planned:
                if p.status == "unchanged":
                    continue
                target = mdir / p.row["rel_path"]
                tmp = target.with_name(f".{target.name}.import.tmp")
                tmp.write_bytes(p.data)
                prev = None
                if target.exists():
                    prev = target.with_name(f".{target.name}.import.prev")
                    os.replace(target, prev)
                os.replace(tmp, target)
                written.append((target, prev))
                old = db.get(MediaAssetRow, p.row["id"])
                if old is not None and old.rel_path != p.row["rel_path"]:
                    stale = mdir / old.rel_path
                    if stale.is_file() and stale.parent == mdir:
                        stale.unlink()
                if old is None:
                    db.add(MediaAssetRow(**p.row, imported_at=utcnow()))
                else:
                    for k, v in p.row.items():
                        setattr(old, k, v)
                    old.imported_at = utcnow()
            db.commit()
        except BaseException:
            db.rollback()
            for target, prev in reversed(written):
                target.unlink(missing_ok=True)
                if prev is not None:
                    os.replace(prev, target)
            raise
    for _, prev in written:
        if prev is not None:
            prev.unlink(missing_ok=True)
    store.__dict__.pop("_media_ids", None)
    return rep.dump()


# ------------------------------------------------------------------ queries

def _public(r: MediaAssetRow) -> dict[str, Any]:
    return {"id": r.id, "kind": r.kind, "mime": r.mime, "license": r.license, "exportable": bool(r.exportable),
            "width": r.width, "height": r.height, "duration_s": r.duration_s, "tags": json.loads(r.tags_json)}


def list_media(store: Store, kind: str | None = None) -> list[dict[str, Any]]:
    ensure_tables(store)
    with store.sm() as db:
        q = select(MediaAssetRow).order_by(MediaAssetRow.id)
        if kind:
            q = q.where(MediaAssetRow.kind == kind)
        return [_public(r) for r in db.scalars(q)]


def available_ids(store: Store) -> frozenset[str]:
    """Ids of the imported assets (cached on the store until the next import). A view names only these, so a
    client never asks for a file that is not there (no pack = no media requests, the built-in icons are drawn)."""
    ids = getattr(store, "_media_ids", None)
    if ids is None:
        ensure_tables(store)
        with store.sm() as db:
            ids = frozenset(db.scalars(select(MediaAssetRow.id)))
        store._media_ids = ids          # type: ignore[attr-defined]
    return ids


def illustration_ids(store: Store) -> frozenset[str]:
    """Ids of the imported assets declared ``kind: "illustration"`` — the only media the D0 book and the launch card
    frame. Map backgrounds (``kind: "map"``), icons and every other kind never qualify, whatever their file holds."""
    ensure_tables(store)
    with store.sm() as db:
        return frozenset(db.scalars(select(MediaAssetRow.id).where(MediaAssetRow.kind == "illustration")))


def menu_picture(state: dict | None, version: dict | None, illustrations: frozenset[str] | set[str]) -> str | None:
    """THE one place that picks the picture of the D0 book's light page and of the launch card (0.3.2 owner's remark 1).

    Only an explicitly assigned artistic illustration: the entered current scene's ``illustration`` (a save standing in
    a scene the players have seen), else the campaign's ``cover``. An id counts only when the media store holds it as
    kind "illustration" (``illustrations``): a map background, minimap, grid, mask, fog or board snapshot never does,
    and neither does an id whose asset is missing. No name of a campaign is looked at. None means the client shows its
    neutral book-style frame."""
    camp = (version or {}).get("campaign") or {}

    def ok(v: Any) -> str | None:
        return v if isinstance(v, str) and v in illustrations else None

    entered = {sid for sid, s in ((state or {}).get("scenes") or {}).items() if isinstance(s, dict) and s.get("entered")}
    cur = (state or {}).get("scene")
    if cur in entered:
        sc = next((s for s in camp.get("scenes") or [] if isinstance(s, dict) and s.get("id") == cur), None)
        found = ok((sc or {}).get("illustration"))
        if found:
            return found
    return ok(camp.get("cover"))


def uploaded_ids(store: Store, ids: set[str]) -> frozenset[str]:
    """Of `ids`, the images uploaded through POST /api/assets (sha256 ids) that the store really has: the row and
    the file on disk (data_dir/assets, as main.py serves them). Asked per view for the few icons it names."""
    from app.storage.db import AssetRow

    want = [i for i in ids if isinstance(i, str) and _SHA_RE.match(i)]
    if not want:
        return frozenset()
    adir = (store.data_dir / "assets").resolve()
    out = set()
    with store.sm() as db:
        for row in db.scalars(select(AssetRow).where(AssetRow.id.in_(want))):
            p = (adir / row.rel_path).resolve()
            if p.parent == adir and p.is_file():
                out.add(row.id)
    return frozenset(out)


def get_file(store: Store, asset_id: str) -> tuple[Path, str]:
    """(path, mime) of an imported asset, verified against its recorded hash. Ids only, never paths."""
    if not isinstance(asset_id, str) or len(asset_id) > 96 or not _ID_RE.match(asset_id):
        raise NotFound("unknown_media", "Медиа не найдено")
    ensure_tables(store)
    with store.sm() as db:
        row = db.get(MediaAssetRow, asset_id)
    if row is None:
        raise NotFound("unknown_media", "Медиа не найдено")
    mdir = media_dir(store).resolve()
    path = (mdir / row.rel_path).resolve()
    if path.parent != mdir or not path.is_file() or path.stat().st_size != row.size_bytes:
        raise NotFound("media_missing", "Файл медиа отсутствует; показывается заглушка")
    return path, row.mime


def scene_art_withheld(store: Store, playthrough_id: str, asset_id: str) -> bool:
    """C-SRV-09: a hero's phone gets the background art of a map only once its playthrough has entered a scene drawn
    on it (the fog hides an unexplored part of a seen map; an unseen scene's whole picture stays on the computer).
    Map art of other campaigns and loose map assets are withheld from a phone too. Other kinds are never withheld."""
    from app.store.db import CampaignVersionRow, PlaythroughRow

    ensure_tables(store)
    with store.sm() as db:
        row = db.get(MediaAssetRow, asset_id)
        if row is None or row.kind != "map":
            return False
        pt = db.get(PlaythroughRow, playthrough_id)
        ver = db.get(CampaignVersionRow, (pt.campaign_id, pt.campaign_version)) if pt is not None else None
        if pt is None or ver is None:
            return True
        version, state = json.loads(ver.data_json), json.loads(pt.state_json)
    entered = set((state.get("scenes") or {}).keys())
    maps = version.get("maps") or {}
    for sc in (version.get("campaign") or {}).get("scenes") or []:
        m = maps.get(f"{sc.get('map_id')}@{sc.get('map_version')}") or {}
        if m.get("image") == asset_id and sc.get("id") in entered:
            return False
    return True


def credits(store: Store) -> list[dict[str, Any]]:
    """Attribution lines grouped per author + licence (what a Credits/NOTICE screen shows)."""
    ensure_tables(store)
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    with store.sm() as db:
        for r in db.scalars(select(MediaAssetRow).order_by(MediaAssetRow.author, MediaAssetRow.id)):
            g = groups.setdefault((r.author, r.license, r.license_url), {
                "author": r.author, "license": r.license, "license_url": r.license_url, "count": 0,
                "attributions": []})
            g["count"] += 1
            if r.attribution and r.attribution not in g["attributions"]:
                g["attributions"].append(r.attribution)
    return list(groups.values())


def export_check(store: Store, asset_ids: list[str]) -> dict[str, Any]:
    """Which assets may go into a distributable export: unknown / non-distributable licences and CC BY
    without attribution are refused (local play is unaffected)."""
    ensure_tables(store)
    ok, refused = [], []
    with store.sm() as db:
        for aid in asset_ids:
            r = db.get(MediaAssetRow, aid) if isinstance(aid, str) else None
            if r is None:
                refused.append({"id": str(aid)[:96], "code": "unknown_media"})
            elif not r.exportable:
                refused.append({"id": aid, "code": "license_not_distributable", "license": r.license})
            else:
                ok.append(aid)
    return {"allowed": ok, "refused": refused}


# ------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.store.media", description="Local media pack (optional).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="import status=selected entries of asset_manifest.json")
    imp.add_argument("manifest", type=Path)
    imp.add_argument("--data", type=Path, default=None, help="data folder (default: the app's data folder)")
    imp.add_argument("--dry-run", action="store_true")
    ls = sub.add_parser("list", help="list imported media")
    ls.add_argument("--data", type=Path, default=None)
    args = ap.parse_args(argv)

    from app import config
    from app.store.db import open_store
    from app.store.errors import StoreError

    data_dir = args.data or config.DATA_DIR
    store = open_store(data_dir, take_lock=args.data is None)
    try:
        if args.cmd == "import":
            try:
                rep = import_pack(store, args.manifest, dry_run=args.dry_run)
            except StoreError as e:
                print(json.dumps({"error": {"code": e.code, "message": e.message}}, ensure_ascii=False))
                return 2
            print(json.dumps(rep, ensure_ascii=False, indent=1))
            return 1 if rep["problems"] else 0
        print(json.dumps(list_media(store), ensure_ascii=False, indent=1))
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
