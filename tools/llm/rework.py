"""0.3.0 gameplay rework, track B: the local model drafts whole-campaign plans and scene tables.

The model only writes candidates. Nothing here edits the game data: Claude reads the accepted answers
(``work/out/<job>/result.json``), chooses or combines a plan and writes the campaign by hand, then the
engine validator, the auto-player and a UI walkthrough check it.

    python -X utf8 -m tools.llm.rework plans      # 3 plan candidates per campaign (queued)
    python -X utf8 -m tools.llm.rework report     # dump accepted candidates to test-results/rework/llm/
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .jobs import Queue

ROOT = Path(__file__).resolve().parents[2]
PLANS = Path(__file__).with_name("plans")
CAMPAIGNS = ROOT / "backend" / "content" / "campaigns"

PRIMITIVES = """Механики движка (только они, ничего нового):
- Объект мира: состояния (например closed/open/searched), действия open, close, unlock, pick_lock, force, search,
  disarm, use, pull, read, take, talk, travel; у действия может быть условие (предмет в инвентаре, флаг, активное
  или выполненное задание, характеристика не ниже N), проверка (характеристика + сложность easy/normal/hard),
  смена состояния и операции. Одноразовость = смена состояния (после обыска объект «обыскан»).
- Операции: урон, лечение, эффект (бафф/дебафф), выдать предмет, начать задание, установить флаг, текст
  рассказчика, открыть область карты, атмосфера, стычка (spawn encounter), конец хода.
- Диалог: узлы с репликами NPC, ответы игрока; ответ может требовать условие, проверку характеристики, давать
  операции при успехе и другие при провале, вести к следующему узлу (при провале — к своему узлу).
- Задание: цель одного типа (собрать, доставить, использовать предмет, победить, посетить область, действие с
  объектом, диалог, флаг, другое задание), награды-операции, может быть необязательным или тайным.
- Сцена: карта из клеток, вход/выходы, NPC/объекты/враги на клетках, точки рассказа в областях, триггеры
  (вход в сцену, область, объект, флаг, задание, диалог), переходы между сценами с условием.
- Характеристики героев: strength, dexterity, intellect, endurance, perception, luck (0…8). Бой пошаговый:
  очередь, атака = проверка против защиты, урон, смерть; герои 1–3, у каждого свой ход.
