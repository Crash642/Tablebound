"""Export / import of a map and of a campaign package (master task §2.2, §5.4; acceptance A08).

Package = zip:
  manifest.json                    format, kind, root id, every member with sha256 + size + role (+ licence)
  data/map.json | data/campaign.json
  data/maps/<id>@<version>.json    campaign packages: the exact map versions its scenes use
  definitions/<id>.json            every referenced definition (transitive closure)
  media/<asset id>.<ext>           local media by asset id (= sha256 of the bytes)

Export packs only media with a distributable licence; unknown/missing licences are excluded with a warning
(text fallback on the other side). `preview_*` tells the same before anything is downloaded, with the name of every
file left behind and the map / card / scene it is seen on; an import tells what will be missing on this computer. A campaign package is an AUTHOR package (it contains the whole story):
it is never a public preview. Projector calibration is never part of a package.

Import is strict and all-or-nothing:
- limits: package bytes, member count, per-member and total uncompressed size, compression ratio, JSON size;
- refused: absolute paths, '..', backslashes, drive letters, symlinks, encrypted members, duplicate names
  (case-insensitive), members not listed in the manifest, size/hash mismatch, bad media content;
- every definition / map / campaign is validated by the typed contracts;
- conflicts (name taken, id taken by different content) are reported BEFORE anything is written; the author
  resolves them (rename / use_existing / new_id) and retries;
- media files are written first, then all rows in ONE transaction; any failure rolls the transaction back and
  removes the media files this import created. No partial publication.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import IO, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.game.catalog import ASSET_ID, DEF_ID, normalize_name
from app.game.validate import compatible_setting
from app.services.assets import FORMATS, AssetError, inspect_image
from app.storage.db import AssetRow
from app.store.campaigns import validate_campaign
from app.store.db import AssetMetaRow, CampaignRow, DefinitionRow, MapRow, Store, utcnow
from app.store.errors import Conflict, Invalid, NotFound
from app.store.library import _row as def_row
from app.store.library import validate_definition
from app.store.maps import map_row, validate_map
from app.store.refs import def_refs, map_refs, media_refs

FORMAT_NAME = "tablebound-package"
FORMAT_VERSION = 1
MAX_PACKAGE_BYTES = 200 * 1024 * 1024
MAX_MEMBERS = 5000
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_RATIO = 100                       # uncompressed / compressed, for members above RATIO_FLOOR
RATIO_FLOOR = 1024 * 1024
CHUNK = 1024 * 1024
DISTRIBUTABLE = frozenset({"original", "cc0", "cc0-1.0", "cc-by", "cc-by-4.0", "cc-by-3.0", "cc-by-sa",
                           "cc-by-sa-4.0", "cc-by-sa-3.0", "ofl", "ofl-1.1", "public-domain"})
MIME_EXT = {mime: ext for ext, mime in FORMATS.values()}
_ASSET_RE = re.compile(ASSET_ID)
_DEF_RE = re.compile(DEF_ID)
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class FileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=200)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0, le=MAX_MEMBER_BYTES)
    role: Literal["data", "map", "definition", "media"]
    asset_id: str | None = None
    mime: str | None = None
    license: str | None = None
    author: str = ""
    attribution: str = ""


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["tablebound-package"]
    format_version: Literal[1]
    kind: Literal["map", "campaign"]
    root_id: str = Field(pattern=DEF_ID)
    root_version: int | None = None
    name: str = Field(min_length=1, max_length=80)
    audience: Literal["author", "public"] = "author"
    created_at: str
    files: list[FileEntry] = Field(max_length=MAX_MEMBERS)
    warnings: list[dict] = Field(default_factory=list)


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")


LEFT_OUT = frozenset({"media_not_local", "media_license_unknown", "media_missing", "media_corrupt"})
USES_SHOWN = 6                        # a picture used on every second card must not make a page of names


def media_uses(maps: Iterable[dict], defs: Iterable[dict], campaign: dict | None = None) -> dict[str, list[dict]]:
    """Asset id → where the author sees it: a map's background, a card, a scene, the campaign itself."""
    out: dict[str, list[dict]] = {}

    def add(doc: dict, use: str, background: str | None = None) -> None:
        name = str(doc.get("name") or doc.get("id") or "")
        for aid in media_refs(doc):
            row = {"use": "background" if aid == background else use, "name": name}
            rows = out.setdefault(aid, [])
            if row not in rows:
                rows.append(row)

    for m in maps:
        add(m, "map", m.get("image"))
    for d in defs:
        add(d, "card")
    if campaign:
        for s in campaign.get("scenes") or []:
            add(s, "scene")
        add(dict(campaign, scenes=[]), "campaign")
    return out


