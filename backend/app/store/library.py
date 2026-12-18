"""Library definitions service (ADR-0012 level 1) on the format-2 store.

- Every definition is validated by the typed contract (app.game.catalog.Definition) before it is stored.
- Names are unique among CURRENT definitions by normalize_name (NFKC, casefold, whitespace, dashes, ё→е).
  The check runs inside the writing transaction and the partial UNIQUE index is the final authority:
  an IntegrityError becomes a Conflict naming the existing entry. Nothing is ever silently overwritten.
- update / rename = a new version row; the previous one is marked superseded in the same transaction.
  References are by id, so a rename never breaks a link; published campaign versions keep their own
  pinned snapshots and never change.
- delete is refused while the definition is referenced by another definition, a map or a campaign draft.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Iterable

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.game.catalog import DEF_ID, KINDS, Catalog, Definition, normalize_name
from app.store import naming
from app.store.db import CampaignRow, DefinitionRow, MapRow, Store, utcnow
from app.store.errors import Conflict, Invalid, NotFound
from app.store.refs import def_refs

DEFINITION = TypeAdapter(Definition)
CORE_DIR = Path(__file__).resolve().parents[2] / "content" / "library" / "core"
MAX_BATCH = 5000
_DEF_ID_RE = re.compile(DEF_ID)


def _subtype(d: dict) -> str | None:
    for k in ("subtype", "category", "slot", "purpose", "role", "polarity"):
        v = d.get(k)
        if isinstance(v, str):
            return v
    eff = d.get("effect")
    if isinstance(eff, dict) and isinstance(eff.get("polarity"), str):
        return eff["polarity"]
    return None


def validate_definition(data: Any, where: str = "definition") -> dict:
    """Typed validation; returns canonical JSON (defaults filled). Raises Invalid with the first problem."""
    if not isinstance(data, dict):
        raise Invalid("invalid_definition", "Определение должно быть объектом", where=where)
    try:
        model = DEFINITION.validate_python(data)
    except ValidationError as e:
        err = e.errors()[0]
        loc = ".".join(str(x) for x in err.get("loc", ()))
        raise Invalid("invalid_definition", f"{loc}: {err.get('msg', 'invalid')}".strip(": "),
                      where=where, field=loc) from None
    return json.loads(model.model_dump_json())


def summary(row: DefinitionRow) -> dict:
    d = json.loads(row.data_json)
    return {"id": row.id, "version": row.version, "kind": row.kind, "subtype": row.subtype, "name": row.name,
            "status": row.status, "origin": row.origin, "setting": row.setting, "tags": d.get("tags", []),
            "sets": d.get("sets", []), "icon": (d.get("media") or {}).get("icon"), "created_at": row.created_at,
            "hint": (d.get("flavor") or d.get("description") or "")[:160]}


def full(row: DefinitionRow) -> dict:
    return summary(row) | {"superseded": bool(row.superseded), "definition": json.loads(row.data_json)}


def _row(data: dict, version: int, created_at: str | None = None) -> DefinitionRow:
    data = dict(data, version=version)
    return DefinitionRow(id=data["id"], version=version, kind=data["kind"], subtype=_subtype(data),
                         name=data["name"].strip(), norm_name=normalize_name(data["name"]),
                         status=data.get("status", "supported"), origin=data.get("origin", "manual"),
                         setting=data.get("setting", "fantasy"),
                         data_json=json.dumps(data, ensure_ascii=False, sort_keys=True),
                         created_at=created_at or utcnow(), superseded=0)


class Library:
    def __init__(self, store: Store) -> None:
        self.store = store

    # ------------------------------------------------------------------ reads
    def _current(self, db: Session, def_id: str) -> DefinitionRow | None:
        return db.scalar(select(DefinitionRow).where(DefinitionRow.id == def_id, DefinitionRow.superseded == 0))

    def _by_name(self, db: Session, name: str) -> DefinitionRow | None:
        return db.scalar(select(DefinitionRow).where(DefinitionRow.norm_name == normalize_name(name),
                                                     DefinitionRow.superseded == 0))

    def get(self, def_id: str, version: int | None = None) -> dict:
        with self.store.sm() as db:
            row = db.get(DefinitionRow, (def_id, version)) if version else self._current(db, def_id)
            if row is None:
                raise NotFound("definition_not_found", "Определение не найдено", id=def_id)
            return full(row)

    def versions(self, def_id: str) -> list[dict]:
        with self.store.sm() as db:
            rows = db.scalars(select(DefinitionRow).where(DefinitionRow.id == def_id)
                              .order_by(DefinitionRow.version)).all()
            if not rows:
                raise NotFound("definition_not_found", "Определение не найдено", id=def_id)
            return [summary(r) | {"superseded": bool(r.superseded)} for r in rows]

    def name_taken(self, name: str, except_id: str | None = None) -> dict | None:
        with self.store.sm() as db:
            row = self._by_name(db, name)
            return summary(row) if row is not None and row.id != except_id else None

    def search(self, *, kind: str | None = None, subtype: str | None = None, status: str | None = None,
               tags: Iterable[str] = (), sets: Iterable[str] = (), setting: str | None = None,
               q: str | None = None, origin: str | None = None, limit: int = 200, offset: int = 0,
               sort: str = "name") -> dict:
        """Filtered current definitions: {total, offset, limit, items}. D12: ``total`` counts the whole filtered
        catalogue (pages via offset/limit); the order is stable — name (normalized, then id), kind (kind, subtype,
        name, id) or recent (newest first, then id)."""
        st = select(DefinitionRow).where(DefinitionRow.superseded == 0)
        if kind:                                     # one kind, or a comma list for a catalogue category
            kinds = [k for k in kind.split(",") if k]
            st = st.where(DefinitionRow.kind.in_(kinds)) if len(kinds) > 1 else st.where(DefinitionRow.kind == kinds[0])
        if subtype:
            st = st.where(DefinitionRow.subtype == subtype)
        if status:
            st = st.where(DefinitionRow.status == status)
        if setting:
            st = st.where(DefinitionRow.setting == setting)
        if origin:
            st = st.where(DefinitionRow.origin == origin)
        tags, sets = set(tags), set(sets)
        needle = normalize_name(q) if q and q.strip() else None
        out = []
        with self.store.sm() as db:
            order = {"kind": (DefinitionRow.kind, DefinitionRow.subtype, DefinitionRow.norm_name, DefinitionRow.id),
                     "recent": (DefinitionRow.created_at.desc(), DefinitionRow.id)}.get(
                sort, (DefinitionRow.norm_name, DefinitionRow.id))
            for row in db.scalars(st.order_by(*order)):
                if needle and needle not in row.norm_name:
                    continue
                s = summary(row)
                if tags and not tags <= set(s["tags"]):
                    continue
                if sets and not sets & set(s["sets"]):
                    continue
                out.append(s)
        lim = max(0, min(limit, 1000))
        off = max(0, offset)
        return {"total": len(out), "offset": off, "limit": lim, "items": out[off:off + lim]}

    def tree(self) -> dict:
        """D12: the catalogue as kind → subtype with counts over every current definition (not one page), and how
        many are not usable in a working scenario yet (research_candidate / needs_mechanic / invalid)."""
        kinds: dict[str, dict] = {}
        total = 0
        with self.store.sm() as db:
            for kind, subtype, status in db.execute(select(DefinitionRow.kind, DefinitionRow.subtype, DefinitionRow.status)
                                                    .where(DefinitionRow.superseded == 0)):
                total += 1
                k = kinds.setdefault(kind, {"kind": kind, "count": 0, "unsupported": 0, "subtypes": {}})
                k["count"] += 1
                if status != "supported":
                    k["unsupported"] += 1
                if subtype:
                    k["subtypes"][subtype] = k["subtypes"].get(subtype, 0) + 1
        return {"total": total, "kinds": [
            {**k, "subtypes": [{"subtype": s, "count": n} for s, n in sorted(k["subtypes"].items())]}
            for _, k in sorted(kinds.items())]}

    def all_current(self, db: Session | None = None) -> dict[str, dict]:
        def run(d: Session) -> dict[str, dict]:
            return {r.id: json.loads(r.data_json)
                    for r in d.scalars(select(DefinitionRow).where(DefinitionRow.superseded == 0))}
        if db is not None:
            return run(db)
        with self.store.sm() as d:
            return run(d)

    def catalog(self, ids: Iterable[str] | None = None) -> Catalog:
        defs = self.all_current()
        if ids is not None:
            want = set(ids)
            defs = {k: v for k, v in defs.items() if k in want}
        return Catalog.model_validate({"defs": defs})

    # ------------------------------------------------------------------ uniqueness helpers
    def _name_conflict(self, db: Session, name: str, except_id: str | None = None) -> Conflict | None:
        row = self._by_name(db, name)
        if row is not None and row.id != except_id:
            return Conflict("name_taken", f"Название «{name}» уже занято: «{row.name}» ({row.kind}, {row.id})",
                            name=name, existing={"id": row.id, "name": row.name, "kind": row.kind,
                                                 "version": row.version})
        return None

    def _translate(self, db: Session, rows: list[DefinitionRow]) -> Conflict:
        """IntegrityError after rollback: find which entry already holds a name or an id."""
        for r in rows:
            c = self._name_conflict(db, r.name, except_id=r.id)
            if c is not None:
                return c
            cur = self._current(db, r.id)
            if cur is not None:
                return Conflict("id_exists", f"Идентификатор {r.id} уже занят: «{cur.name}»", id=r.id,
                                existing={"id": cur.id, "name": cur.name, "kind": cur.kind, "version": cur.version})
        return Conflict("name_taken", "Название или идентификатор уже заняты")

    def _commit(self, db: Session, rows: list[DefinitionRow]) -> None:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise self._translate(db, rows) from None

    # ------------------------------------------------------------------ writes
    def create(self, data: Any) -> dict:
        data = validate_definition(data)
        with self.store.lock, self.store.sm() as db:
            if self._current(db, data["id"]) is not None or db.scalar(
                    select(DefinitionRow.id).where(DefinitionRow.id == data["id"]).limit(1)):
                cur = self._current(db, data["id"])
                raise Conflict("id_exists", f"Идентификатор {data['id']} уже занят", id=data["id"],
                               existing={"id": data["id"], "name": cur.name if cur else None})
            c = self._name_conflict(db, data["name"])
            if c:
                raise c
            row = _row(data, data.get("version", 1))
            db.add(row)
            self._commit(db, [row])
            return full(row)

    def _new_version(self, db: Session, cur: DefinitionRow, data: dict) -> DefinitionRow:
        cur.superseded = 1
        db.flush()   # free the current-name slot before the new row takes it (partial unique index)
        row = _row(data, cur.version + 1)
        db.add(row)
        return row

    def update(self, def_id: str, data: Any, expected_version: int | None = None) -> dict:
        data = validate_definition(data)
        if data["id"] != def_id:
            raise Invalid("id_immutable", "Идентификатор определения менять нельзя", id=def_id)
        with self.store.lock, self.store.sm() as db:
            cur = self._current(db, def_id)
            if cur is None:
                raise NotFound("definition_not_found", "Определение не найдено", id=def_id)
            if expected_version is not None and expected_version != cur.version:
                raise Conflict("stale_version", "Определение уже изменено", id=def_id, current_version=cur.version)
            if cur.kind != data["kind"]:
                raise Invalid("kind_immutable", "Тип определения менять нельзя; создайте новое", id=def_id)
            c = self._name_conflict(db, data["name"], except_id=def_id)
            if c:
                raise c
            row = self._new_version(db, cur, data)
            self._commit(db, [row])
            return full(row)

    def rename(self, def_id: str, name: str, expected_version: int | None = None) -> dict:
        cur = self.get(def_id)
        data = dict(cur["definition"], name=name)
        return self.update(def_id, data, expected_version if expected_version is not None else cur["version"])

    def suggest_name(self, kind: str, subtype: str | None = None, role: str | None = None,
                     prop: str | None = None, base: str | None = None) -> str | None:
        if kind not in KINDS:
            raise Invalid("unknown_kind", "Неизвестный тип", kind=kind)
        b = base.strip() if base and base.strip() else naming.base_name(kind, subtype, role, prop)
        return naming.suggest(b, lambda n: self.name_taken(n) is not None)

    def _new_id(self, db: Session, base: str) -> str:
        stem = base[:80]
        while True:
            cand = f"{stem}.c{uuid.uuid4().hex[:6]}"
            if _DEF_ID_RE.match(cand) and db.scalar(select(DefinitionRow.id).where(DefinitionRow.id == cand)) is None:
                return cand

    def clone(self, def_id: str, name: str | None = None, new_id: str | None = None) -> dict:
        src = self.get(def_id)["definition"]
        if name is None:
            name = naming.suggest(src["name"], lambda n: self.name_taken(n) is not None)
            if name is None:
                raise Conflict("no_free_name", "Не удалось подобрать свободное название — введите его вручную")
        with self.store.lock, self.store.sm() as db:
            nid = new_id or self._new_id(db, def_id)
        data = dict(src, id=nid, name=name, version=1, origin="manual")
        return self.create(data)

    def where_used(self, def_id: str, db: Session | None = None) -> dict:
        def run(d: Session) -> dict:
            known = {def_id}
            defs = [{"id": r.id, "name": r.name, "kind": r.kind}
                    for r in d.scalars(select(DefinitionRow).where(DefinitionRow.superseded == 0))
                    if r.id != def_id and def_refs(json.loads(r.data_json), known, r.id)]
            maps = [{"id": r.id, "name": r.name, "version": r.version}
                    for r in d.scalars(select(MapRow).where(MapRow.superseded == 0))
                    if def_refs(json.loads(r.data_json), known)]
            camps = [{"id": r.id, "name": r.name}
                     for r in d.scalars(select(CampaignRow)) if def_refs(json.loads(r.data_json), known)]
            return {"id": def_id, "definitions": defs, "maps": maps, "campaigns": camps,
                    "in_use": bool(defs or maps or camps)}
        if db is not None:
            return run(db)
        with self.store.sm() as d:
            return run(d)

    def delete(self, def_id: str) -> None:
        with self.store.lock, self.store.sm() as db:
            if self._current(db, def_id) is None:
                raise NotFound("definition_not_found", "Определение не найдено", id=def_id)
            used = self.where_used(def_id, db)
            if used["in_use"]:
                raise Conflict("in_use", "Определение используется — сначала уберите ссылки", id=def_id, used_by=used)
            for row in db.scalars(select(DefinitionRow).where(DefinitionRow.id == def_id)).all():
                db.delete(row)   # published versions keep their own pinned snapshots
            db.commit()

    # ------------------------------------------------------------------ batch
    def plan_batch(self, db: Session, items: list[dict], *, skip_existing_ids: bool = False
                   ) -> tuple[list[dict], list[dict], list[dict]]:
        """(accepted, conflicts, skipped) for already validated items; nothing is written.
        Two queries load the existing ids and current names; the unique indexes still decide at commit."""
        accepted, conflicts, skipped = [], [], []
        all_ids = set(db.scalars(select(DefinitionRow.id).distinct()))
        current = {r.norm_name: r for r in db.scalars(select(DefinitionRow).where(DefinitionRow.superseded == 0))}
        cur_by_id = {r.id: r for r in current.values()}
        seen_names: dict[str, str] = {}
        seen_ids: set[str] = set()
        for d in items:
            n = normalize_name(d["name"])
            if d["id"] in seen_ids:
                conflicts.append({"id": d["id"], "name": d["name"], "code": "duplicate_id_in_batch"})
                continue
            if n in seen_names:
                conflicts.append({"id": d["id"], "name": d["name"], "code": "duplicate_name_in_batch",
                                  "existing": {"id": seen_names[n]}})
                continue
            if d["id"] in all_ids:
                if skip_existing_ids:
                    skipped.append({"id": d["id"], "code": "id_exists"})
                    continue
                cur = cur_by_id.get(d["id"])
                conflicts.append({"id": d["id"], "name": d["name"], "code": "id_exists",
                                  "existing": {"id": d["id"], "name": cur.name if cur else None}})
                continue
            row = current.get(n)
            if row is not None:
                conflicts.append({"id": d["id"], "name": d["name"], "code": "name_taken",
                                  "existing": {"id": row.id, "name": row.name, "kind": row.kind}})
                continue
            seen_ids.add(d["id"])
            seen_names[n] = d["id"]
            accepted.append(d)
        return accepted, conflicts, skipped

    def batch_import(self, items: list[Any], *, dry_run: bool = False) -> dict:
        """All-or-nothing: any invalid item or conflict refuses the whole batch (nothing written)."""
        if not isinstance(items, list) or len(items) > MAX_BATCH:
            raise Invalid("batch_too_large", f"Пакет должен быть списком не длиннее {MAX_BATCH}")
        valid = [validate_definition(d, where=f"[{i}]") for i, d in enumerate(items)]
        with self.store.lock, self.store.sm() as db:
            accepted, conflicts, _ = self.plan_batch(db, valid)
            if conflicts:
                raise Conflict("batch_conflicts", f"Конфликтов: {len(conflicts)}; ничего не импортировано",
                               conflicts=conflicts)
            if dry_run:
                return {"imported": 0, "would_import": len(accepted), "ids": [d["id"] for d in accepted]}
            rows = [_row(d, d.get("version", 1)) for d in accepted]
            db.add_all(rows)
            self._commit(db, rows)
            return {"imported": len(rows), "ids": [r.id for r in rows]}

    # ------------------------------------------------------------------ core seed
    def seed_core(self, core_dir: Path | None = None, *, import_ids: set[str] | None = None,
                  managed: dict[str, int] | None = None) -> dict:
        """Import the original corpus (content/library/core/*.json) — entries missing from the store only.

        Works when the folder is absent or partial: unreadable files and invalid entries are reported and
        skipped; an entry whose name collides with a different existing entry is reported, never overwritten.

        import_ids (content upgrade of an existing store): only these missing ids are imported — an entry the
        owner deleted is not brought back. managed: the store version each built-in entry was last written at
        (default 1, the seeded version); only an entry still at that version is upgraded, never an owner's edit.
        """
        from app.game.builtin_campaigns import core_files

        present = (core_dir or CORE_DIR).is_dir()
        report: dict[str, Any] = {"dir_present": present, "files": 0, "imported": 0,
                                  "skipped": [], "invalid": [], "conflicts": []}
        if not present:
            return report
        valid: list[dict] = []
        # the product core; the regression suite also reads its legacy fixture library (EXTRA_CORE_DIRS)
        for path in core_files(core_dir or CORE_DIR, extras=core_dir is None):
            report["files"] += 1
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                report["invalid"].append({"file": path.name, "error": type(e).__name__})
                continue
            entries = raw.get("definitions", raw.get("items")) if isinstance(raw, dict) and "kind" not in raw else raw
            if isinstance(entries, dict):
                entries = [entries]
            if not isinstance(entries, list):
                report["invalid"].append({"file": path.name, "error": "no definitions list"})
                continue
            for i, e in enumerate(entries):
                try:
                    valid.append(validate_definition(e, where=f"{path.name}[{i}]"))
                except Invalid as err:
                    report["invalid"].append({"file": path.name, "index": i, "error": err.message})
        by_id = {d["id"]: d for d in valid}
        with self.store.lock, self.store.sm() as db:
            accepted, conflicts, skipped = self.plan_batch(db, valid, skip_existing_ids=True)
            if import_ids is not None:
                accepted = [d for d in accepted if d["id"] in import_ids]
            rows = [_row(d, d.get("version", 1)) for d in accepted]
            db.add_all(rows)
            # a corrected built-in definition (higher corpus version, e.g. D13 stat fixes) becomes the new current
            # version of an untouched built-in entry (still the seeded version 1: an owner's edit makes version 2+,
            # which is never overwritten); older versions stay for the campaign versions pinning them
            upgraded = []
            for sk in skipped:
                d = by_id.get(sk["id"])
                cur = self._current(db, sk["id"]) if d else None
                if (d is not None and cur is not None and cur.origin in ("builtin", "procedural")
                        and cur.version == (managed or {}).get(sk["id"], 1)
                        and int(d.get("version", 1)) > cur.version):
                    cur.superseded = 1
                    db.flush()
                    row = _row(d, int(d["version"]))
                    db.add(row)
                    rows.append(row)
                    upgraded.append(sk["id"])
            self._commit(db, rows)
        report.update(imported=len(rows) - len(upgraded), upgraded=upgraded, conflicts=conflicts, skipped=skipped)
        return report
