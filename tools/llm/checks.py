"""Acceptance checks of generated content, built on the engine's own validators.

A generated batch is accepted only when every ERROR is gone. Errors are written in Russian and point at the exact
definition and field, so a retry can ask the model to fix just that (the rest of the answer stays as it was).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import TypeAdapter, ValidationError

from . import config  # noqa: F401
from app.game import autobalance, rules as rules_mod
from app.game.catalog import Catalog, Definition, normalize_name

DEF = TypeAdapter(Definition)
ITEMISH = {"weapon", "gear", "consumable", "tool", "item", "world_object"}
# reference keys anywhere in a definition -> kinds they may point to (None = any kind)
REF_KEYS: dict[str, set[str] | None] = {
    "effect": {"effect"}, "item": ITEMISH, "group": {"group"}, "encounter": {"encounter"}, "quest": {"quest"},
    "has_item": ITEMISH, "has_item_in_group": {"group"}, "quest_active": {"quest"}, "quest_done": {"quest"},
    "tool_group": {"group"}, "abilities": {"ability"}, "starting_items": ITEMISH, "class_id": {"class"},
    "items": ITEMISH, "equipped": ITEMISH, "dialogues": {"dialogue"}, "loot_group": {"group"},
    "open_group": {"group"}, "fill_group": {"group"}, "reward_group": {"group"}, "members": None,
}
PLAYER_TEXT_KINDS = {"weapon", "gear", "consumable", "tool", "item", "world_object", "npc", "enemy"}
ITEMS = {"item", "world_object", "consumable", "weapon", "gear", "tool"}
OBJECTIVE_TARGETS = {"collect": ITEMS, "deliver": ITEMS, "use_item": ITEMS, "defeat": {"enemy", "encounter", "npc"},
                     "interact": {"world_object"}, "dialogue": {"dialogue", "npc"}, "quest": {"quest"}}
CYR = re.compile(r"[А-Яа-яЁё]")
LAT_WORD = re.compile(r"\b[A-Za-z]{3,}\b")


@dataclass
class Problem:
    level: str           # error | warning
    code: str
    where: str
    message: str

    def as_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "where": self.where, "message": self.message}


def _walk(obj, path: str, out: list[tuple[str, str, str]]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if k in REF_KEYS and v is not None:
                for ref in (v if isinstance(v, list) else [v]):
                    if isinstance(ref, str):
                        out.append((k, ref, p))
            elif k == "ref" and isinstance(v, str):
                out.append(("ref", v, p))
            elif k == "target" and isinstance(v, str) and "." in v:      # Objective.target (op targets have no dots)
                out.append(("target", v, p))
            else:
                _walk(v, p, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk(v, f"{path}[{i}]", out)


def _russian(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return 1.0 if not letters else sum(1 for c in letters if CYR.match(c)) / len(letters)


def _texts(d: dict) -> list[tuple[str, str]]:
    """Texts a player reads (description is the author's reference and may name canonical ids)."""
    out = [(k, d[k]) for k in ("name", "flavor") if isinstance(d.get(k), str) and d[k]]
    for n in d.get("nodes", []) or []:
        out.append((f"nodes.{n.get('id')}.text", n.get("text", "")))
        for o in n.get("options", []) or []:
            out.append((f"nodes.{n.get('id')}.{o.get('id')}", o.get("text", "")))
    obj = d.get("objective") or {}
    if obj.get("instruction"):
        out.append(("objective.instruction", obj["instruction"]))
    return out


def text_problems(where: str, field: str, text: str) -> list[Problem]:
    out = []
    if _russian(text) < 0.85:
        out.append(Problem("error", "not_russian", f"{where}.{field}", "текст должен быть на русском языке"))
    lat = [w for w in LAT_WORD.findall(text) if w.lower() not in {"id"}]
    if lat:
        out.append(Problem("error", "latin_words", f"{where}.{field}", f"латинские слова в тексте: {', '.join(lat[:5])}"))
    sents = [s.strip().lower() for s in re.split(r"[.!?…]+", text) if len(s.strip()) > 12]
    if len(sents) != len(set(sents)):
        out.append(Problem("error", "repeated_sentence", f"{where}.{field}", "повтор одного и того же предложения"))
    return out


def check_definitions(defs: list[dict], base: Catalog, *, prefix: str | None = None, rework: bool = False,
                      ruleset: str = "candidate-1") -> tuple[list[dict], list[Problem]]:
    """Validate a generated batch against the library `base`. Returns (canonical defs, problems).

    `rework=True` allows ids that already exist in `base` (a revision of an existing definition of the same kind)."""
    probs: list[Problem] = []
    ok: list = []
    seen_ids: set[str] = set()
    names = {normalize_name(d.name): i for i, d in base.defs.items()}
    rs = rules_mod.load(ruleset)
    for n, raw in enumerate(defs):
        where = raw.get("id") or f"[{n}]"
        raw = dict(raw)
        raw.setdefault("origin", "ai")
        try:
            model = DEF.validate_python(raw)
        except ValidationError as e:
            for err in e.errors()[:6]:
                loc = ".".join(str(x) for x in err.get("loc", ()) if not str(x).endswith("Def"))
                probs.append(Problem("error", "schema", f"{where}.{loc}", err.get("msg", "")))
            continue
        if prefix and not model.id.startswith(prefix):
            probs.append(Problem("error", "id_prefix", where, f"id должен начинаться с «{prefix}»"))
        if model.id in seen_ids:
            probs.append(Problem("error", "duplicate_id", where, "id повторяется в ответе"))
        seen_ids.add(model.id)
        if model.id in base.defs:
            if not rework:
                probs.append(Problem("error", "id_exists", where, "такой id уже есть в библиотеке — придумай новый"))
            elif base.defs[model.id].kind != model.kind:
                probs.append(Problem("error", "kind_changed", where, "переработка не может менять вид определения"))
        key = normalize_name(model.name)
        owner = names.get(key)
        if owner is not None and owner != model.id:
            probs.append(Problem("error", "name_taken", f"{where}.name", f"имя «{model.name}» уже занято ({owner}) — нужно другое"))
        names[key] = model.id
        ok.append(model)
    cat = Catalog(defs={**base.defs, **{m.id: m for m in ok}})
    out: list[dict] = []
    for m in ok:
        d = m.model_dump(mode="json")
        refs: list[tuple[str, str, str]] = []
        _walk({k: v for k, v in d.items() if k not in {"id"}}, m.id, refs)
        for key, ref, path in refs:
            target = cat.defs.get(ref)
            kinds = REF_KEYS.get(key, None) if key not in {"ref", "target"} else ({"enemy"} if key == "ref" else None)
            if target is None:
                probs.append(Problem("error", "unknown_ref", path, f"ссылка на несуществующий объект «{ref}»"))
            elif kinds is not None and target.kind not in kinds:
                probs.append(Problem("error", "wrong_ref_kind", path, f"«{ref}» — это {target.kind}, а нужен {'/'.join(sorted(kinds))}"))
        probs += _semantic(m, d, cat, rs)
        if m.kind in PLAYER_TEXT_KINDS and not d.get("flavor"):
            probs.append(Problem("error", "no_flavor", f"{m.id}.flavor", "нужен текст для игрока (flavor)"))
        if d.get("flavor") and re.search(r"\d", d["flavor"]):
            probs.append(Problem("error", "flavor_numbers", f"{m.id}.flavor", "во flavor не должно быть чисел"))
        for field, text in _texts(d):
            probs += text_problems(m.id, field, text)
        out.append(d)
    return out, probs


def _semantic(m, d: dict, cat: Catalog, rs) -> list[Problem]:
    out: list[Problem] = []
    if m.kind in {"weapon", "gear", "consumable", "enemy", "effect", "event"}:
        a = autobalance.evaluate(m, rs, cat)
        if a.verdict in ("out_of_range", "refused"):
            codes = {i.code for i in a.issues}
            what = "урон атаки, ОЗ (hp) или точность" if m.kind == "enemy" else "числа эффекта (урон, точность, силу или длительность)"
            how = (f" Усиль: подними {what}." if "too_weak" in codes else
                   f" Ослабь: снизь {what}." if "too_strong" in codes else "")
            why = " ".join(a.explanation[:3]) or "; ".join(i.message for i in a.issues[:3])
            out.append(Problem("error", "balance", m.id, f"баланс вне допустимого: {why}{how}"))
        for i in a.issues:
            if i.level == "error" and a.verdict not in ("out_of_range", "refused"):
                out.append(Problem("error", "balance_issue", m.id, i.message))
    if m.kind == "hero_template":
        st = rs.stats
        bs = m.base_stats
        if sorted(bs) != sorted(rules_mod.STATS):
            out.append(Problem("error", "stats_missing", f"{m.id}.base_stats", "нужны все шесть характеристик"))
        if any(v < st.base_min or v > st.base_max for v in bs.values()):
            out.append(Problem("error", "stat_range", f"{m.id}.base_stats", f"каждая характеристика {st.base_min}…{st.base_max}"))
        if sum(bs.values()) != st.budget:
            out.append(Problem("error", "stat_budget", f"{m.id}.base_stats", f"сумма характеристик должна быть ровно {st.budget}, сейчас {sum(bs.values())}"))
        if not set(m.equipped) <= set(m.items):
            out.append(Problem("error", "equipped_not_owned", f"{m.id}.equipped", "экипировать можно только вещи из items"))
    if m.kind == "enemy" and not m.body.attacks:
        out.append(Problem("error", "enemy_no_attack", f"{m.id}.body.attacks", "у противника должна быть хотя бы одна атака"))
    if m.kind == "world_object":
        for it in m.interactions:
            if it.action == "unlock" and not it.open_group and not it.condition.has_item:
                groups = [g.id for g in cat.defs.values() if g.kind == "group" and g.purpose == "open"
                          and g.id.split(".")[0] == m.id.split(".")[0]]
                hint = f" — например «{groups[0]}»" if groups else " (группа назначения open, в которой лежит ключ)"
                out.append(Problem("error", "unlock_without_key", f"{m.id}.interactions.unlock",
                                   "у действия unlock не указан open_group" + hint))
    if m.kind == "quest":
        ob = m.objective
        want = OBJECTIVE_TARGETS.get(ob.type)
        tgt = cat.defs.get(ob.target) if ob.target else None
        if want and not ob.target and not ob.group:
            out.append(Problem("error", "objective_target", f"{m.id}.objective",
                               f"цель задания типа {ob.type} не указана: нужен target ({'/'.join(sorted(want))}) или group"))
        elif want and tgt is not None and tgt.kind not in want:
            out.append(Problem("error", "objective_target", f"{m.id}.objective.target",
                               f"для задания типа {ob.type} цель должна быть {'/'.join(sorted(want))}, а «{ob.target}» — {tgt.kind}"))
        if ob.type == "visit" and not ob.area:
            out.append(Problem("error", "objective_area", f"{m.id}.objective",
                               "задание visit требует area (зону карты); чтобы дойти до места, используй interact с объектом"))
        if ob.type == "flag" and not ob.flag:
            out.append(Problem("error", "objective_flag", f"{m.id}.objective", "задание flag требует flag"))
    if m.kind == "ability" and m.attack is None and not m.ops and not m.passive:
        out.append(Problem("error", "ability_empty", m.id, "способность без атаки и без ops ничего не делает"))
    return out


def errors(probs: list[Problem]) -> list[Problem]:
    return [p for p in probs if p.level == "error"]