@lru_cache(maxsize=1)
def _shipped_cards() -> dict[str, frozenset[str]]:
    """Card id → its pictures, for every card of the shipped library."""
    from app.game.builtin_campaigns import core_definitions

    return {d["id"]: frozenset(media_refs(d)) for d in core_definitions()}


def _game_icons(uses: dict[str, list[dict]], defs: Iterable[dict]) -> set[str]:
    """Pictures seen only on the game's own cards: every install has the same card and draws the same icon for it,
    with the media pack or without, so their absence here is not a loss of this package and is not reported."""
    names: dict[str, set[str]] = {}
    for d in defs:
        for aid in _shipped_cards().get(d["id"], frozenset()) & set(media_refs(d)):
            names.setdefault(aid, set()).add(str(d.get("name")))
    return {aid for aid, own in names.items()
            if all(u["use"] == "card" and u["name"] in own for u in uses.get(aid, []))}


def _unlisted(campaign: dict, current: dict[str, dict], packed: Iterable[str]) -> list[dict]:
    """The author's own classes and ready heroes which the lobby offers on this computer only because the campaign
    names none (``party_defs``): a package carries what the campaign names, so another computer will not have them."""
    party = campaign.get("party") or {}
    classes = party.get("allowed_classes") or []

    def own(kind: str) -> list[dict]:
        return [d for i, d in sorted(current.items()) if d.get("kind") == kind and i not in _shipped_cards()
                and i not in packed and d.get("status") == "supported"
                and compatible_setting(str(d.get("setting")), str(campaign.get("setting")))]

    out = [] if classes else [("class_not_listed", d) for d in own("class")]
    if not party.get("hero_templates"):
        out += [("hero_not_listed", d) for d in own("hero_template") if not classes or d.get("class_id") in classes]
    return [{"code": code, "ref": d["id"], "message": "своя карточка не названа в кампании — не упакована",
             "used_in": [{"use": "card", "name": str(d.get("name"))}]} for code, d in out]


def _same_def(a: dict, b: dict) -> bool:
    strip = ("version", "origin")
    return {k: v for k, v in a.items() if k not in strip} == {k: v for k, v in b.items() if k not in strip}


# ====================================================================== export

