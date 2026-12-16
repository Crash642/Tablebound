"""Portable content, first slice (follow-up E2; EXPERIMENTAL technical format, UX not agreed).

Moves author content from the GM's computer to the one at the table WITHOUT a second import path:
every pack goes through `importer.import_pack` (manifest, sha256, content sniffing, isolated decode,
staging, journal, recovery). Only unpacked directories (no ZIP: the archive rules of AL-04 are not
written yet).

- map export     : one library map as a minimal A1 pack `<pack>.map_<asset>` (image + MapMeta geometry:
                   size, cell, origin). Regions/spawn points are scenario data and travel with a bundle.
- scenario bundle: `bundle.json` (format tb.bundle@1: the scenario source doc) + `packs/<id>@<version>/`
                   = verbatim copies of every pinned pack version. Refs stay the same, so nothing has to
                   be relinked on the other computer.
- import         : packs first (an identical version is a no-op, a different one with the same version
                   is refused), then the doc as a new draft that is published by the normal validator
                   (`blind=True`: blind draft + blind publication, the importer never prints the story).
                   On any failure the packs this import added are removed again and no draft is left.

Never exported: the DB, saves, campaigns, the hardware/projector profile, absolute paths, blind drafts
(reveal first), assets whose licence does not allow redistribution.

    python -m app.library.portable --data <dir> export-map <ref> <out dir>
    python -m app.library.portable --data <dir> export-scenario <u_id> <out dir>
    python -m app.library.portable --data <dir> import <bundle or pack dir> [--blind]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from app.library import importer
from app.library.manifest import PACK_ID, REF, SEMVER, Manifest, Problem
from app.storage.db import PackRow, ScenarioDraftRow, ScenarioVersionRow

BUNDLE_FORMAT = "tb.bundle@1"
MAX_BUNDLE_JSON = 2 * 1024 * 1024
MAX_PACKS = 32
# Licences that allow passing the file on unchanged (with attribution where required). Anything
# else is refused for export unless the asset is marked as the author's own (`original: true`).
REDISTRIBUTABLE = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-3.0", "MIT", "Apache-2.0", "OFL-1.1",
                   "LicenseRef-Tablebound-Original"}


class PortableError(Exception):
    def __init__(self, problems: list[Problem]):
        super().__init__("; ".join(f"{p.path}: {p.message}" for p in problems[:5]))
        self.problems = problems


def _p(path: str, code: str, msg: str) -> Problem:
    return Problem(path=path, code=code, message=msg)


class BundlePack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=PACK_ID)
    version: str = Field(pattern=SEMVER)
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: str = Field(pattern=r"^tb\.bundle@1$")
    kind: str = Field(pattern=r"^scenario$")
    title: str = Field(max_length=80)
    doc: dict[str, Any]
    packs: list[BundlePack] = Field(max_length=MAX_PACKS)


# --- export -----------------------------------------------------------------------------------------

def _licence_ok(manifest: Manifest, asset) -> bool:
    lic = getattr(asset, "license", None) or manifest.license_default
    return lic is not None and (lic.original or lic.spdx in REDISTRIBUTABLE)


def _pack_row(lib, pack_id: str, version: str) -> PackRow:
    with lib.sm() as db:
        row = db.get(PackRow, (pack_id, version))
    if row is None:
        raise PortableError([_p(f"{pack_id}@{version}", "unknown_pack", "версия пакета не установлена")])
    return row


def _verified_copy(src: Path, dst: Path, sha: str) -> None:
    data = src.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:  # the installed file changed on disk: never pass it on
        raise PortableError([_p(src.name, "hash_mismatch", "файл пакета на диске не совпадает с манифестом")])
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)


def _fresh_out(out: Path) -> None:
    if out.exists() and any(out.iterdir()):
        raise PortableError([_p(str(out.name), "out_not_empty", "папка экспорта должна быть новой или пустой")])
    out.mkdir(parents=True, exist_ok=True)


def export_pack(lib, pack_id: str, version: str, out: Path) -> None:
    """A verbatim copy of one installed pack version (manifest bytes unchanged -> same manifest sha)."""
    row = _pack_row(lib, pack_id, version)
    m = Manifest.model_validate_json(row.manifest_json)
    blocked = [a.id for a in m.assets if not _licence_ok(m, a)]
    if blocked:
        raise PortableError([_p(f"{pack_id}:{a}", "licence_blocks_export", "лицензия не разрешает передачу")
                             for a in blocked[:10]])
    _fresh_out(out)
    src = lib.packs_dir / row.dir
    (out / "manifest.json").write_bytes(row.manifest_json.encode("utf-8"))  # verbatim: no newline translation
    if hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest() != row.manifest_sha256:
        raise PortableError([_p("manifest.json", "hash_mismatch", "манифест не совпадает с установленным")])
    for a in m.assets:
        _verified_copy(src / a.file, out / a.file, a.sha256)


def export_map(lib, ref: str, out: Path) -> str:
    """One map as a minimal pack. Returns the new ref (`<pack>.map_<asset>:<asset>`)."""
    mt = REF.match(ref)
    if not mt:
        raise PortableError([_p("ref", "bad_ref", "нужна ссылка вида pack.id:asset.id")])
    pack_id, asset_id = mt.groups()
    a = lib.get(ref)
    if a is None or a.category != "map":
        raise PortableError([_p("ref", "not_a_map", "такой карты нет в библиотеке")])
    row = _pack_row(lib, a.pack, a.version)
    m = Manifest.model_validate_json(row.manifest_json)
    entry = next(e for e in m.assets if e.id == asset_id)
    if not _licence_ok(m, entry):
        raise PortableError([_p(ref, "licence_blocks_export", "лицензия не разрешает передачу")])
    new_id = f"{pack_id}.map_{asset_id.replace('.', '_').replace('-', '_')}"[:80]
    manifest = {"manifest_version": 1, "id": new_id, "version": m.version, "title": entry.title or m.title,
                "contexts": list(entry.context or m.contexts), "license_default": m.license_default.model_dump()
                if m.license_default else None, "assets": [json.loads(entry.model_dump_json(exclude_none=True))]}
    if manifest["license_default"] is None:
        manifest.pop("license_default")
    manifest = Manifest.model_validate(manifest).model_dump(mode="json", exclude_none=True)
    _fresh_out(out)
    _verified_copy(lib.packs_dir / row.dir / entry.file, out / entry.file, entry.sha256)
    (out / "manifest.json").write_bytes(json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
    return f"{new_id}:{asset_id}"


def export_scenario(lib, scenario_id: str, out: Path) -> dict[str, Any]:
    """Bundle = the source doc of a published version + its pinned packs. The draft must still be
    what was published (otherwise the bundle would carry an unpublished story)."""
    from app.content.compose import compile_document
    from app.domain.state import ContentLock
    with lib.sm() as db:
        v = db.get(ScenarioVersionRow, scenario_id)
        d = db.get(ScenarioDraftRow, v.draft_id) if v else None
    if v is None or d is None:
        raise PortableError([_p("scenario", "unknown_scenario", "опубликованная версия не найдена")])
    if d.blind:
        raise PortableError([_p("scenario", "blind", "сюрприз-приключение не экспортируется до явного раскрытия")])
    doc = json.loads(d.doc_json)
    lock = ContentLock.model_validate_json(v.lock_json)
    compiled, _ = compile_document(lib, doc, scenario_id, f"scenario:{scenario_id}")
    if json.dumps(compiled, sort_keys=True) != json.dumps(json.loads(v.compiled_json), sort_keys=True):
        raise PortableError([_p("doc", "draft_changed", "черновик изменён после публикации: опубликуйте заново")])
    packs = sorted({(pin.pack, pin.version) for pin in lock.assets.values()}
                   | set(lock.packs.items()))
    packs = [(pid, ver) for pid, ver in packs if pid != "tb.core"]  # built in on every computer
    _fresh_out(out)
    entries = []
    for pid, ver in packs:
        export_pack(lib, pid, ver, out / "packs" / f"{pid}@{ver}")
        entries.append({"id": pid, "version": ver, "manifest_sha256": _pack_row(lib, pid, ver).manifest_sha256})
    bundle = Bundle(format=BUNDLE_FORMAT, kind="scenario", title=d.title, doc=doc, packs=entries)
    (out / "bundle.json").write_bytes(bundle.model_dump_json(indent=1).encode("utf-8"))
    return {"packs": len(entries)}


# --- import -----------------------------------------------------------------------------------------

def _plain_dir(p: Path, what: str) -> None:
    import os
    import stat
    st = os.lstat(p)
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400 or not stat.S_ISDIR(st.st_mode):
        raise PortableError([_p(what, "unsafe_path", "нужна обычная папка (без ссылок)")])


def import_bundle(lib, src: Path, *, blind: bool = False) -> dict[str, Any]:
    """Installs a scenario bundle or a single pack dir. Atomic in effect: on failure the packs this
    call added are removed again and no draft/version remains."""
    from app.content import authoring
    _plain_dir(src, "(bundle)")
    if (src / "manifest.json").is_file() and not (src / "bundle.json").exists():
        pid, ver, new = importer.import_pack(lib, src)  # a map/pack export
        return {"kind": "pack", "pack": pid, "version": ver, "new": new}
    bj = src / "bundle.json"
    if not bj.is_file() or bj.stat().st_size > MAX_BUNDLE_JSON:
        raise PortableError([_p("bundle.json", "no_bundle", "нет bundle.json или он слишком большой")])
    try:
        bundle = Bundle.model_validate_json(bj.read_bytes())
    except ValidationError as e:
        raise PortableError([_p(".".join(str(x) for x in err["loc"]) or "bundle.json", "bad_bundle", str(err["msg"]))
                             for err in e.errors()[:10]]) from None
    expected = {f"{p.id}@{p.version}" for p in bundle.packs}
    packs_dir = src / "packs"
    present = set()
    if packs_dir.exists():
        _plain_dir(packs_dir, "packs")
        present = {c.name for c in packs_dir.iterdir()}
    if present != expected:
        raise PortableError([_p("packs", "bundle_mismatch",
                                f"папки пакетов не совпадают с bundle.json: лишние {sorted(present - expected)[:5]}, "
                                f"нет {sorted(expected - present)[:5]}")])
    added: list[tuple[str, str]] = []
    try:
        for p in bundle.packs:
            d = packs_dir / f"{p.id}@{p.version}"
            _plain_dir(d, f"packs/{d.name}")
            msha = hashlib.sha256((d / "manifest.json").read_bytes()).hexdigest()
            if msha != p.manifest_sha256:
                raise PortableError([_p(f"packs/{d.name}", "hash_mismatch", "манифест не совпадает с bundle.json")])
            pid, ver, new = importer.import_pack(lib, d)
            if (pid, ver) != (p.id, p.version):
                raise PortableError([_p(f"packs/{d.name}", "bundle_mismatch", "в папке другой пакет")])
            if new:
                added.append((pid, ver))
        draft = authoring.save_draft(lib, None, bundle.doc, "import", blind)
        try:
            pub = authoring.publish_draft(lib, draft["id"], blind_path=blind)
        except Exception:
            _drop_draft(lib, draft["id"])
            raise
    except importer.ImportError_ as e:
        _rollback(lib, added)
        raise PortableError(e.problems) from None
    except Exception:
        _rollback(lib, added)
        raise
    out = {"kind": "scenario", "scenario_id": pub["scenario_id"], "draft_id": draft["id"],
           "packs_added": [f"{a}@{b}" for a, b in added]}
    if not blind:
        out["title"] = bundle.title
    return out


def _drop_draft(lib, draft_id: str) -> None:
    with lib.lock, lib.sm() as db:
        for v in db.scalars(select(ScenarioVersionRow).where(ScenarioVersionRow.draft_id == draft_id)).all():
            db.delete(v)
        row = db.get(ScenarioDraftRow, draft_id)
        if row is not None:
            db.delete(row)
        db.commit()


def _rollback(lib, added: list[tuple[str, str]]) -> None:
    for pid, ver in reversed(added):
        try:
            importer.remove_pack(lib, pid, ver)
        except Exception:  # pragma: no cover - a pinned pack is left (it is complete and valid)
            pass


def main(argv: list[str] | None = None) -> int:
    from app.library.cli import _lib
    ap = argparse.ArgumentParser(prog="python -m app.library.portable")
    ap.add_argument("--data", required=True, type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("export-map")
    m.add_argument("ref")
    m.add_argument("out", type=Path)
    s = sub.add_parser("export-scenario")
    s.add_argument("scenario")
    s.add_argument("out", type=Path)
    i = sub.add_parser("import")
    i.add_argument("src", type=Path)
    i.add_argument("--blind", action="store_true")
    a = ap.parse_args(argv)
    lib = _lib(a.data)
    try:
        if a.cmd == "export-map":
            res: Any = {"ref": export_map(lib, a.ref, a.out)}
        elif a.cmd == "export-scenario":
            res = export_scenario(lib, a.scenario, a.out)
        else:
            res = import_bundle(lib, a.src, blind=a.blind)
    except PortableError as e:
        print(json.dumps({"ok": False, "problems": [p.model_dump() for p in e.problems]}, ensure_ascii=False), file=sys.stdout)
        return 2
    print(json.dumps({"ok": True, **res}, ensure_ascii=False), file=sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
