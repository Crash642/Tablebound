"""Prepared maps (ADR-0012 level 2): versioned drafts with a unique current name.

Editing a map creates a new version; a campaign scene names map_id + map_version, and a publication
pins a snapshot, so earlier campaign versions never see later map edits.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.game.catalog import normalize_name
from app.game.world import MapDef
from app.store.db import CampaignRow, MapRow, Store, utcnow
from app.store.errors import Conflict, Invalid, NotFound
from app.store.refs import def_refs, map_refs


def validate_map(data: Any) -> dict:
    if not isinstance(data, dict):
        raise Invalid("invalid_map", "Карта должна быть объектом")
    try:
        return json.loads(MapDef.model_validate(data).model_dump_json())
    except ValidationError as e:
        err = e.errors()[0]
        loc = ".".join(str(x) for x in err.get("loc", ()))
        raise Invalid("invalid_map", f"{loc}: {err.get('msg', 'invalid')}".strip(": "), field=loc) from None


def _summary(r: MapRow) -> dict:
    d = json.loads(r.data_json)
    g = d.get("grid") or {}
    return {"id": r.id, "version": r.version, "name": r.name, "created_at": r.created_at,
            "grid": {"cols": g.get("cols"), "rows": g.get("rows")} if g else None, "image": d.get("image"),
            "tags": d.get("tags", []), "setting": d.get("setting"),
            # D4 v3 catalogue tile: description, object count, free cells, story points
            "description": d.get("description", ""), "objects": len(d.get("objects") or []),
            "free_cells": sum(row.count(".") for row in d.get("blocked") or []) if g else None,
            "story_points": len(d.get("story_points") or [])}


def map_row(data: dict, version: int) -> MapRow:
    data = dict(data, version=version)
    return MapRow(id=data["id"], version=version, name=data["name"].strip(), norm_name=normalize_name(data["name"]),
                  data_json=json.dumps(data, ensure_ascii=False, sort_keys=True), created_at=utcnow(), superseded=0)


class Maps:
    def __init__(self, store: Store) -> None:
        self.store = store

    def _current(self, db: Session, map_id: str) -> MapRow | None:
        return db.scalar(select(MapRow).where(MapRow.id == map_id, MapRow.superseded == 0))

    def name_conflict(self, db: Session, name: str, except_id: str | None = None) -> Conflict | None:
        row = db.scalar(select(MapRow).where(MapRow.norm_name == normalize_name(name), MapRow.superseded == 0))
        if row is not None and row.id != except_id:
            return Conflict("name_taken", f"Карта с названием «{row.name}» уже есть ({row.id})", name=name,
                            existing={"id": row.id, "name": row.name, "version": row.version})
        return None

    def _commit(self, db: Session, row: MapRow) -> None:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise (self.name_conflict(db, row.name, except_id=row.id)
                   or Conflict("id_exists", f"Идентификатор карты {row.id} уже занят", id=row.id)) from None

    def _full(self, db: Session, r: MapRow) -> dict:
        from app.store.db import DefinitionRow

        data = json.loads(r.data_json)
        known = {x for x in db.scalars(select(DefinitionRow.id).where(DefinitionRow.superseded == 0))}
        missing = sorted({o.get("ref") for o in data.get("objects", []) if o.get("ref") not in known})
        return _summary(r) | {"superseded": bool(r.superseded), "map": data, "missing_refs": missing}

    def list(self, q: str | None = None) -> list[dict]:
        needle = normalize_name(q) if q and q.strip() else None
        with self.store.sm() as db:
            return [_summary(r) for r in db.scalars(select(MapRow).where(MapRow.superseded == 0)
                                                     .order_by(MapRow.norm_name))
                    if not needle or needle in r.norm_name]

    def get(self, map_id: str, version: int | None = None) -> dict:
        with self.store.sm() as db:
            r = db.get(MapRow, (map_id, version)) if version else self._current(db, map_id)
            if r is None:
                raise NotFound("map_not_found", "Карта не найдена", id=map_id)
            return self._full(db, r)

    def versions(self, map_id: str) -> list[dict]:
        with self.store.sm() as db:
            rows = db.scalars(select(MapRow).where(MapRow.id == map_id).order_by(MapRow.version)).all()
            if not rows:
                raise NotFound("map_not_found", "Карта не найдена", id=map_id)
            return [_summary(r) | {"superseded": bool(r.superseded)} for r in rows]

    def create(self, data: Any) -> dict:
        data = validate_map(data)
        with self.store.lock, self.store.sm() as db:
            if db.scalar(select(MapRow.id).where(MapRow.id == data["id"]).limit(1)):
                raise Conflict("id_exists", f"Идентификатор карты {data['id']} уже занят", id=data["id"])
            c = self.name_conflict(db, data["name"])
            if c:
                raise c
            row = map_row(data, data.get("version", 1))
            db.add(row)
            self._commit(db, row)
            return self._full(db, row)

    def update(self, map_id: str, data: Any, expected_version: int | None = None) -> dict:
        data = validate_map(data)
        if data["id"] != map_id:
            raise Invalid("id_immutable", "Идентификатор карты менять нельзя", id=map_id)
        with self.store.lock, self.store.sm() as db:
            cur = self._current(db, map_id)
            if cur is None:
                raise NotFound("map_not_found", "Карта не найдена", id=map_id)
            if expected_version is not None and expected_version != cur.version:
                raise Conflict("stale_version", "Карта уже изменена", id=map_id, current_version=cur.version)
            c = self.name_conflict(db, data["name"], except_id=map_id)
            if c:
                raise c
            cur.superseded = 1
            db.flush()
            row = map_row(data, cur.version + 1)
            db.add(row)
            self._commit(db, row)
            return self._full(db, row)

    def rename(self, map_id: str, name: str, expected_version: int | None = None) -> dict:
        cur = self.get(map_id)
        return self.update(map_id, dict(cur["map"], name=name),
                           expected_version if expected_version is not None else cur["version"])

    def where_used(self, map_id: str, db: Session | None = None) -> dict:
        def run(d: Session) -> dict:
            camps = [{"id": r.id, "name": r.name, "versions": sorted(v for m, v in map_refs(json.loads(r.data_json))
                                                                     if m == map_id)}
                     for r in d.scalars(select(CampaignRow))
                     if any(m == map_id for m, _ in map_refs(json.loads(r.data_json)))]
            return {"id": map_id, "campaigns": camps, "in_use": bool(camps)}
        if db is not None:
            return run(db)
        with self.store.sm() as d:
            return run(d)

    def delete(self, map_id: str) -> None:
        with self.store.lock, self.store.sm() as db:
            if self._current(db, map_id) is None:
                raise NotFound("map_not_found", "Карта не найдена", id=map_id)
            used = self.where_used(map_id, db)
            if used["in_use"]:
                raise Conflict("in_use", "Карта используется в кампании — сначала уберите сцены", id=map_id,
                               used_by=used)
            for r in db.scalars(select(MapRow).where(MapRow.id == map_id)).all():
                db.delete(r)
            db.commit()

    def snapshot(self, db: Session, map_id: str, version: int) -> dict | None:
        r = db.get(MapRow, (map_id, version))
        return json.loads(r.data_json) if r else None

    def def_refs_of(self, data: dict, known: set[str]) -> set[str]:
        return def_refs(data, known)
