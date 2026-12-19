"""Layered context for the local model: built from the project's own data, never from a hand-kept copy.

Levels (each request gets only what its task needs):
  project  — rules digest, stats, difficulties, ops, objective/interaction types, balance ranges measured on the
             core corpus (``project_brief``), plus a few real examples of the requested kind (``examples``);
  campaign — the campaign registry (facts, characters, locations, ids) kept in the work folder (``Registry``);
  task     — the concrete small request and the related objects already generated;
  checks   — validator findings of the previous attempt (added by the job runner on a retry).
The registry FILE is the source of truth for ids and facts, not the dialogue memory of the model.
"""

from __future__ import annotations

import json
import statistics
from functools import lru_cache
from pathlib import Path

from . import config  # noqa: F401  (puts backend on sys.path)
from app.game import rules as rules_mod
from app.game.builtin_campaigns import core_definitions, load_all

TEXT_KEYS = {"description", "flavor"}


@lru_cache(maxsize=1)
def corpus() -> list[dict]:
    return core_definitions()


@lru_cache(maxsize=1)
def builtin_defs() -> list[dict]:
    return [d for b in load_all() for d in b.defs]


def _rng(vals: list[float]) -> str:
    if not vals:
        return "—"
    return f"{min(vals):g}…{max(vals):g} (медиана {statistics.median(vals):g})"


@lru_cache(maxsize=1)
def balance_ranges() -> dict[str, list[str]]:
    """Measured on the supported core corpus: what 'normal' numbers look like for each kind."""
    ds = [d for d in corpus() if d.get("status") == "supported"]
    by = lambda k: [d for d in ds if d["kind"] == k]  # noqa: E731
    out: dict[str, list[str]] = {}
    w = by("weapon")
    out["weapon"] = [f"{cat}: урон {_rng([d['attack']['damage'] for d in w if d['category'] == cat])}, "
                     f"дальность {_rng([d['attack']['range'] for d in w if d['category'] == cat])}, "
                     f"точность {_rng([d['attack'].get('accuracy', 0) for d in w if d['category'] == cat])}"
                     for cat in ("melee", "ranged", "magic")]
    g = by("gear")
    out["gear"] = [f"{slot}: защита {_rng([d.get('defense', 0) for d in g if d['slot'] == slot])}, "
                   f"движение {_rng([d.get('movement_mod', 0) for d in g if d['slot'] == slot])}"
                   for slot in ("armor", "shield", "accessory")]
    c = by("consumable")
    heal = [o["amount"] for d in c for o in d["ops"] if o["op"] == "heal"]
    dmg = [o["amount"] for d in c for o in d["ops"] if o["op"] == "damage"] + [d["attack"]["damage"] for d in c if d.get("attack")]
    out["consumable"] = [f"лечение {_rng(heal)}", f"урон {_rng(dmg)}"]
    e = by("enemy")
    out["enemy"] = []
    for role in ("minion", "brute", "skirmisher", "archer", "caster", "support", "elite", "boss"):
        rs = [d for d in e if d["role"] == role]
        if rs:
            out["enemy"].append(f"{role}: ОЗ {_rng([d['body'].get('hp') or 0 for d in rs])}, "
                                f"сумма характеристик {_rng([sum(d['body']['stats'].values()) for d in rs])}, "
                                f"урон атаки {_rng([a['damage'] for d in rs for a in d['body']['attacks']])}")
    ef = by("effect")
    out["effect"] = [f"{m}: длительность {_rng([d['effect']['duration_turns'] for d in ef if d['effect']['mode'] == m])}, "
                     f"сила {_rng([d['effect']['potency'] for d in ef if d['effect']['mode'] == m])}"
                     for m in ("instant", "modifier", "periodic", "control")]
    ev = by("event")
    out["event"] = [f"{cat}: impact {_rng([d['impact'] for d in ev if d['category'] == cat])}"
                    for cat in ("positive", "negative", "neutral", "story")]
    return out


