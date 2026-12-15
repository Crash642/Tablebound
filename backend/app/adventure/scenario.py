"""Scenario format (JSON) with full link validation (G1.2, ADR-0008).

A scenario with a broken reference does not load; the error names the path to the field,
e.g. ``nodes[gate].choices[force].success[1]: узел «gatee» не найден``.
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Callable, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator

from app.adventure.model import Stat
from app.domain.state import ID, Action

SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"
MAP_ACTIONS = ("fog.reveal_region", "fog.hide_region", "token.show", "token.hide", "scene.publish")
Text = Annotated[str, Field(min_length=1, max_length=2000)]
Key = Annotated[str, Field(pattern=ID)]


class ScenarioError(Exception):
    pass


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


# --- definitions ----------------------------------------------------------------------------

class HeroDef(_S):
    id: Key
    name: str = Field(max_length=40)
    title: str = Field(max_length=40)
    sila: int = Field(ge=0, le=3)
    lovk: int = Field(ge=0, le=3)
    razum: int = Field(ge=0, le=3)
    hp: int = Field(ge=1, le=30)
    items: list[Key] = Field(default_factory=list, max_length=10)
    token: Key | None = None  # token key that represents the hero on every map that has it

    def stat(self, s: Stat) -> int:
        return getattr(self, s)


class Bonus(_S):
    stat: Stat
    value: int = Field(ge=1, le=2)


class ItemDef(_S):
    id: Key
    name: str = Field(max_length=40)
    desc: str = Field(max_length=300)
    kind: Literal["gear", "consumable", "key"]
    bonus: Bonus | None = None
    heal: int | None = Field(None, ge=1, le=20)

    @model_validator(mode="after")
    def _shape(self):
        if (self.kind == "gear") != (self.bonus is not None):
            raise ValueError(f"item {self.id}: bonus only and always for gear")
        if (self.kind == "consumable") != (self.heal is not None):
            raise ValueError(f"item {self.id}: heal only and always for consumables")
        return self


class TokenDef(_S):
    label: str = Field(max_length=40)
    x: float = Field(ge=0, le=500)  # cells
    y: float = Field(ge=0, le=500)
    color: str = Field("#d94a4a", pattern=r"^#[0-9a-fA-F]{6}$")
    hidden: bool = False
    size: float = Field(25, ge=5, le=300)


class MapDef(_S):
    id: Key
    name: str = Field(max_length=80)
    image: str | None = None  # legacy: key of a built-in map (app.demo.DEMO_MAPS)
    asset: str | None = None  # A1.6: library ref "<pack>:<asset>" of category map (exactly one of the two)
    regions: dict[Key, tuple[int, int, int, int]] = Field(default_factory=dict)  # cells x0,y0,x1,y1 (end-exclusive)
    tokens: dict[Key, TokenDef] = Field(default_factory=dict)
    reveal: list[Key] = Field(default_factory=list)  # regions visible from the start


class Cond(_S):
    flag: Key | None = None
    equals: bool | int | str = True
    no_flag: Key | None = None
    item: Key | None = None
    no_item: Key | None = None

    @model_validator(mode="after")
    def _one(self):
        if sum(v is not None for v in (self.flag, self.no_flag, self.item, self.no_item)) != 1:
            raise ValueError("condition needs exactly one of flag / no_flag / item / no_item")
        return self


Target = Annotated[str, Field(pattern=r"^(actor|all|[A-Za-z0-9_\-]{1,64})$")]


class ETextE(_S):
    do: Literal["text"]
    text: Text


class EFlag(_S):
    do: Literal["flag"]
    name: Key
    value: bool | int | str = True


class EGive(_S):
    do: Literal["give"]
    item: Key
    to: Target = "actor"


class ETake(_S):
    do: Literal["take"]
    item: Key


class EHp(_S):
    do: Literal["damage", "heal"]
    amount: int = Field(ge=1, le=30)
    to: Target = "actor"


class EGoto(_S):
    do: Literal["goto"]
    node: Key


class EMap(_S):
    do: Literal["map"]
    action: Action


class EPlace(_S):
    do: Literal["place"]
    map: Key
    token: Key
    x: float = Field(ge=0, le=500)
    y: float = Field(ge=0, le=500)


Effect = Annotated[Union[ETextE, EFlag, EGive, ETake, EHp, EGoto, EMap, EPlace], Field(discriminator="do")]


class Check(_S):
    stat: Stat
    dc: int = Field(ge=5, le=13)


class Choice(_S):
    id: Key
    label: str = Field(min_length=1, max_length=120)
    kind: Literal["move", "inspect", "check", "talk", "item"]
    requires: list[Cond] = Field(default_factory=list, max_length=10)
    once: bool = False
    check: Check | None = None
    effects: list[Effect] = Field(default_factory=list, max_length=30)
    success: list[Effect] = Field(default_factory=list, max_length=30)
    failure: list[Effect] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _shape(self):
        if self.check is not None and (self.effects or not (self.success and self.failure)):
            raise ValueError(f"choice {self.id}: a check needs success and failure (and no plain effects)")
        if self.check is None and (self.success or self.failure or not self.effects):
            raise ValueError(f"choice {self.id}: without a check use effects only")
        return self

    def branches(self) -> list[tuple[str, list]]:
        if self.check is None:
            return [("effects", list(self.effects))]
        return [("success", list(self.success)), ("failure", list(self.failure))]


class Ending(_S):
    title: str = Field(max_length=80)
    kind: Literal["good", "bitter"]


class Node(_S):
    id: Key
    title: str = Field(max_length=80)
    text: Text
    map: Key | None = None  # published when the node is entered
    rest: bool = False  # checkpoint: full heal, defeat returns here
    on_enter: list[Effect] = Field(default_factory=list, max_length=30)  # first visit only
    choices: list[Choice] = Field(default_factory=list, max_length=20)
    ending: Ending | None = None


class Scenario(_S):
    id: Key
    title: str = Field(max_length=80)
    intro: Text
    heroes: list[HeroDef] = Field(min_length=2, max_length=2)
    items: list[ItemDef] = Field(default_factory=list, max_length=100)
    maps: list[MapDef] = Field(min_length=1, max_length=20)
    start: Key
    nodes: list[Node] = Field(min_length=2, max_length=300)

    _idx: dict = PrivateAttr(default_factory=dict)

    def _lookup(self, key: str, seq: list) -> dict:
        if key not in self._idx:
            self._idx[key] = {x.id: x for x in seq}
        return self._idx[key]

    @property
    def node(self) -> dict[str, Node]:
        return self._lookup("nodes", self.nodes)

    @property
    def item(self) -> dict[str, ItemDef]:
        return self._lookup("items", self.items)

    @property
    def hero(self) -> dict[str, HeroDef]:
        return self._lookup("heroes", self.heroes)

    @property
    def map(self) -> dict[str, MapDef]:
        return self._lookup("maps", self.maps)

    @model_validator(mode="after")
    def _links(self):
        errs: list[str] = []

        def uniq(kind: str, ids: list[str]) -> None:
            seen: set[str] = set()
            for i in ids:
                if i in seen:
                    errs.append(f"{kind}[{i}]: повторяющийся id")
                seen.add(i)

        uniq("nodes", [n.id for n in self.nodes])
        uniq("items", [i.id for i in self.items])
        uniq("heroes", [h.id for h in self.heroes])
        uniq("maps", [m.id for m in self.maps])
        nodes = {n.id: n for n in self.nodes}
        items = {i.id: i for i in self.items}
        heroes = {h.id: h for h in self.heroes}
        maps = {m.id: m for m in self.maps}

        for m in self.maps:
            img, why = map_geometry(m)
            if img is None:
                errs.append(f"maps[{m.id}].{'asset' if m.asset else 'image'}: {why}")
                continue
            for r, (x0, y0, x1, y1) in m.regions.items():
                if not (0 <= x0 < x1 and 0 <= y0 < y1 and x1 * img.cell <= img.w and y1 * img.cell <= img.h):
                    errs.append(f"maps[{m.id}].regions[{r}]: область вне карты или пустая")
            for t, d in m.tokens.items():
                if d.x * img.cell > img.w or d.y * img.cell > img.h:
                    errs.append(f"maps[{m.id}].tokens[{t}]: маркер вне карты")
            errs += [f"maps[{m.id}].reveal: область «{r}» не найдена" for r in m.reveal if r not in m.regions]

        for h in self.heroes:
            errs += [f"heroes[{h.id}].items: предмет «{i}» не найден" for i in h.items if i not in items]
            if h.token and not any(h.token in m.tokens for m in self.maps):
                errs.append(f"heroes[{h.id}].token: маркер «{h.token}» не найден ни на одной карте")

        flags_set = {e.name for n in self.nodes for e in _all_effects(n) if isinstance(e, EFlag)}

        def effects(path: str, eff: list) -> None:
            gotos = [i for i, e in enumerate(eff) if isinstance(e, EGoto)]
            if len(gotos) > 1 or (gotos and gotos[0] != len(eff) - 1):
                errs.append(f"{path}: переход (goto) может быть только один и последним")
            for i, e in enumerate(eff):
                p = f"{path}[{i}]"
                if isinstance(e, EGoto) and e.node not in nodes:
                    errs.append(f"{p}: узел «{e.node}» не найден")
                elif isinstance(e, (EGive, ETake)) and e.item not in items:
                    errs.append(f"{p}: предмет «{e.item}» не найден")
                if isinstance(e, (EGive, EHp)) and e.to not in ("actor", "all") and e.to not in heroes:
                    errs.append(f"{p}: герой «{e.to}» не найден")
                if isinstance(e, EGive) and e.to == "all":
                    errs.append(f"{p}: предмет можно дать только одному герою")
                if isinstance(e, EPlace):
                    if e.map not in maps:
                        errs.append(f"{p}: карта «{e.map}» не найдена")
                    elif e.token not in maps[e.map].tokens:
                        errs.append(f"{p}: маркер «{e.token}» не найден на карте «{e.map}»")
                if isinstance(e, EMap):
                    a = e.action
                    if a.type not in MAP_ACTIONS:
                        errs.append(f"{p}: действие «{a.type}» недоступно в сценарии")
                        continue
                    m = maps.get(a.scene_id)
                    if m is None:
                        errs.append(f"{p}: карта «{a.scene_id}» не найдена")
                    elif a.type.startswith("fog.") and a.region_id not in m.regions:
                        errs.append(f"{p}: область «{a.region_id}» не найдена на карте «{m.id}»")
                    elif a.type.startswith("token.") and a.token_id not in m.tokens:
                        errs.append(f"{p}: маркер «{a.token_id}» не найден на карте «{m.id}»")

        def conds(path: str, cs: list[Cond]) -> None:
            for i, c in enumerate(cs):
                for it in (c.item, c.no_item):
                    if it is not None and it not in items:
                        errs.append(f"{path}[{i}]: предмет «{it}» не найден")
                for fl in (c.flag, c.no_flag):
                    if fl is not None and fl not in flags_set:
                        errs.append(f"{path}[{i}]: флаг «{fl}» нигде не устанавливается")

        if self.start not in nodes:
            errs.append(f"start: узел «{self.start}» не найден")
        if not any(n.ending for n in self.nodes):
            errs.append("nodes: нет ни одной концовки")
        for n in self.nodes:
            base = f"nodes[{n.id}]"
            if n.map is not None and n.map not in maps:
                errs.append(f"{base}.map: карта «{n.map}» не найдена")
            if n.ending and (n.choices or n.rest):
                errs.append(f"{base}: у концовки не может быть действий и отдыха")
            if not n.ending and not n.choices:
                errs.append(f"{base}: тупик — нет ни одного действия")
            if any(isinstance(e, EGoto) for e in n.on_enter):
                errs.append(f"{base}.on_enter: переход при входе запрещён")
            effects(f"{base}.on_enter", list(n.on_enter))
            uniq(f"{base}.choices", [c.id for c in n.choices])
            for c in n.choices:
                cp = f"{base}.choices[{c.id}]"
                conds(f"{cp}.requires", list(c.requires))
                for name, eff in c.branches():
                    effects(f"{cp}.{name}", eff)
        if errs:
            raise ValueError("; ".join(errs))
        return self


@dataclass(frozen=True)
class MapGeom:
    w: int
    h: int
    cell: int
    url: str | None
    ref: str | None = None
    sha256: str | None = None


# The content lock of the scenario being parsed/started (user scenarios pin library versions).
CURRENT_LOCK: ContextVar[Any] = ContextVar("CURRENT_LOCK", default=None)


def map_geometry(m: "MapDef") -> tuple[MapGeom | None, str]:
    """Geometry of a scenario map: built-in key (legacy) or library ref, pinned version if a lock
    is active. Never a substitute map: an unknown or unpinned ref is an error."""
    from app.demo import DEMO_MAPS  # late import: demo has no dependency on adventure

    if (m.image is None) == (m.asset is None):
        return None, "укажите ровно одно: image (встроенная карта) или asset (ресурс библиотеки)"
    if m.image is not None:
        d = DEMO_MAPS.get(m.image)
        return (MapGeom(d.w, d.h, d.cell, d.url), "") if d else (None, f"встроенная карта «{m.image}» не найдена")
    from app.library import registry
    lib = registry.current()
    lock = CURRENT_LOCK.get()
    if lock is not None:  # a bound session/scenario: only its pinned refs, only the pinned version
        if m.asset not in lock.assets:
            return None, f"ресурс {m.asset} не входит в закреплённый состав"
        a = lib.locked(lock, m.asset) if lib else None
        if a is None:
            return None, f"закреплённая версия {m.asset} больше не установлена"
    else:
        if not m.asset.startswith("tb.core:"):
            return None, f"ресурс {m.asset} без закрепления версии (lock) — сценарий не опубликован"
        a = lib.get(m.asset) if lib else None
        if a is None:
            return None, f"ресурс {m.asset} не установлен"
    g = a.meta.get("map")
    if a.category != "map" or not g:
        return None, f"ресурс {m.asset} не карта"
    return MapGeom(g["width_px"], g["height_px"], g["cell_px"], a.url(), m.asset, a.sha256), ""


def _all_effects(n: Node) -> list:
    out = list(n.on_enter)
    for c in n.choices:
        for _, eff in c.branches():
            out += eff
    return out


def parse_scenario(raw: str | bytes | dict) -> Scenario:
    try:
        if isinstance(raw, dict):
            return Scenario.model_validate(raw)
        return Scenario.model_validate_json(raw)
    except ValidationError as e:
        parts = []
        for err in e.errors()[:10]:
            loc = ".".join(str(x) for x in err.get("loc", ()))
            msg = str(err.get("msg", "")).removeprefix("Value error, ")
            parts.append(f"{loc}: {msg}" if loc else msg)
        raise ScenarioError("Сценарий не загружен: " + " | ".join(parts)) from e


def available_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIO_DIR.glob("*.json"))


# Published user scenarios (N4): id prefix -> loader returning (compiled JSON, content lock or None).
# Registered by create_app; built-in scenarios never go through it.
USER_PREFIX = "u_"
_user_loader: Callable[[str], tuple[str, Any]] | None = None


def set_user_loader(fn: Callable[[str], tuple[str, Any]] | None) -> None:
    global _user_loader
    _user_loader = fn
    load_scenario.cache_clear()


def scenario_lock(scenario_id: str) -> Any:
    """The content lock of a published user scenario (None for built-in ones)."""
    if scenario_id.startswith(USER_PREFIX) and _user_loader is not None:
        try:
            return _user_loader(scenario_id)[1]
        except KeyError:
            return None
    return None


@lru_cache(maxsize=32)
def load_scenario(scenario_id: str) -> Scenario:
    if scenario_id.startswith(USER_PREFIX) and _user_loader is not None:
        try:
            raw, lock = _user_loader(scenario_id)
        except KeyError:
            raise ScenarioError(f"Сценарий «{scenario_id}» не найден") from None
        token = CURRENT_LOCK.set(lock)
        try:
            return parse_scenario(raw)
        finally:
            CURRENT_LOCK.reset(token)
    if scenario_id not in available_scenarios():
        raise ScenarioError(f"Сценарий «{scenario_id}» не найден")
    return parse_scenario((SCENARIO_DIR / f"{scenario_id}.json").read_text(encoding="utf-8"))


def scenario_titles() -> list[dict[str, str]]:
    return [{"id": s, "title": json.loads((SCENARIO_DIR / f"{s}.json").read_text(encoding="utf-8"))["title"]}
            for s in available_scenarios()]