Нельзя: новые характеристики, деньги, репутация как число, телепорт, таймеры в реальном времени, AI в игре."""

OWNER = """Замечания владельца к текущей версии (их надо устранить):
- «не понятно что происходит, что делать, как быть»: нет завязки, бессвязный набор фраз, нет движения истории;
- по 4 карты почти без действий; объекты-пустышки (обыскать будку — ничего, пень «прочитать» — ничего);
- NPC в дальнем конце карты, потом долго идти обратно к двери (бектрекинг), долго ходишь — ничего не происходит;
- ответы в диалоге ведут к одинаковой реплике («Разузнать подробнее» = «Игнорировать»);
- провал проверки просто убирает вариант, игрок не понимает, что изменилось;
- в заданиях два слова; нет понятной следующей цели и результата решений в финале.
Цель: игрок с первого экрана понимает, кто он, зачем здесь, что делать сейчас; в каждой сцене несколько
настоящих возможностей (узнать, помочь, обойти, рискнуть, осмотреть, поговорить, сражаться там, где уместно);
путь идёт вперёд; у успеха и провала разные содержательные последствия; финал показывает итог решений.
Играют 1–3 героя, особенно 1–2. Не нужна квота боёв, но нужны настоящие ставки."""

ANGLES = {
    "a": "Вариант A: ясное расследование. Сильная завязка в первой сцене, цепочка улик ведёт вперёд, каждая сцена "
         "отвечает на один вопрос и задаёт следующий.",
    "b": "Вариант B: решения с ценой. В каждой сюжетной сцене выбор между двумя путями (помочь/обмануть, "
         "рискнуть/обойти), последствия возвращаются позже и меняют финал.",
    "c": "Вариант C: компактный маршрут. Меньше сцен, но плотнее: вход у одного края, выход у противоположного, "
         "все обязательные NPC и объекты по пути, необязательные ответвления рядом с тропой.",
}

PLAN_SCHEMA = {
    "type": "object",
    "required": ["title", "hook", "why_heroes", "main_goal", "scenes", "endings", "why_better"],
    "properties": {
        "title": {"type": "string"},
        "hook": {"type": "string", "description": "что игрок видит и понимает на первом экране (2–4 предложения)"},
        "why_heroes": {"type": "string"},
        "main_goal": {"type": "string"},
        "scenes": {"type": "array", "minItems": 4, "maxItems": 9, "items": {
            "type": "object",
            "required": ["name", "purpose", "entry_reason", "goal_for_player", "route", "interactions", "decision",
                         "exit_and_next_goal"],
            "properties": {
                "name": {"type": "string"},
                "purpose": {"type": "string"},
                "entry_reason": {"type": "string"},
                "goal_for_player": {"type": "string", "description": "как цель сформулирована в журнале заданий"},
                "route": {"type": "string", "description": "вход → точки по пути → выход, без возвратов"},
                "interactions": {"type": "array", "minItems": 3, "maxItems": 7, "items": {
                    "type": "object", "required": ["what", "kind", "result"],
                    "properties": {
                        "what": {"type": "string"},
                        "kind": {"enum": ["talk", "inspect", "read", "search", "use", "check", "fight", "choice"]},
                        "result": {"type": "string", "description": "что реально меняется: предмет, флаг, задание, "
                                                                       "проход, сведения; при провале — что иначе"}}}},
                "decision": {"type": "object", "required": ["question", "options"], "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                        "type": "object", "required": ["choice", "outcome", "later_consequence"],
                        "properties": {"choice": {"type": "string"}, "outcome": {"type": "string"},
                                       "later_consequence": {"type": "string"}}}}}},
                "exit_and_next_goal": {"type": "string"}}}},
        "endings": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
            "type": "object", "required": ["condition", "what_player_sees"],
            "properties": {"condition": {"type": "string"}, "what_player_sees": {"type": "string"}}}},
        "why_better": {"type": "string", "description": "чем план устраняет замечания владельца"},
    },
}


def _canon(cid: str) -> str:
    p = json.loads((PLANS / f"{cid}.json").read_text(encoding="utf-8"))
    c = json.loads((CAMPAIGNS / cid / "campaign.json").read_text(encoding="utf-8"))
    a = p.get("adaptation", {})
    scenes = "; ".join(f"{s.get('name')} ({s.get('role')})" for s in c["scenes"])
    parts = [f"Название: {p.get('title')}", f"Описание: {p.get('description')}", f"Завязка сейчас: {p.get('premise')}",
             "Канон (сохранено из источника):\n- " + "\n- ".join(a.get("kept", [])),
             "Изменено в адаптации:\n- " + "\n- ".join(a.get("changed", [])),
             "Добавлено:\n- " + "\n- ".join(a.get("added", [])),
             f"Сцены текущей версии: {scenes}",
             "Сеттинг вымышленный; не копировать стереотипы источника; темы и персонажи источника можно сохранить."]
    return "\n\n".join(parts)


def submit_plans(q: Queue) -> list[str]:
    ids = []
    for cid in ("witches", "shadow_kingdom"):
        for key, angle in ANGLES.items():
            jid = f"rework-plan-{cid}-{key}"
            prompt = (f"{OWNER}\n\n{PRIMITIVES}\n\n{angle}\n\nСоставь целостный план переработки кампании: завязка, "
                      "цель, сцены по порядку (у каждой: зачем герои сюда входят, цель в журнале, маршрут без "
                      "возвратов, 3–7 настоящих взаимодействий с результатом, одно значимое решение с последствием, "
                      "выход и следующая цель), 2–4 концовки по решениям. Только механики из списка. Без внутренних id.")
            q.submit(jid, "json", {"prompt": prompt, "schema": PLAN_SCHEMA, "source": _canon(cid),
                                   "temperature": 0.8, "max_tokens": 7000, "timeout": 1500},
                     group="rework", max_attempts=2)
            ids.append(jid)
    return ids


def report(q: Queue) -> None:
    out = ROOT / "test-results" / "rework" / "llm"
    out.mkdir(parents=True, exist_ok=True)
    for job in q.all():
        if job.get("group") != "rework":
            continue
        res = q.out(job["id"]) / "result.json"
        print(job["id"], job["status"])
        if res.is_file():
            (out / f"{job['id']}.json").write_text(res.read_text(encoding="utf-8"), encoding="utf-8")


def main(argv: list[str]) -> None:
    q = Queue()
    cmd = argv[0] if argv else "report"
    if cmd == "plans":
        print("\n".join(submit_plans(q)))
    elif cmd == "report":
        report(q)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