def project_brief() -> str:
    rs = rules_mod.load("candidate-1")
    st = rs.stats
    diff = ", ".join(f"{k}={v}" for k, v in rs.difficulty.items())
    lines = [
        "# Table Bound — правила для генерации контента",
        "Настольная тактическая игра на клеточных картах, вид строго сверху. Тексты — на русском языке. "
        "Механика задаётся ТОЛЬКО полями схемы (ops, interactions, condition, check, objective). "
        "Названия, теги и текст механик не создают. Не придумывай поля и механики, которых нет в схеме.",
        f"Проверка: {rs.dice.family} + модификатор характеристики ≥ цели сложности ({diff}). "
        "Две единицы — всегда провал, две шестёрки при успехе — крит (+2 урона).",
        "Характеристики: strength (сила), dexterity (ловкость), intellect (интеллект), endurance (выносливость), "
        "perception (восприятие), luck (удача).",
        f"Герой: базовые характеристики {st.base_min}…{st.base_max}, сумма ровно {st.budget}. "
        "ОЗ = 10 + 2×endurance, защита = 7 + ⌊dexterity/4 + endurance/4⌋ + снаряжение, движение = ⌊4 + dexterity/3⌋.",
        "Операции (ops): damage, heal, apply_effect(effect), remove_effect(canonical), give_item(item|group; только переносимое — не мебель и не непереносимый world_object), "
        "remove_item(item, count, from=actor|party; «отдать/передать» забирает предмет, «показать» — только condition.has_item), "
        "spawn_encounter(encounter), set_flag(flag), start_quest(quest), narrate(text_id), reveal_area(area), "
        "atmosphere(asset), end_turn.",
        "Действия с объектами: open, close, unlock (open_group = группа ключей), pick_lock/force/search/disarm (обычно с check), "
        "use, pull, read, take (portable), talk, travel. Состояния объекта — список states, переходы from_states → to_state.",
        "Типы заданий (objective.type): collect, deliver, use_item, defeat, visit, interact, dialogue, event, flag, quest.",
        "Подтипы объектов мира: container, door, obstacle, mechanism, trap, transition, story_object, environment, key.",
        "flavor — то, что читает игрок: атмосфера, без чисел и без раскрытия секретов (до 400 символов). "
        "description — справка для автора: механика и связи.",
        "Идентификаторы: латиница в нижнем регистре, цифры, точки, '_' и '-'. Имена уникальны во всей библиотеке.",
        "",
        "## Ориентиры баланса (измерено по основной библиотеке)",
    ]
    for kind, rows in balance_ranges().items():
        lines.append(f"- {kind}: " + "; ".join(rows))
    return "\n".join(lines)


_DROP = {"version", "seed", "family", "sets", "origin", "status", "setting"}


def prune(v):
    """Recursively drop empty values (None, "", [], {}, False) — schema defaults the model need not repeat."""
    if isinstance(v, dict):
        out = {k: prune(x) for k, x in v.items()}
        return {k: x for k, x in out.items() if x not in (None, "", [], {}, False)}
    if isinstance(v, list):
        return [prune(x) for x in v]
    return v


def _compact(d: dict) -> dict:
    return prune({k: v for k, v in d.items() if k not in _DROP})


def examples(kind: str, n: int = 2, *, prefer_builtin: bool = True) -> list[dict]:
    """A few real definitions of `kind` (campaign-authored ones first: they are the hand-written quality bar)."""
    pool = ([d for d in builtin_defs() if d["kind"] == kind] if prefer_builtin else [])
    pool += [d for d in corpus() if d["kind"] == kind and d.get("status") == "supported"]
    seen, out = set(), []
    for d in pool:
        if d["id"] in seen:
            continue
        seen.add(d["id"])
        out.append(_compact(d))
        if len(out) >= n:
            break
    return out


def known_ids() -> dict[str, list[str]]:
    """Ids by kind (core corpus + built-in campaigns), for reference enums and prompts."""
    out: dict[str, list[str]] = {}
    for d in corpus() + builtin_defs():
        out.setdefault(d["kind"], [])
        if d["id"] not in out[d["kind"]]:
            out[d["kind"]].append(d["id"])
    return out


def digest(kind: str, limit: int = 40) -> str:
    """'id — name' lines of existing definitions a new one may reference."""
    rows = [f"{d['id']} — {d['name']}" for d in corpus() if d["kind"] == kind and d.get("status") == "supported"]
    return "\n".join(rows[:limit])


# ------------------------------------------------------------------------------ campaign registry

class Registry:
    """Campaign-level source of truth in the work folder: facts, characters, locations, ids and texts.

    Every accepted stage writes here; prompts read from here. A retry or a resumed run sees exactly what was accepted.
    """

    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {"campaign": path.parent.name, "facts": [], "characters": [], "locations": [], "ids": {},
                           "texts": {}, "stages": {}}
        if path.is_file():
            self.data.update(json.loads(path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add_ids(self, defs: list[dict]) -> None:
        for d in defs:
            self.data["ids"][d["id"]] = {"kind": d["kind"], "name": d.get("name", "")}

    def ids_of(self, *kinds: str) -> list[str]:
        return [i for i, v in self.data["ids"].items() if not kinds or v["kind"] in kinds]

    def brief(self) -> str:
        d = self.data
        parts = []
        if d["facts"]:
            parts.append("Сюжетные факты (не противоречь им):\n" + "\n".join(f"- {f['text'] if isinstance(f, dict) else f}" for f in d["facts"]))
        if d["characters"]:
            parts.append("Персонажи:\n" + "\n".join(f"- {c['name']}: {c.get('role', '')}. {c.get('motive', '')}".rstrip()
                                                    for c in d["characters"]))
        if d["locations"]:
            parts.append("Локации:\n" + "\n".join(f"- {loc['name']}: {loc.get('look', '')}" for loc in d["locations"]))
        if d["ids"]:
            parts.append("Уже созданные объекты кампании (id — вид — имя):\n" +
                         "\n".join(f"- {i} — {v['kind']} — {v['name']}" for i, v in d["ids"].items()))
        return "\n\n".join(parts)
