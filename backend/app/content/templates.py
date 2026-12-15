"""Versioned structural templates for G1 scenario nodes (N2, night slice).

A template is a typed parameter set that EXPANDS into ordinary G1 node JSON. It adds no
mechanic: everything it produces is a member of the g1.v1 capability catalog (effects, checks,
conditions, choice kinds) and the result goes through the same `parse_scenario` validation as a
hand-written scenario. A template id carries its version (`check_two_outcomes@1`); an unknown id
or version is refused, so an old document never silently changes meaning.

Instance shape (used by drafts N4 and the generator N5):
    {"template": "key_gate@1", "id": "gate", "params": {...}}
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.adventure.model import Stat
from app.domain.state import ID
from app.library.manifest import Problem

Key = str  # validated by the scenario parser (pattern ID); templates keep their own pattern below
KeyF = Field(pattern=ID)


class _T(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Exit(_T):
    label: str = Field(min_length=1, max_length=120)
    to: str = KeyF


class Common(_T):
    title: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    map: str | None = Field(None, pattern=ID)
    rest: bool = False
    reveal: list[tuple[str, str]] = Field(default_factory=list, max_length=6)  # (map, region) on first entry


class GotoP(Common):
    exits: list[Exit] = Field(min_length=1, max_length=4)


class CheckBranch(_T):
    text: str = Field(min_length=1, max_length=600)
    to: str = KeyF
    give: str | None = Field(None, pattern=ID)
    flag: str | None = Field(None, pattern=ID)
    damage: int = Field(0, ge=0, le=6)


class CheckP(Common):
    label: str = Field(min_length=1, max_length=120)
    stat: Stat
    dc: int = Field(ge=5, le=13)
    success: CheckBranch
    failure: CheckBranch
    other: list[Exit] = Field(default_factory=list, max_length=2)  # e.g. "go back"


class KeyGateP(Common):
    key: str = KeyF  # item id; the door opens only while a hero carries it
    open_label: str = Field(min_length=1, max_length=120)
    open_text: str = Field(min_length=1, max_length=600)
    to: str = KeyF
    consume: bool = False
    other: list[Exit] = Field(default_factory=list, max_length=2)


class TalkP(Common):
    npc: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=120)
    line: str = Field(min_length=1, max_length=600)
    give: str | None = Field(None, pattern=ID)
    flag: str | None = Field(None, pattern=ID)
    next: Exit


class FindP(Common):
    label: str = Field(min_length=1, max_length=120)
    found: str = Field(min_length=1, max_length=600)
    give: str = KeyF
    next: Exit


class EndingP(_T):
    title: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    kind: Literal["good", "bitter"]
    map: str | None = Field(None, pattern=ID)


def _base(nid: str, p: Common) -> dict[str, Any]:
    n: dict[str, Any] = {"id": nid, "title": p.title, "text": p.text, "rest": p.rest, "choices": []}
    if p.map:
        n["map"] = p.map
    n["on_enter"] = [{"do": "map", "action": {"type": "fog.reveal_region", "scene_id": m, "region_id": r}}
                     for m, r in p.reveal]
    return n


def _move(cid: str, e: Exit) -> dict[str, Any]:
    return {"id": cid, "label": e.label, "kind": "move", "effects": [{"do": "goto", "node": e.to}]}


def _goto(nid: str, p: GotoP) -> dict[str, Any]:
    n = _base(nid, p)
    n["choices"] = [_move(f"go{i}", e) for i, e in enumerate(p.exits)]
    return n


def _branch(b: CheckBranch) -> list[dict[str, Any]]:
    eff: list[dict[str, Any]] = [{"do": "text", "text": b.text}]
    if b.damage:
        eff.append({"do": "damage", "amount": b.damage, "to": "actor"})
    if b.give:
        eff.append({"do": "give", "item": b.give, "to": "actor"})
    if b.flag:
        eff.append({"do": "flag", "name": b.flag, "value": True})
    eff.append({"do": "goto", "node": b.to})
    return eff


def _check(nid: str, p: CheckP) -> dict[str, Any]:
    n = _base(nid, p)
    n["choices"] = [{"id": "try", "label": p.label, "kind": "check", "check": {"stat": p.stat, "dc": p.dc},
                     "success": _branch(p.success), "failure": _branch(p.failure)}]
    n["choices"] += [_move(f"go{i}", e) for i, e in enumerate(p.other)]
    return n


def _key_gate(nid: str, p: KeyGateP) -> dict[str, Any]:
    n = _base(nid, p)
    eff: list[dict[str, Any]] = [{"do": "text", "text": p.open_text}]
    if p.consume:
        eff.append({"do": "take", "item": p.key})
    eff.append({"do": "goto", "node": p.to})
    n["choices"] = [{"id": "open", "label": p.open_label, "kind": "item", "requires": [{"item": p.key}],
                     "effects": eff}]
    n["choices"] += [_move(f"go{i}", e) for i, e in enumerate(p.other)]
    return n


def _talk(nid: str, p: TalkP) -> dict[str, Any]:
    n = _base(nid, p)
    eff: list[dict[str, Any]] = [{"do": "text", "text": f"{p.npc}: {p.line}"}]
    if p.give:
        eff.append({"do": "give", "item": p.give, "to": "actor"})
    if p.flag:
        eff.append({"do": "flag", "name": p.flag, "value": True})
    n["choices"] = [{"id": "talk", "label": p.label, "kind": "talk", "once": True, "effects": eff},
                    _move("next", p.next)]
    return n


def _find(nid: str, p: FindP) -> dict[str, Any]:
    n = _base(nid, p)
    n["choices"] = [{"id": "search", "label": p.label, "kind": "inspect", "once": True,
                     "effects": [{"do": "text", "text": p.found}, {"do": "give", "item": p.give, "to": "actor"}]},
                    _move("next", p.next)]
    return n


def _ending(nid: str, p: EndingP) -> dict[str, Any]:
    n: dict[str, Any] = {"id": nid, "title": p.title, "text": p.text, "ending": {"title": p.title, "kind": p.kind}}
    if p.map:
        n["map"] = p.map
    return n


TEMPLATES: dict[str, tuple[type[_T], Any, str]] = {
    "goto@1": (GotoP, _goto, "Переход: 1–4 выхода в другие узлы"),
    "check_two_outcomes@1": (CheckP, _check, "Проверка 2d6 + характеристика против сложности, два исхода"),
    "key_gate@1": (KeyGateP, _key_gate, "Дверь/преграда: открывается, только пока у героя есть предмет-ключ"),
    "talk@1": (TalkP, _talk, "Разговор: реплика персонажа, может дать предмет или поставить флаг"),
    "find@1": (FindP, _find, "Находка: однократный осмотр даёт предмет"),
    "ending@1": (EndingP, _ending, "Концовка (хорошая или горькая)"),
}


def expand(inst: Any, path: str) -> tuple[dict[str, Any] | None, list[Problem]]:
    """One template instance -> one G1 node dict, or structured problems."""
    if not isinstance(inst, dict):
        return None, [Problem(path=path, code="schema", message="ожидается объект шаблона")]
    extra = set(inst) - {"template", "id", "params"}
    if extra:
        return None, [Problem(path=f"{path}.{sorted(extra)[0]}", code="schema", message="лишнее поле")]
    tid = inst.get("template")
    spec = TEMPLATES.get(tid) if isinstance(tid, str) else None
    if spec is None:
        return None, [Problem(path=f"{path}.template", code="unsupported_template",
                              message=f"шаблон {tid!r} не поддерживается (есть: {', '.join(TEMPLATES)})")]
    nid = inst.get("id")
    if not isinstance(nid, str):
        return None, [Problem(path=f"{path}.id", code="schema", message="нужен id узла")]
    import re
    if not re.match(ID, nid):
        return None, [Problem(path=f"{path}.id", code="schema", message="неверный id узла")]
    model, fn, _ = spec
    try:
        p = model.model_validate(inst.get("params") or {})
    except ValidationError as e:
        return None, [Problem(path=f"{path}.params.{'.'.join(str(x) for x in err['loc'])}", code="bad_params",
                              message=str(err["msg"])) for err in e.errors()[:10]]
    return fn(nid, p), []


def public_templates() -> list[dict[str, Any]]:
    return [{"id": k, "description": d, "params": m.model_json_schema()} for k, (m, _, d) in TEMPLATES.items()]
