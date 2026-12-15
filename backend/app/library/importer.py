"""Atomic pack import from a local directory (A1.4, ADR-0009 "Импорт" + clarification 5).

Steps: journal row `staging` -> manifest rules -> dependencies -> every file copied into
`<data>/packs/.staging/<import_id>/` with size + sha256 checked while copying -> full decode in a
separate process (content decides the format, not the extension) -> `verified` -> atomic rename
to `<data>/packs/<id>@<version>/` -> index rows in one transaction -> `installed`.
Any failure removes the staging directory and marks the journal `failed` with the reason; the
index never points at unchecked files. `recover()` at start-up rolls back interrupted imports.

Archives (.tbpack zip) are NOT accepted in this slice: only an unpacked directory, so there is no
unpacking step to attack (zip-slip/zip-bomb tests belong to the archive importer, not written yet).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import uuid
from pathlib import Path

from sqlalchemy import select

from app.library.decode import decode
from app.library.manifest import (
    ALPHA_REQUIRED, AUDIO_CATEGORIES, SQUARE_REQUIRED, Manifest, ManifestError, Problem, satisfies,
    parse_version, validate_manifest,
)
from app.library.registry import CORE, Library
from app.storage.db import LibraryAssetRow, PackImportRow, PackRow, SaveRow, SessionRow, utcnow

MAX_FILES = 2000
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
CHUNK = 1024 * 1024


class ImportError_(Exception):
    def __init__(self, problems: list[Problem]):
        super().__init__("; ".join(f"{p.path}: {p.message}" for p in problems[:5]))
        self.problems = problems


def _p(path: str, code: str, msg: str) -> Problem:
    return Problem(path=path, code=code, message=msg)


def _journal(lib: Library, iid: str, **kw) -> None:
    with lib.sm() as db:
        row = db.get(PackImportRow, iid)
        if row is None:
            row = PackImportRow(id=iid, created_at=utcnow(), **kw)
            db.add(row)
        for k, v in kw.items():
            setattr(row, k, v)
        row.updated_at = utcnow()
        db.commit()


def _scan(src: Path) -> dict[str, Path]:
    """Every entry of the source dir; links, devices and anything not a plain file/dir are refused."""
    found: dict[str, Path] = {}
    for root, dirs, files in os.walk(src, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            st = os.lstat(p)
            rel = p.relative_to(src).as_posix()
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:  # symlink/reparse point
                raise ImportError_([_p(rel, "unsafe_path", "ссылки в пакете запрещены")])
            if stat.S_ISREG(st.st_mode):
                found[rel] = p
            elif not stat.S_ISDIR(st.st_mode):
                raise ImportError_([_p(rel, "unsafe_path", "в пакете только файлы и папки")])
        if len(found) > MAX_FILES:
            raise ImportError_([_p("(pack)", "too_many_files", f"больше {MAX_FILES} файлов")])
    return found


def _copy_checked(src: Path, dst: Path, want_bytes: int, want_sha: str) -> Problem | None:
    h, n = hashlib.sha256(), 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while chunk := fi.read(CHUNK):
            n += len(chunk)
            if n > want_bytes:  # stop early: never copy more than the manifest promised
                return _p("file", "size_mismatch", f"файл больше заявленных {want_bytes} байт")
            h.update(chunk)
            fo.write(chunk)
    if n != want_bytes:
        return _p("file", "size_mismatch", f"{n} байт вместо {want_bytes}")
    if h.hexdigest() != want_sha:
        return _p("file", "hash_mismatch", "sha256 не совпадает с манифестом")
    return None


def _check_media(lib: Library, m: Manifest, staging: Path) -> list[Problem]:
    probs: list[Problem] = []
    for i, a in enumerate(m.assets):
        p = f"assets[{i}]"
        if a.category in AUDIO_CATEGORIES:
            probs.append(_p(p, "unsupported_media", "звук пока не принимается: декодер OGG не утверждён"))
            continue
        info = decode(staging / a.file)
        if not info.get("ok"):
            probs.append(_p(f"{p}.file", info.get("code", "undecodable"), info.get("message", "")))
            continue
        if info.get("mime") != a.mime:
            probs.append(_p(f"{p}.mime", "content_mismatch",
                            f"содержимое — {info.get('format')}, а в манифесте {a.mime}"))
        w, h = info["width"], info["height"]
        if a.category in ALPHA_REQUIRED and not info.get("alpha"):
            probs.append(_p(f"{p}.file", "alpha_required", "нужен альфа-канал"))
        if a.category in SQUARE_REQUIRED and w != h:
            probs.append(_p(f"{p}.file", "not_square", f"{w}x{h}, нужен квадрат"))
        if a.map and (a.map.width_px, a.map.height_px) != (w, h):
            probs.append(_p(f"{p}.map", "geometry_mismatch", f"файл {w}x{h}, в манифесте {a.map.width_px}x{a.map.height_px}"))
    return probs


def _deps(lib: Library, m: Manifest) -> list[Problem]:
    probs = []
    with lib.sm() as db:
        for pid, rng in m.requires.packs.items():
            vs = lib.installed_versions(db, pid)
            if not any(satisfies(parse_version(v), rng) for v in vs):
                probs.append(_p(f"requires.packs.{pid}", "missing_dependency", f"нужен пакет {pid} {rng}"))
        for i, a in enumerate(m.assets):  # fallbacks into other installed packs
            if a.fallback and not a.fallback.startswith((f"{m.id}:", f"{CORE}:")):
                fb = lib.get(a.fallback, db=db)
                if fb is None or fb.category != a.category:
                    probs.append(_p(f"assets[{i}].fallback", "fallback_missing", f"{a.fallback} не установлен"))
    return probs


def import_pack(lib: Library, src: Path) -> tuple[str, str, bool]:
    """Returns (pack_id, version, newly_installed). Raises ImportError_ with all problems."""
    src = Path(src)
    iid = uuid.uuid4().hex[:16]
    staging_root = lib.packs_dir / ".staging"
    staging = staging_root / iid
    _journal(lib, iid, status="staging", staging_dir=f".staging/{iid}", pack_id=None, version=None, reason=None)
    try:
        with lib.lock:
            return _import_locked(lib, src, iid, staging)
    except (ImportError_, ManifestError) as e:
        shutil.rmtree(staging, ignore_errors=True)
        _journal(lib, iid, status="failed", reason=json.dumps([p.model_dump() for p in e.problems], ensure_ascii=False))
        raise ImportError_(e.problems) from None
    except Exception as e:
        shutil.rmtree(staging, ignore_errors=True)
        _journal(lib, iid, status="failed", reason=f"{type(e).__name__}: {e}")
        raise


def _import_locked(lib: Library, src: Path, iid: str, staging: Path) -> tuple[str, str, bool]:
    if not src.is_dir():
        raise ImportError_([_p("(source)", "not_a_directory", "импорт только из распакованной папки пакета")])
    mf = src / "manifest.json"
    if not mf.is_file() or mf.stat().st_size > MAX_MANIFEST_BYTES:
        raise ImportError_([_p("manifest.json", "no_manifest", "нет manifest.json или он слишком большой")])
    raw_bytes = mf.read_bytes()
    try:
        raw = json.loads(raw_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ImportError_([_p("manifest.json", "bad_json", str(e)[:200])]) from None
    m = validate_manifest(raw, lib.core_categories())
    if m.id == CORE or m.id.startswith("tb.core."):
        raise ImportError_([_p("id", "reserved", "пакет tb.core встроенный")])
    from app.content.entities import validate_entities  # N2: entity definitions of the pack
    probs = validate_entities(lib, m)
    probs += _deps(lib, m)
    if probs:
        raise ImportError_(probs)
    msha = hashlib.sha256(raw_bytes).hexdigest()
    with lib.sm() as db:
        prev = db.get(PackRow, (m.id, m.version))
        if prev is not None:
            if prev.manifest_sha256 == msha:  # repeated import of the same version: a no-op
                _journal(lib, iid, status="installed", pack_id=m.id, version=m.version, reason="already installed")
                return m.id, m.version, False
            raise ImportError_([_p("version", "version_exists", f"{m.id} {m.version} уже установлен с другим содержимым")])
    files = _scan(src)
    listed = {a.file for a in m.assets} | {"manifest.json"}
    extra = sorted(set(files) - listed)
    if extra:
        raise ImportError_([_p(e, "unlisted_file", "файла нет в манифесте") for e in extra[:10]])
    missing = sorted(listed - set(files))
    if missing:
        raise ImportError_([_p(e, "missing_file", "файл из манифеста отсутствует") for e in missing[:10]])
    if sum(files[a.file].stat().st_size for a in m.assets) > MAX_TOTAL_BYTES:
        raise ImportError_([_p("(pack)", "too_large", "пакет больше лимита")])
    _journal(lib, iid, status="staging", pack_id=m.id, version=m.version)
    staging.mkdir(parents=True)
    for i, a in enumerate(m.assets):
        dst = (staging / a.file).resolve()
        if staging.resolve() not in dst.parents:
            raise ImportError_([_p(f"assets[{i}].file", "unsafe_path", "путь вне пакета")])
        prob = _copy_checked(files[a.file], dst, a.bytes, a.sha256)
        if prob:
            raise ImportError_([prob.model_copy(update={"path": f"assets[{i}].{prob.path}"})])
    (staging / "manifest.json").write_bytes(raw_bytes)
    probs = _check_media(lib, m, staging)
    if probs:
        raise ImportError_(probs)
    _journal(lib, iid, status="verified")
    final_name = f"{m.id}@{m.version}"
    final = lib.packs_dir / final_name
    if final.exists():  # leftover of a crash between rename and index: never trusted, replaced
        shutil.rmtree(final)
    os.replace(staging, final)  # atomic on the same volume
    try:
        with lib.sm() as db:
            db.add(PackRow(id=m.id, version=m.version, source="user", manifest_json=raw_bytes.decode("utf-8"),
                           manifest_sha256=msha, dir=final_name, enabled=1, installed_at=utcnow()))
            for a in m.assets:
                meta = {"title": a.title, "tags": a.tags, "context": a.context or m.contexts,
                        "map": a.map.model_dump(mode="json") if a.map else None, "spoiler": a.spoiler,
                        "fallback": a.fallback,
                        "license": (a.license or m.license_default).model_dump(mode="json"),
                        "provenance": a.provenance.model_dump(mode="json") if a.provenance else None}
                db.add(LibraryAssetRow(pack_id=m.id, version=m.version, asset_id=a.id, category=a.category,
                                       sha256=a.sha256, file=a.file, mime=a.mime,
                                       meta_json=json.dumps(meta, ensure_ascii=False)))
            db.commit()
    except Exception:
        shutil.rmtree(final, ignore_errors=True)
        raise
    _journal(lib, iid, status="installed")
    return m.id, m.version, True


def recover(lib: Library) -> list[str]:
    """At start-up: roll back imports that never reached `installed`; drop pack dirs without index."""
    rolled = []
    with lib.sm() as db:
        for row in db.scalars(select(PackImportRow).where(PackImportRow.status.in_(("staging", "verified")))).all():
            shutil.rmtree(lib.packs_dir / row.staging_dir, ignore_errors=True)
            if row.pack_id and row.version and db.get(PackRow, (row.pack_id, row.version)) is None:
                shutil.rmtree(lib.packs_dir / f"{row.pack_id}@{row.version}", ignore_errors=True)
            row.status, row.reason, row.updated_at = "failed", "interrupted: rolled back at start-up", utcnow()
            rolled.append(row.id)
        db.commit()
        indexed = {p.dir for p in db.scalars(select(PackRow)).all()}
    if lib.packs_dir.is_dir():
        for d in lib.packs_dir.iterdir():
            if d.is_dir() and d.name != ".staging" and d.name not in indexed:
                shutil.rmtree(d, ignore_errors=True)
        shutil.rmtree(lib.packs_dir / ".staging", ignore_errors=True)
    return rolled


def uses_of(lib: Library, pack_id: str, version: str) -> list[str]:
    """Campaigns and saves whose content lock pins this pack version (A1.5: keep it installed)."""
    needle = f'"{pack_id}":"{version}"'
    out = []
    with lib.sm() as db:
        for sid, raw in db.execute(select(SessionRow.id, SessionRow.state_json)).all():
            if needle in raw.replace(" ", ""):
                out.append(f"campaign:{sid}")
        for sid, raw in db.execute(select(SaveRow.id, SaveRow.state_json)).all():
            if needle in raw.replace(" ", ""):
                out.append(f"save:{sid}")
        from app.storage.db import ScenarioVersionRow, TableSetVersionRow
        for sid, n, raw in db.execute(select(TableSetVersionRow.set_id, TableSetVersionRow.n,
                                             TableSetVersionRow.lock_json)).all():
            if needle in raw.replace(" ", ""):
                out.append(f"tableset:{sid}@{n}")
        for sid, raw in db.execute(select(ScenarioVersionRow.scenario_id, ScenarioVersionRow.lock_json)).all():
            if needle in raw.replace(" ", ""):
                out.append(f"scenario:{sid}")
    return out


def remove_pack(lib: Library, pack_id: str, version: str) -> None:
    with lib.lock:  # check and delete under the lock publications take too: no pin can appear in between
        users = uses_of(lib, pack_id, version)
        if users:
            raise ImportError_([_p(f"{pack_id}@{version}", "in_use", f"версия закреплена: {', '.join(users[:5])}")])
        _remove_unlocked(lib, pack_id, version)


def _remove_unlocked(lib: Library, pack_id: str, version: str) -> None:
    with lib.sm() as db:
        row = db.get(PackRow, (pack_id, version))
        if row is None:
            raise ImportError_([_p(f"{pack_id}@{version}", "unknown_pack", "пакет не установлен")])
        d = row.dir
        db.query(LibraryAssetRow).filter_by(pack_id=pack_id, version=version).delete()
        db.delete(row)
        db.commit()
    shutil.rmtree(lib.packs_dir / d, ignore_errors=True)