class Exporter:
    def __init__(self, store: Store) -> None:
        self.store = store

    def _defs_closure(self, db, roots: set[str], current: dict[str, dict]) -> dict[str, dict]:
        known = set(current)
        out: dict[str, dict] = {}
        todo = [r for r in roots if r in known]
        while todo:
            d = todo.pop()
            if d in out:
                continue
            out[d] = current[d]
            todo.extend(x for x in def_refs(current[d], known, d) if x not in out)
        return out

    def _media(self, db, uses: dict[str, list[dict]], warnings: list[dict],
               known: set[str]) -> list[tuple[FileEntry, bytes]]:
        from app.store import media as media_pack

        out = []
        shipped = media_pack.available_ids(self.store)
        for aid in sorted(uses):
            row = db.get(AssetRow, aid)

            def leave(code: str, message: str) -> None:
                warnings.append({"code": code, "asset_id": aid, "message": message,
                                 "file": row.filename if row else "", "used_in": uses[aid][:USES_SHOWN]})

            if row is None and (aid in shipped or aid in known):
                continue        # the game's own media pack: every install has it, the package names it only
            if row is None:
                leave("media_not_local", "медиа нет в локальной библиотеке — не упаковано")
                continue
            meta = db.get(AssetMetaRow, aid)
            lic = (meta.license if meta else "").strip().lower()
            if lic not in DISTRIBUTABLE:
                leave("media_license_unknown",
                      "лицензия медиа неизвестна или не допускает распространения — не упаковано")
                continue
            p = (self.store.assets_dir / row.rel_path).resolve()
            if self.store.assets_dir.resolve() not in p.parents or not p.is_file():
                leave("media_missing", "файл медиа не найден")
                continue
            data = p.read_bytes()
            if hashlib.sha256(data).hexdigest() != aid:
                leave("media_corrupt", "файл медиа повреждён")
                continue
            ext = MIME_EXT.get(row.mime, "bin")
            out.append((FileEntry(path=f"media/{aid}.{ext}", sha256=aid, size=len(data), role="media",
                                  asset_id=aid, mime=row.mime, license=lic, author=meta.author,
                                  attribution=meta.attribution), data))
        return out

    def _zip(self, manifest: Manifest, members: list[tuple[FileEntry, bytes]]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for entry, data in members:
                zf.writestr(entry.path, data)
            zf.writestr("manifest.json", _canon(json.loads(manifest.model_dump_json())))
        return buf.getvalue()

    @staticmethod
    def _entry(path: str, role: str, data: bytes) -> tuple[FileEntry, bytes]:
        return FileEntry(path=path, sha256=hashlib.sha256(data).hexdigest(), size=len(data), role=role), data

    @staticmethod
    def _manifest(members: list[tuple[FileEntry, bytes]], warnings: list[dict], **root: Any) -> Manifest:
        """The package says what is missing and why; the names of the author's own files stay on this computer."""
        return Manifest(format=FORMAT_NAME, format_version=FORMAT_VERSION, created_at=utcnow(),
                        files=[e for e, _ in members], **root,
                        warnings=[{k: v for k, v in w.items() if k not in ("file", "used_in")} for w in warnings])

    @staticmethod
    def _preview(man: Manifest, warnings: list[dict]) -> dict:
        n = Counter(e.role for e in man.files)
        return {"kind": man.kind, "root_id": man.root_id, "name": man.name,
                "maps": n["map"] + (man.kind == "map"), "definitions": n["definition"], "media": n["media"],
                "bytes": sum(e.size for e in man.files), "warnings": warnings}

    def preview_map(self, map_id: str, version: int | None = None) -> dict:
        man, _, warnings = self._map_package(map_id, version)
        return self._preview(man, warnings)

    def preview_campaign(self, cid: str) -> dict:
        man, _, warnings = self._campaign_package(cid)
        return self._preview(man, warnings)

    def export_map(self, map_id: str, version: int | None = None) -> tuple[bytes, list[dict]]:
        man, members, warnings = self._map_package(map_id, version)
        return self._zip(man, members), warnings

    def export_campaign(self, cid: str) -> tuple[bytes, list[dict]]:
        man, members, warnings = self._campaign_package(cid)
        return self._zip(man, members), warnings

    def _map_package(self, map_id: str, version: int | None) -> tuple[Manifest, list[tuple[FileEntry, bytes]], list[dict]]:
        from app.store.library import Library

        with self.store.sm() as db:
            r = db.get(MapRow, (map_id, version)) if version else db.scalar(
                select(MapRow).where(MapRow.id == map_id, MapRow.superseded == 0))
            if r is None:
                raise NotFound("map_not_found", "Карта не найдена", id=map_id)
            data = json.loads(r.data_json)
            current = Library(self.store).all_current(db)
            defs = self._defs_closure(db, def_refs(data, set(current)), current)
            warnings: list[dict] = []
            uses = media_uses([data], defs.values())
            media = self._media(db, uses, warnings, _game_icons(uses, defs.values()))
            members = [self._entry("data/map.json", "data", _canon(data))]
            members += [self._entry(f"definitions/{i}.json", "definition", _canon(d)) for i, d in sorted(defs.items())]
            members += media
            return (self._manifest(members, warnings, kind="map", root_id=map_id, root_version=r.version, name=r.name),
                    members, warnings)

    def _campaign_package(self, cid: str) -> tuple[Manifest, list[tuple[FileEntry, bytes]], list[dict]]:
        from app.store.library import Library

        with self.store.sm() as db:
            r = db.get(CampaignRow, cid)
            if r is None:
                raise NotFound("campaign_not_found", "Кампания не найдена", id=cid)
            data = json.loads(r.data_json)
            maps = {}
            warnings: list[dict] = []
            for m, v in sorted(map_refs(data)):
                mr = db.get(MapRow, (m, v))
                if mr is None:
                    warnings.append({"code": "map_missing", "map": f"{m}@{v}", "message": "карта сцены не найдена",
                                     "used_in": [{"use": "scene", "name": str(s.get("name") or s["id"])}
                                                 for s in data["scenes"] if (s.get("map_id"), int(s.get("map_version") or 1)) == (m, v)][:USES_SHOWN]})
                    continue
                maps[f"{m}@{v}"] = json.loads(mr.data_json)
            current = Library(self.store).all_current(db)
            roots = def_refs(data, set(current)).union(*[def_refs(md, set(current)) for md in maps.values()])
            defs = self._defs_closure(db, roots, current)
            uses = media_uses(maps.values(), defs.values(), data)
            media = self._media(db, uses, warnings, _game_icons(uses, defs.values()))
            members = [self._entry("data/campaign.json", "data", _canon(data))]
            members += [self._entry(f"data/maps/{k}.json", "map", _canon(v)) for k, v in sorted(maps.items())]
            members += [self._entry(f"definitions/{i}.json", "definition", _canon(d)) for i, d in sorted(defs.items())]
            members += media
            # the heroes left at home are the author's own business: the manifest does not mention them
            return (self._manifest(members, warnings, kind="campaign", root_id=cid, name=r.name), members,
                    warnings + _unlisted(data, current, defs))


# ====================================================================== import

def _bad(code: str, message: str, **params: Any) -> Invalid:
    return Invalid(code, message, **params)


def _check_name(name: str) -> None:
    if not name or len(name) > 200 or "\x00" in name or "\\" in name or ":" in name or name.startswith("/"):
        raise _bad("unsafe_path", "Недопустимый путь в пакете", member=name[:200])
    parts = name.rstrip("/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise _bad("unsafe_path", "Недопустимый путь в пакете", member=name[:200])
    if name != "manifest.json" and parts[0] not in ("data", "definitions", "media"):
        raise _bad("unexpected_member", "Лишний файл в пакете", member=name[:200])


def _read_capped(zf: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int) -> bytes:
    """Decompress counting real bytes: never trusts the header sizes."""
    out = bytearray()
    try:
        with zf.open(info) as f:
            while chunk := f.read(CHUNK):
                out += chunk
                if len(out) > cap:
                    raise _bad("member_too_large", "Файл в пакете больше допустимого", member=info.filename)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
        # W16: the directory of the archive is whole and a member is not (a broken download): zlib or the CRC says so here
        raise _bad("damaged_package", "Файл пакета повреждён. Скачайте его или попросите прислать ещё раз", member=info.filename) from None
    return bytes(out)


class Package:
    """A fully checked, parsed package (nothing written yet)."""

    def __init__(self, manifest: Manifest, data: dict, maps: dict[str, dict], defs: dict[str, dict],
                 media: list[tuple[FileEntry, bytes]]) -> None:
        self.manifest, self.data, self.maps, self.defs, self.media = manifest, data, maps, defs, media


def read_package(src: bytes | IO[bytes]) -> Package:
    fileobj = io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src
    try:
        zf = zipfile.ZipFile(fileobj)
    except (zipfile.BadZipFile, OSError, ValueError):
        raise _bad("bad_archive", "Файл не является пакетом (zip)") from None
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_MEMBERS:
            raise _bad("too_many_members", f"В пакете больше {MAX_MEMBERS} файлов")
        seen: set[str] = set()
        files: dict[str, zipfile.ZipInfo] = {}
        total = 0
        for info in infos:
            name = info.filename
            _check_name(name)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise _bad("unsafe_path", "Ссылки (symlink) в пакете запрещены", member=name)
            if info.flag_bits & 0x1:
                raise _bad("encrypted_member", "Зашифрованные файлы не принимаются", member=name)
            key = name.rstrip("/").casefold()
            if key in seen:
                raise _bad("duplicate_member", "Повторяющееся имя файла в пакете", member=name)
            seen.add(key)
            if info.is_dir():
                continue
            if info.file_size > MAX_MEMBER_BYTES:
                raise _bad("member_too_large", "Файл в пакете слишком большой", member=name)
            if info.file_size > RATIO_FLOOR and info.file_size > MAX_RATIO * max(info.compress_size, 1):
                raise _bad("compression_ratio", "Подозрительно сильное сжатие (архивная бомба)", member=name)
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise _bad("package_too_large", "Распакованный пакет слишком большой")
            files[name] = info
        if "manifest.json" not in files:
            raise _bad("no_manifest", "В пакете нет manifest.json")
        try:
            manifest = Manifest.model_validate_json(_read_capped(zf, files["manifest.json"], MAX_JSON_BYTES))
        except ValidationError as e:
            raise _bad("bad_manifest", f"manifest.json: {e.errors()[0].get('msg')}") from None
        listed = {f.path: f for f in manifest.files}
        if len(listed) != len(manifest.files):
            raise _bad("duplicate_member", "Повторяющийся путь в manifest.json")
        extra = sorted(set(files) - set(listed) - {"manifest.json"})
        if extra:
            raise _bad("unlisted_member", "Файл не описан в manifest.json", member=extra[0])
        absent = sorted(set(listed) - set(files))
        if absent:
            raise _bad("missing_member", "Файл из manifest.json отсутствует", member=absent[0])
        blobs: dict[str, bytes] = {}
        for path, entry in listed.items():
            _check_name(path)
            cap = MAX_JSON_BYTES if entry.role != "media" else MAX_MEMBER_BYTES
            if entry.size > cap or files[path].file_size != entry.size:
                raise _bad("size_mismatch", "Размер файла не совпадает с manifest.json", member=path)
            blob = _read_capped(zf, files[path], min(cap, entry.size))
            if len(blob) != entry.size:
                raise _bad("size_mismatch", "Размер файла не совпадает с manifest.json", member=path)
            if hashlib.sha256(blob).hexdigest() != entry.sha256:
                raise _bad("hash_mismatch", "sha256 не совпадает с manifest.json", member=path)
            blobs[path] = blob

    def js(path: str) -> Any:
        try:
            return json.loads(blobs[path].decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise _bad("bad_json", "Повреждённый JSON в пакете", member=path) from None

    root = "data/map.json" if manifest.kind == "map" else "data/campaign.json"
    if root not in listed:
        raise _bad("no_root", "В пакете нет основного документа", member=root)
    data = validate_map(js(root)) if manifest.kind == "map" else validate_campaign(js(root))
    if data["id"] != manifest.root_id:
        raise _bad("root_mismatch", "manifest.json не соответствует документу")
    maps: dict[str, dict] = {}
    defs: dict[str, dict] = {}
    media: list[tuple[FileEntry, bytes]] = []
    for path, entry in listed.items():
        if entry.role == "map":
            if manifest.kind != "campaign" or not path.startswith("data/maps/"):
                raise _bad("unexpected_member", "Карта вне ожидаемого места", member=path)
            m = validate_map(js(path))
            key = f"{m['id']}@{m['version']}"
            if path != f"data/maps/{key}.json" or key in maps:
                raise _bad("map_mismatch", "Имя файла карты не соответствует её id/версии", member=path)
            maps[key] = m
        elif entry.role == "definition":
            d = validate_definition(js(path), where=path)
            if path != f"definitions/{d['id']}.json" or d["id"] in defs:
                raise _bad("definition_mismatch", "Имя файла определения не соответствует id", member=path)
            defs[d["id"]] = d
        elif entry.role == "media":
            aid = entry.asset_id or ""
            if not _SHA_RE.match(aid) or aid != entry.sha256 or not _ASSET_RE.match(aid):
                raise _bad("media_id", "Идентификатор медиа должен быть sha256 содержимого", member=path)
            try:
                fmt, _, _ = inspect_image(blobs[path])
            except AssetError as e:
                raise _bad("bad_media", e.message, member=path) from None
            ext, mime = FORMATS[fmt]
            if path != f"media/{aid}.{ext}" or (entry.mime and entry.mime != mime):
                raise _bad("media_mismatch", "Тип медиа не совпадает с содержимым", member=path)
            if (entry.license or "").lower() not in DISTRIBUTABLE:
                raise _bad("media_license", "Медиа без допустимой лицензии не принимается", member=path)
            media.append((entry.model_copy(update={"mime": mime}), blobs[path]))
        elif path != root:
            raise _bad("unexpected_member", "Лишний документ в пакете", member=path)
    if manifest.kind == "campaign":
        need = {f"{m}@{v}" for m, v in map_refs(data)}
        missing = sorted(need - set(maps))
        if missing:
            raise _bad("missing_maps", "В пакете нет карт сцен", maps=missing)
    return Package(manifest, data, maps, defs, media)


def _supersede(db, row_type, rid: str) -> None:
    """The current version of a card or a map steps back before a newer one is added (as an ordinary save does it)."""
    cur = db.scalar(select(row_type).where(row_type.id == rid, row_type.superseded == 0))
    if cur is not None:
        cur.superseded = 1
        db.flush()


class Importer:
    def __init__(self, store: Store) -> None:
        self.store = store

    def plan(self, db, pkg: Package, resolutions: dict[str, dict]) -> tuple[dict, list[dict]]:
        """Decide every entry (insert / reuse) and collect conflicts. Writes nothing."""
        conflicts: list[dict] = []
        plan: dict[str, Any] = {"defs": [], "reuse_defs": [], "maps": [], "reuse_maps": [], "campaign": None}
        names_taken: dict[str, str] = {}

        def res(key: str) -> dict:
            r = resolutions.get(key) or {}
            return r if isinstance(r, dict) else {}

        for did, d in sorted(pkg.defs.items()):
            r = res(f"definition:{did}")
            cur = db.scalar(select(DefinitionRow).where(DefinitionRow.id == did, DefinitionRow.superseded == 0))
            if cur is not None:
                if _same_def(json.loads(cur.data_json), d) or r.get("action") == "use_existing":
                    plan["reuse_defs"].append(did)
                    continue
                # never in place of a card of the program: an older copy of it would shut out every later correction
                own = cur.kind == d["kind"] and did not in _shipped_cards()
                if r.get("action") != "take" or not own:
                    conflicts.append({"entry": f"definition:{did}", "code": "id_exists_different", "name": d["name"],
                                      "existing": {"id": cur.id, "name": cur.name, "version": cur.version},
                                      "resolutions": ["use_existing", "take"] if own else ["use_existing"]})
                    continue
                d = dict(d, version=cur.version + 1)            # W11: the sender's card as the next version of ours
            elif r.get("action") == "rename" and isinstance(r.get("name"), str):
                d = dict(d, name=r["name"])
                validate_definition(d, where=f"definition:{did}")
            n = normalize_name(d["name"])
            holder = db.scalar(select(DefinitionRow).where(DefinitionRow.norm_name == n, DefinitionRow.superseded == 0,
                                                           DefinitionRow.id != did))
            if holder is not None or n in names_taken:
                ex = {"id": holder.id, "name": holder.name, "kind": holder.kind} if holder else {"id": names_taken[n]}
                conflicts.append({"entry": f"definition:{did}", "code": "name_taken", "name": d["name"],
                                  "existing": ex, "resolutions": ["rename"]})
                continue
            names_taken[n] = did
            plan["defs"].append(d)

        map_names: dict[str, str] = {}
        renumbered: dict[tuple[str, int], int] = {}             # (map, the sender's version) -> its version here
        planned: dict[str, int] = {}                            # map -> the highest version this import adds
        maps = dict(pkg.maps)
        if pkg.manifest.kind == "map":
            maps = {f"{pkg.data['id']}@{pkg.data['version']}": pkg.data}
        for key, m in sorted(maps.items(), key=lambda kv: (kv[1]["id"], kv[1]["version"])):
            r = res(f"map:{m['id']}")
            exact = db.get(MapRow, (m["id"], m["version"]))
            latest = db.scalar(select(func.max(MapRow.version)).where(MapRow.id == m["id"]))
            if exact is not None and (json.loads(exact.data_json) == m or r.get("action") == "use_existing"):
                plan["reuse_maps"].append(key)
                continue
            if latest is not None:
                if r.get("action") != "take":
                    conflicts.append({"entry": f"map:{m['id']}", "code": "id_exists_different", "name": m["name"],
                                      "resolutions": ["use_existing", "take"] if exact is not None else ["take"]})
                    continue
                # W11: beside the versions that are here already; the campaign's scenes are told its number below
                top = max(latest, planned.get(m["id"], 0))
                if m["version"] <= top:
                    renumbered[(m["id"], m["version"])] = top + 1
                    m = dict(m, version=top + 1)
            elif r.get("action") == "rename" and isinstance(r.get("name"), str):
                m = validate_map(dict(m, name=r["name"]))
            n = normalize_name(m["name"])
            holder = db.scalar(select(MapRow).where(MapRow.norm_name == n, MapRow.superseded == 0, MapRow.id != m["id"]))
            if holder is not None or map_names.get(n, m["id"]) != m["id"]:     # W29: two versions of one map share its name
                conflicts.append({"entry": f"map:{m['id']}", "code": "name_taken", "name": m["name"],
                                  "existing": {"id": holder.id, "name": holder.name} if holder else {"id": map_names[n]},
                                  "resolutions": ["rename"]})
                continue
            map_names[n] = m["id"]
            planned[m["id"]] = m["version"]
            plan["maps"].append(m)

        if pkg.manifest.kind == "campaign":
            c = dict(pkg.data)
            r = res(f"campaign:{c['id']}")
            if r.get("action") == "new_id":                     # the import window sends a name: the id is ours to make
                c["id"] = r["id"] if isinstance(r.get("id"), str) else f"{c['id'][:80]}.c{uuid.uuid4().hex[:6]}"
            if renumbered:
                c["scenes"] = [dict(s, map_version=renumbered.get((s["map_id"], s["map_version"]), s["map_version"]))
                               for s in c.get("scenes", [])]
            if r.get("action") in ("rename", "new_id") and isinstance(r.get("name"), str):
                c["name"] = r["name"]
            c = validate_campaign(c)
            if db.get(CampaignRow, c["id"]) is not None:
                conflicts.append({"entry": f"campaign:{pkg.data['id']}", "code": "id_exists", "name": c["name"],
                                  "resolutions": ["new_id"]})
            else:
                holder = db.scalar(select(CampaignRow).where(CampaignRow.norm_name == normalize_name(c["name"])))
                if holder is not None:
                    conflicts.append({"entry": f"campaign:{pkg.data['id']}", "code": "name_taken", "name": c["name"],
                                      "existing": {"id": holder.id, "name": holder.name},
                                      "resolutions": ["rename", "new_id"]})
                else:
                    plan["campaign"] = c
        return plan, conflicts

    def _left_out(self, db, pkg: Package) -> list[dict]:
        """Files the package speaks of but does not carry and this computer does not have either. Worked out from the
        documents: the manifest's own list only adds the reason (it is the sender's word)."""
        from app.store import media as media_pack

        said = {w["asset_id"]: w for w in pkg.manifest.warnings if isinstance(w.get("asset_id"), str)}
        maps = [pkg.data] if pkg.manifest.kind == "map" else list(pkg.maps.values())
        uses = media_uses(maps, pkg.defs.values(), pkg.data if pkg.manifest.kind == "campaign" else None)
        here = {e.asset_id for e, _ in pkg.media} | set(media_pack.available_ids(self.store)) | _game_icons(uses, pkg.defs.values())
        out = []
        for aid in sorted(uses):
            if aid in here or db.get(AssetRow, aid) is not None:
                continue
            code = said.get(aid, {}).get("code")
            out.append({"code": code if isinstance(code, str) and code in LEFT_OUT else "media_not_packed",
                        "asset_id": aid, "used_in": uses[aid][:USES_SHOWN]})
        return out

    def import_package(self, src: bytes | IO[bytes], *, resolutions: dict[str, dict] | None = None,
                       dry_run: bool = False) -> dict:
        pkg = read_package(src)
        resolutions = resolutions or {}
        with self.store.lock, self.store.sm() as db:
            plan, conflicts = self.plan(db, pkg, resolutions)
            summary = {"kind": pkg.manifest.kind, "root_id": pkg.manifest.root_id, "name": pkg.manifest.name,
                       "definitions": [d["id"] for d in plan["defs"]], "reused_definitions": plan["reuse_defs"],
                       "maps": [f"{m['id']}@{m['version']}" for m in plan["maps"]], "reused_maps": plan["reuse_maps"],
                       "campaign": plan["campaign"]["id"] if plan["campaign"] else None,
                       "media": [e.asset_id for e, _ in pkg.media], "warnings": pkg.manifest.warnings,
                       "left_out": self._left_out(db, pkg)}
            if conflicts:
                raise Conflict("import_conflicts", f"Конфликтов: {len(conflicts)}; ничего не импортировано",
                               conflicts=conflicts, summary=summary)
            if dry_run:
                return summary | {"dry_run": True}
            created: list[Path] = []
            try:
                self.store.assets_dir.mkdir(parents=True, exist_ok=True)
                for entry, blob in pkg.media:
                    ext = MIME_EXT[entry.mime or ""]
                    target = self.store.assets_dir / f"{entry.asset_id}.{ext}"
                    if not (target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == entry.asset_id):
                        existed = target.exists()
                        tmp = target.with_name(f".{target.name}.import.tmp")
                        tmp.write_bytes(blob)
                        tmp.replace(target)
                        if not existed:
                            created.append(target)
                    if db.get(AssetRow, entry.asset_id) is None:
                        _, w, h = inspect_image(blob)
                        db.add(AssetRow(id=entry.asset_id, filename=target.name, mime=entry.mime, width=w, height=h,
                                        size_bytes=len(blob), rel_path=target.name, created_at=utcnow()))
                    if db.get(AssetMetaRow, entry.asset_id) is None:
                        db.add(AssetMetaRow(asset_id=entry.asset_id, license=(entry.license or "").lower(),
                                            author=entry.author[:120], attribution=entry.attribution))
                for d in plan["defs"]:
                    _supersede(db, DefinitionRow, d["id"])
                    db.add(def_row(d, d.get("version", 1)))
                for m in plan["maps"]:
                    _supersede(db, MapRow, m["id"])
                    db.add(map_row(m, m["version"]))
                    db.flush()
                if plan["campaign"]:
                    c = plan["campaign"]
                    now = utcnow()
                    db.add(CampaignRow(id=c["id"], name=c["name"].strip(), norm_name=normalize_name(c["name"]),
                                       prep=c.get("prep", "manual"), data_json=json.dumps(c, ensure_ascii=False),
                                       created_at=now, updated_at=now, rev=1))
                db.commit()
            except BaseException as e:
                db.rollback()
                for p in created:
                    p.unlink(missing_ok=True)
                if isinstance(e, IntegrityError):  # a concurrent writer took a name/id after the plan
                    raise Conflict("import_conflicts", "Название или идентификатор заняты; ничего не импортировано",
                                   conflicts=[], summary=summary) from None
                raise
            return summary | {"dry_run": False}
