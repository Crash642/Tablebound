"""Typed, reusable game-entity DEFINITIONS shipped in pack manifests (`entities`, N2).

A definition is never runtime state: a scenario compiled from it gets its own copy (G1 ItemDef /
HeroDef), and play changes only the session snapshot. Ref of an entity = `<pack>:<entity id>`,
in the same namespace as media refs but kept in its own index (the manifest), never a file.

Supported kinds (executable in g1.v1): item (use = one of capabilities.ITEM_USES), character with
role hero (stats + hp). Roles npc/enemy are accepted as metadata only and cannot be compiled into
an executable scenario part.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.content.capabilities import ITEM_USES, compile_item_use
from app.library.manifest import ASSET_ID, CONTEXT, REF, LocText, Manifest, Problem, loc

MEDIA_SLOTS = {"icon": "item_icon", "token": "token", "portrait": "portrait", "illustration": "illustration"}


class _E(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Stats(_E):
    sila: int = Field(ge=0, le=3)
    lovk: int = Field(ge=0, le=3)
    razum: int = Field(ge=0, le=3)


class EntityBase(_E):
    id: str = Field(pattern=ASSET_ID)
    version: int = Field(1, ge=1, le=10000)
    title: LocText
    desc: LocText | None = None
    context: list[str] = Field(default_factory=list, max_length=8)
    tags: list[str] = Field(default_factory=list, max_length=40)
    media: dict[str, str] = Field(default_factory=dict)  # slot -> asset ref


class ItemEntity(EntityBase):
    kind: Literal["item"]
    use: dict[str, Any]  # validated against the capability catalog (not a free schema)


class CharacterEntity(EntityBase):
    kind: Literal["character"]
    role: Literal["hero", "npc", "enemy"]
    stats: Stats | None = None
    hp: int | None = Field(None, ge=1, le=30)
    hero_title: LocText | None = None
    items: list[str] = Field(default_factory=list, max_length=10)  # item entity refs


KINDS = {"item": ItemEntity, "character": CharacterEntity}


def parse_entity(raw: dict[str, Any], path: str) -> tuple[EntityBase | None, list[Problem]]:
    kind = raw.get("kind") if isinstance(raw, dict) else None
    cls = KINDS.get(kind)  # type: ignore[arg-type]
    if cls is None:
        return None, [Problem(path=f"{path}.kind", code="unsupported_entity", message=f"тип {kind!r} не поддерживается")]
    try:
        e = cls.model_validate(raw)
    except ValidationError as err:
        return None, [Problem(path=f"{path}.{'.'.join(str(x) for x in x_['loc'])}", code="schema",
                              message=str(x_["msg"])) for x_ in err.errors()[:10]]
    probs = []
    if isinstance(e, ItemEntity):
        op = e.use.get("op")
        model = ITEM_USES.get(op)  # type: ignore[arg-type]
        if model is None:
            probs.append(Problem(path=f"{path}.use.op", code="unsupported_mechanic",
                                 message=f"механика {op!r} не исполняется движком (есть: {', '.join(ITEM_USES)})"))
        else:
            try:
                model.model_validate(e.use)
            except ValidationError as err:
                probs += [Problem(path=f"{path}.use.{'.'.join(str(x) for x in x_['loc'])}", code="bad_params",
                                  message=str(x_["msg"])) for x_ in err.errors()[:5]]
    if isinstance(e, CharacterEntity) and e.role == "hero" and (e.stats is None or e.hp is None):
        probs.append(Problem(path=path, code="hero_incomplete", message="герою нужны stats и hp"))
    for c in e.context:
        if not re.match(CONTEXT, c):
            probs.append(Problem(path=f"{path}.context", code="bad_context", message="неверный контекст"))
    return e, probs


def validate_entities(lib, m: Manifest) -> list[Problem]:
    """All entity definitions of a manifest: schema, mechanics against the catalog, media refs by
    category and context (own pack or installed), item refs of characters."""
    probs: list[Problem] = []
    own_assets = {m.ref(a.id): a for a in m.assets}
    ids: set[str] = set()
    parsed: dict[str, EntityBase] = {}
    for i, raw in enumerate(m.entities):
        p = f"entities[{i}]"
        e, pr = parse_entity(raw, p)
        probs += pr
        if e is None:
            continue
        if e.id in ids or e.id in {a.id for a in m.assets}:
            probs.append(Problem(path=f"{p}.id", code="duplicate_id", message=f"повторяющийся id {e.id}"))
        ids.add(e.id)
        parsed[m.ref(e.id)] = e
        ctx = (e.context or m.contexts or [None])[0]
        for slot, ref in e.media.items():
            cat = MEDIA_SLOTS.get(slot)
            if cat is None:
                probs.append(Problem(path=f"{p}.media.{slot}", code="bad_slot", message="неизвестный слот медиа"))
                continue
            if isinstance(ref, str) and ref in own_assets:
                if own_assets[ref].category != cat:
                    probs.append(Problem(path=f"{p}.media.{slot}", code="wrong_category", message=f"нужен {cat}"))
                continue
            pr2 = lib.check_ref(ref, category=cat, context=ctx, path=f"{p}.media.{slot}")
            if pr2:
                probs.append(pr2)
    for i, raw in enumerate(m.entities):
        e = parsed.get(m.ref(raw.get("id", ""))) if isinstance(raw, dict) else None
        if isinstance(e, CharacterEntity):
            for j, it in enumerate(e.items):
                if not (REF.match(it) and isinstance(parsed.get(it), ItemEntity)):
                    probs.append(Problem(path=f"entities[{i}].items[{j}]", code="unknown_entity",
                                         message=f"предмет {it} не найден в пакете"))
    return probs


# --- lookups in installed packs -------------------------------------------------------------

def installed_entities(lib, db=None) -> dict[str, tuple[EntityBase, str, list[str]]]:
    """ref -> (definition, pack version, contexts) for the latest enabled version of every pack."""
    from app.library.manifest import parse_version
    from app.storage.db import PackRow
    from sqlalchemy import select
    own = db is None
    db = db or lib.sm()
    try:
        rows = db.scalars(select(PackRow).where(PackRow.enabled == 1)).all()
        latest: dict[str, PackRow] = {}
        for r in rows:
            if r.id not in latest or parse_version(r.version) > parse_version(latest[r.id].version):
                latest[r.id] = r
        out = {}
        for r in latest.values():
            raw = json.loads(r.manifest_json)
            for ent in raw.get("entities", []):
                e, pr = parse_entity(ent, "e")
                if e is not None and not pr:
                    out[f"{r.id}:{e.id}"] = (e, r.version, e.context or raw.get("contexts", []))
        return out
    finally:
        if own:
            db.close()


def local_key(ref: str) -> str:
    """Scenario-local id for an entity ref: `fantasy.village:item.potion` -> `item_potion`."""
    return re.sub(r"[^A-Za-z0-9_\-]", "_", ref.split(":", 1)[1])[:64]


def compile_item(ref: str, e: ItemEntity, lang: str = "ru") -> dict[str, Any]:
    use = ITEM_USES[e.use["op"]].model_validate(e.use)
    return {"id": local_key(ref), "name": (loc(e.title, lang) or e.id)[:40], "desc": (loc(e.desc, lang) or "")[:300],
            **compile_item_use(use)}


def compile_hero(ref: str, e: CharacterEntity, token: str | None, lang: str = "ru") -> dict[str, Any]:
    if e.role != "hero" or e.stats is None or e.hp is None:
        raise ValueError(f"{ref}: только герой может стать героем сценария")
    return {"id": local_key(ref), "name": (loc(e.title, lang) or e.id)[:40],
            "title": (loc(e.hero_title, lang) or "")[:40] or "Герой", **e.stats.model_dump(), "hp": e.hp,
            "items": [local_key(i) for i in e.items], "token": token}
