"""Scenario document -> executable G1 scenario + content lock (N2/N4/N5, night slice).

The authoring document (`tb.scenario@1`) is what drafts, the generator and the AI produce. It
names library things only by ref and nodes only by template instance (or a raw G1 node), and it
is compiled by ONE function for every source, so an AI or generator gets no shortcut:

    {"format": "tb.scenario@1", "title": "...", "intro": "...",
     "context": "fantasy.kingdom.village", "allow": ["<pack>:<asset>", ...],
     "heroes": ["<pack>:hero.x", "<pack>:hero.y"],          # exactly two hero entities
     "items": ["<pack>:item.key", ...],                     # further item entities used by nodes
     "maps": [{"id": "square", "asset": "<pack>:map.square", "regions": {...}, "spawn": {...},
               "tokens": {...}, "reveal": [...]}],
     "start": "<node id>",
     "nodes": [{"template": "talk@1", "id": "...", "params": {...}} | {"raw": {<G1 node>}}]}

Inside nodes items and heroes are referred to by their LOCAL key (entities.local_key: the part
after ':' with dots -> '_', e.g. `item_key_iron`). Compilation checks, in order: document shape,
refs (format, existence, category, context or per-ref allow), entity kinds, template params,
then the full G1 validation (links, maps, conditions) with the pinned versions active. Every
problem has a path. Nothing is executed during compilation.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.adventure.scenario import CURRENT_LOCK, ScenarioError, parse_scenario
from app.content.entities import CharacterEntity, ItemEntity, compile_hero, compile_item, installed_entities, local_key
from app.content.templates import expand
from app.domain.state import ID, ContentLock
from app.library.manifest import CONTEXT, Problem
from app.library.registry import context_fits

FORMAT = "tb.scenario@1"


class CompileError(Exception):
    def __init__(self, problems: list[Problem]):
        super().__init__("; ".join(f"{p.path}: {p.message}" for p in problems[:5]))
        self.problems = problems


class _D(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class DocMap(_D):
    id: str = Field(pattern=ID)
    asset: str | None = Field(None, max_length=140)
    image: str | None = Field(None, max_length=40)  # built-in demo key (legacy maps)
    name: str | None = Field(None, max_length=80)
    regions: dict[str, tuple[int, int, int, int]] = Field(default_factory=dict)
    spawn: dict[str, tuple[float, float]] = Field(default_factory=dict)  # hero local key -> cell
    tokens: dict[str, dict[str, Any]] = Field(default_factory=dict)
    reveal: list[str] = Field(default_factory=list)


class Doc(_D):
    format: str
    title: str = Field(min_length=1, max_length=80)
    intro: str = Field(min_length=1, max_length=2000)
    context: str = Field(pattern=CONTEXT)
    allow: list[str] = Field(default_factory=list, max_length=50)
    heroes: list[str] = Field(default_factory=list, max_length=2)
    items: list[str] = Field(default_factory=list, max_length=60)
    maps: list[DocMap] = Field(default_factory=list, max_length=20)
    start: str | None = Field(None, max_length=64)
    nodes: list[dict[str, Any]] = Field(default_factory=list, max_length=300)


def _scenario_problems(msg: str) -> list[Problem]:
    body = msg.removeprefix("Сценарий не загружен: ")
    out = []
    for part in (x for chunk in body.split(" | ") for x in chunk.split("; ")):
        part = part.strip()
        if not part:
            continue
        path, _, text = part.partition(": ")
        out.append(Problem(path=path if text else "(scenario)", code="scenario", message=text or part))
    return out or [Problem(path="(scenario)", code="scenario", message=msg)]


def compile_document(lib, raw: Any, scenario_id: str, source: str, db=None) -> tuple[dict[str, Any], ContentLock]:
    """Returns (G1 scenario JSON dict, content lock). Raises CompileError with every problem found."""
    try:
        doc = Doc.model_validate(raw)
    except ValidationError as e:
        raise CompileError([Problem(path=".".join(str(x) for x in err["loc"]) or "(root)", code="schema",
                                    message=str(err["msg"])) for err in e.errors()[:20]]) from None
    probs: list[Problem] = []
    if doc.format != FORMAT:
        probs.append(Problem(path="format", code="unsupported_format", message=f"ожидается {FORMAT}"))
    allow = tuple(doc.allow)
    ents = installed_entities(lib, db)

    def entity(ref: str, path: str, kind: type) -> Any:
        hit = ents.get(ref)
        if hit is None:
            probs.append(Problem(path=path, code="unknown_entity", message=f"{ref} не найден в установленных пакетах"))
            return None
        e, _ver, ctxs = hit
        if not isinstance(e, kind):
            probs.append(Problem(path=path, code="wrong_kind", message=f"{ref} — не {kind.__name__}"))
            return None
        if not (context_fits(ctxs, doc.context) or ref in allow):
            probs.append(Problem(path=path, code="out_of_context",
                                 message=f"{ref} не относится к контексту {doc.context}; добавьте его явно в allow"))
            return None
        return e

    if len(doc.heroes) != 2:
        probs.append(Problem(path="heroes", code="heroes_count", message="нужно ровно два героя"))
    heroes, items = [], {}
    for i, ref in enumerate(doc.heroes):
        h = entity(ref, f"heroes[{i}]", CharacterEntity)
        if h is None:
            continue
        if h.role != "hero" or h.stats is None or h.hp is None:
            probs.append(Problem(path=f"heroes[{i}]", code="not_a_hero", message=f"{ref} нельзя сделать героем"))
            continue
        heroes.append((ref, h))
        for it in h.items:
            if it not in doc.items:
                e = entity(it, f"heroes[{i}].items", ItemEntity)
                if e is not None:
                    items[it] = e
    for i, ref in enumerate(doc.items):
        e = entity(ref, f"items[{i}]", ItemEntity)
        if e is not None:
            items[ref] = e
    map_refs = []
    for i, m in enumerate(doc.maps):
        if (m.asset is None) == (m.image is None):
            probs.append(Problem(path=f"maps[{i}]", code="schema", message="укажите ровно одно: asset или image"))
            continue
        if m.asset is not None:
            pr = lib.check_ref(m.asset, category="map", context=doc.context, allow=allow, path=f"maps[{i}].asset", db=db)
            if pr:
                probs.append(pr)
            else:
                map_refs.append(m.asset)
    nodes = []
    for i, n in enumerate(doc.nodes):
        if isinstance(n, dict) and set(n) == {"raw"}:
            nodes.append(n["raw"])  # still validated by the G1 parser below
            continue
        node, pr = expand(n, f"nodes[{i}]")
        probs += pr
        if node is not None:
            nodes.append(node)
    if probs:
        raise CompileError(probs)
    hero_keys = {local_key(r) for r, _ in heroes}
    maps_json = []
    for i, m in enumerate(doc.maps):
        for hk in m.spawn:
            if hk not in hero_keys:
                probs.append(Problem(path=f"maps[{i}].spawn.{hk}", code="unknown_hero", message="такого героя нет"))
        tokens = dict(m.tokens)
        for (ref, h) in heroes:
            k = local_key(ref)
            if k in m.spawn:
                x, y = m.spawn[k]
                tokens[k] = {"label": (h.title if isinstance(h.title, str) else h.title.get("ru", h.id))[:40],
                             "x": x, "y": y, "color": "#3b82f6" if k == local_key(heroes[0][0]) else "#22c55e"}
        mj: dict[str, Any] = {"id": m.id, "name": m.name or m.id, "regions": m.regions, "tokens": tokens,
                              "reveal": m.reveal}
        mj["asset" if m.asset else "image"] = m.asset or m.image
        maps_json.append(mj)
    if probs:
        raise CompileError(probs)
    spawned = {k for m in doc.maps for k in m.spawn}
    scn = {"id": scenario_id, "title": doc.title, "intro": doc.intro,
           "heroes": [compile_hero(r, h, local_key(r) if local_key(r) in spawned else None) for r, h in heroes],
           "items": [compile_item(r, e) for r, e in sorted(items.items())],
           "maps": maps_json, "start": doc.start or (nodes[0]["id"] if nodes else ""), "nodes": nodes}
    try:
        lock = lib.make_lock(source, map_refs, allowed_maps=map_refs,
                             allowed_entities=[r for r, _ in heroes] + sorted(items), db=db)
    except KeyError as e:
        raise CompileError([Problem(path="maps", code="unknown_asset", message=f"{e.args[0]} не установлен")]) from None
    for r in [r for r, _ in heroes] + sorted(items):  # entity packs are pinned too (kept installed)
        lock.packs.setdefault(r.split(":", 1)[0], ents[r][1])
    token = CURRENT_LOCK.set(lock)
    try:
        parse_scenario(json.dumps(scn, ensure_ascii=False))
    except ScenarioError as e:
        raise CompileError(_scenario_problems(str(e))) from None
    finally:
        CURRENT_LOCK.reset(token)
    return scn, lock
