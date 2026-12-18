"""Staged adaptation of a literary text into a playable Tablebound campaign (T08), driven through the job queue.

    python -m tools.llm adapt run --source tools/llm/sources/<text>.txt --campaign <id> --prefix <p>. [--model M]
    python -m tools.llm adapt status --campaign <id>

Stages (each a queue job; a stage sees only the accepted results it needs and the campaign registry):
  a-read-N     analysis of one chunk of the text (events, characters, places, facts)
  b-facts      merged canonical facts, characters and locations  -> registry (source of truth)
  c-structure  game design: scenes, transitions, planned definitions with purposes and links, main quest —
               generated (short adaptation) or the architect's plan file (`adapt full`, chapters and narrative points)
  d-objects[-C] world objects / groups / items  (planned ids; per chapter C of a full plan)
  e-enemies[-C] enemies and encounters
  f-story[-C]   NPCs, dialogues, quests          (may reference every earlier accepted id)
  g-texts-S    texts of the narrative points of scene S (the ending on the terminal) in the source's voice
  h-map-S      map geometry of scene S (fixed entry/exit points, every planned object on a floor cell)
  i-art-S      SVG drawing of scene S that agrees with the mask   (visual layer, rendered to PNG)
  j-icon-X     icons of story objects (every object, character and item of a full plan)
  k-assemble-R deterministic assembly of the campaign folder + the engine's full validation (no LLM)
  l-repair-R   targeted rework of exactly the definitions the validation blames (when k found errors)
  m-import-play install -> export as a game package -> strict import into a fresh store -> publish -> the explorer
               plays the imported version to the end on the real engine (no LLM)
Accepted results never regenerate; a resumed run continues from the first unfinished stage.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from . import checks, jobs, runtime, schemas
from .jobs import Handler, Queue, handler, result
from .tasks import ACCEPTORS, DONE_HOOKS, registry

S = {"type": "string"}
SCENE_ID = {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,20}$"}
LOCAL = {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,24}$"}
PLAN_KINDS = ["npc", "dialogue", "quest", "world_object", "group", "enemy", "encounter", "item", "consumable", "weapon"]
OBJ_KINDS = {"world_object", "group", "item", "consumable", "weapon"}
STORY_KINDS = {"npc", "dialogue", "quest"}
ENEMY_KINDS = {"enemy", "encounter"}


def _p(jid: str, cid: str) -> str:
    return f"{cid}--{jid}"


def chunks(text: str, size: int = 6500) -> list[str]:
    paras = [p for p in text.split("\n\n") if p.strip()]
    out, cur = [], ""
    for para in paras:
        while len(para) > size:                               # split a very long paragraph at sentence ends
            cut = para.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 2 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:cut].strip())
            para = para[cut:].strip()
        if len(cur) + len(para) > size and cur:
            out.append(cur)
            cur = ""
        cur = (cur + "\n\n" + para).strip()
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------------------------------------ acceptors

def _texts_ok(where: str, values: list[str]) -> list[dict]:
    out = []
    for v in values:
        out += [p.as_dict() for p in checks.text_problems(where, "text", v)]
    return out


def acc_read(job: dict, q: Queue, d: dict) -> list[dict]:
    probs = _texts_ok("read", d["events"] + d["facts"] + [c["name"] + ". " + c["who"] for c in d["characters"]])
    if len(d["events"]) < 3:
        probs.append({"level": "error", "code": "few", "where": "events", "message": "нужно не меньше трёх событий"})
    return probs


def acc_facts(job: dict, q: Queue, d: dict) -> list[dict]:
    probs = _texts_ok("facts", [f["text"] for f in d["facts"]] + [d["logline"]])
    n = job["params"].get("parts", 1)
    lo, hi = job["params"].get("facts_range", (6, 24))
    if not lo <= len(d["facts"]) <= hi:
        probs.append({"level": "error", "code": "facts_count", "where": "facts", "message": f"нужно {lo}–{hi} фактов"})
    for i, f in enumerate(d["facts"]):
        if not f["parts"] or any(not 1 <= x <= n for x in f["parts"]):
            probs.append({"level": "error", "code": "fact_parts", "where": f"facts[{i}]",
                          "message": f"у факта укажи номера частей текста 1–{n}, откуда он взят"})
    return probs


def done_facts(job: dict, q: Queue, d: dict) -> None:
    reg = registry(q, job["params"]["campaign"])
    reg.data["facts"] = d["facts"]
    reg.data["characters"] = d["characters"]
    reg.data["locations"] = d["locations"]
    reg.data["logline"] = d["logline"]
    reg.data["tone"] = d["tone"]
    reg.save()


SIZES = {"small": (12, 9), "medium": (16, 11), "large": (20, 13)}


def scene_points(s: dict) -> list[dict]:
    """Narrative points of a planned scene; a plan without them gets one intro (or the ending on the terminal)."""
    if s.get("points"):
        return s["points"]
    pid = "end" if s["role"] == "terminal" else "intro"
    return [{"id": pid, "near": "entry", "who": "any", "beat": s.get("intro", "")}]


def acc_structure(job: dict, q: Queue, d: dict) -> list[dict]:
    p = job["params"]
    prefix = p["prefix"]
    lo, hi = p.get("scenes_range", (3, 5))
    probs: list[dict] = []
    E = lambda where, msg, code="plan": probs.append({"level": "error", "code": code, "where": where, "message": msg})  # noqa: E731
    from .context import corpus
    core = {x["id"]: x["kind"] for x in corpus()}
    defs = {x["id"]: x for x in d["defs"]}
    if len(defs) != len(d["defs"]):
        E("defs", "id определений повторяются")
    chapters = [c["id"] for c in d.get("chapters", [])]
    for x in d["defs"]:
        if not re.fullmatch(re.escape(prefix) + r"[a-z0-9_.\-]{2,60}", x["id"]):
            E(x["id"], f"id должен начинаться с «{prefix}» и состоять из латиницы, цифр, точек и '_'")
        for ln in x.get("links", []):
            if ln not in defs and ln not in core:
                E(x["id"], f"связь «{ln}» не найдена ни в плане, ни в библиотеке")
        if chapters and x.get("chapter") not in chapters:
            E(x["id"], f"глава «{x.get('chapter')}» не объявлена в chapters")
    sids = [s["id"] for s in d["scenes"]]
    if len(sids) != len(set(sids)):
        E("scenes", "id сцен повторяются")
    roles = [s["role"] for s in d["scenes"]]
    if roles.count("start") != 1 or not roles or roles[0] != "start":
        E("scenes", "первая сцена — единственная с ролью start")
    if roles.count("terminal") != 1 or not roles or roles[-1] != "terminal":
        E("scenes", "последняя сцена — единственная с ролью terminal (финал)")
    for s in d["scenes"]:
        if chapters and s.get("chapter") not in chapters:
            E(s["id"], f"глава «{s.get('chapter')}» не объявлена в chapters")
        locs = [o["id"] for o in s["objects"]]
        if len(locs) != len(set(locs)):
            E(s["id"], "id объектов в сцене повторяются")
        for o in s["objects"]:
            k = defs.get(o["def"], {}).get("kind") or core.get(o["def"])
            if k is None:
                E(f"{s['id']}.{o['id']}", f"объект ссылается на «{o['def']}», которого нет ни в плане, ни в библиотеке")
            elif k not in ("world_object", "npc", "enemy"):
                E(f"{s['id']}.{o['id']}", f"на карту ставятся только world_object, npc и enemy, а «{o['def']}» — {k}")
        if s["role"] != "terminal" and not s["objects"]:
            E(s["id"], "в сцене должны быть объекты")
        pts = scene_points(s)
        if len({x["id"] for x in pts}) != len(pts):
            E(s["id"], "id точек повествования в сцене повторяются")
        for x in pts:
            if x["near"] != "entry" and x["near"] not in locs:
                E(f"{s['id']}.{x['id']}", f"точка повествования стоит у «{x['near']}», которого нет в objects сцены")
    flags_set = {f for x in d["defs"] for f in re.findall(r"флаг\s+«?([a-z0-9_.\-]+)", x.get("purpose", ""))}
    for t in d["transitions"]:
        if t["from"] not in sids or t["to"] not in sids:
            E("transitions", f"переход {t['from']}→{t['to']} ссылается на неизвестную сцену")
        if t["requires"] == "quest_done" and defs.get(t["value"], {}).get("kind") != "quest":
            E("transitions", f"переход {t['from']}→{t['to']}: value должен быть id задания из плана")
        if t["requires"] == "flag" and t["value"] not in flags_set and p.get("full"):
            E("transitions", f"переход {t['from']}→{t['to']} требует флаг {t['value']}, но ни одно определение плана "
                             "не говорит в purpose «флаг <имя>», что его ставит")
        if t["requires"] == "has_item" and defs.get(t["value"], {}).get("kind") not in ("world_object", "item"):
            E("transitions", f"переход {t['from']}→{t['to']}: value должен быть id предмета из плана")
        elif t["requires"] == "has_item":
            placed_here = any(o["def"] == t["value"] for s in d["scenes"] for o in s["objects"])
            given = any(t["value"] in x.get("links", []) for x in d["defs"] if x["kind"] in ("dialogue", "quest", "group", "world_object"))
            if not placed_here and not given:
                E("transitions", f"предмет {t['value']} нужен для перехода {t['from']}→{t['to']}, но его негде получить: "
                                 "поставь его в сцену (world_object с действием take) или укажи в links диалога, который его выдаёт")
    reach, frontier = ({sids[0]}, [sids[0]]) if sids else (set(), [])
    while frontier:
        cur = frontier.pop()
        for t in d["transitions"]:
            if t["from"] == cur and t["to"] not in reach:
                reach.add(t["to"])
                frontier.append(t["to"])
    for s in sids:
        if s not in reach:
            E("transitions", f"в сцену {s} не ведёт ни один переход от старта")
    mq = defs.get(d["main_quest"])
    if mq is None or mq["kind"] != "quest":
        E("main_quest", "main_quest — id задания (quest) из defs")
    for n in [x for x in d["defs"] if x["kind"] == "npc"]:
        if not any(defs.get(ln, {}).get("kind") == "dialogue" for ln in n.get("links", [])):
            E(n["id"], "у каждого NPC в links должен быть его диалог (dialogue из defs)")
    terminal = d["scenes"][-1]["id"] if d["scenes"] else None
    for t in d["transitions"]:
        if t["requires"] == "quest_done" and t["value"] == d["main_quest"] and t["to"] != terminal:
            E("transitions", f"переход {t['from']}→{t['to']} требует основное задание, но оно выполняется дальше по "
                             "сюжету: основное задание открывает только переход в финал, здесь поставь none, "
                             "дополнительное задание или предмет")
    given = {ln for x in d["defs"] if x["kind"] in ("dialogue", "group", "world_object") for ln in x.get("links", [])}
    placed = {o["def"] for s in d["scenes"] for o in s["objects"]}
    for x in d["defs"]:
        if x["kind"] in ("world_object", "item", "consumable", "weapon") and x["id"] not in placed | given:
            E(x["id"], "этот предмет нигде не появляется: поставь его в сцену (objects) или укажи в links диалога "
                       "или группы, которые его выдают")
    spawned = {ln for x in d["defs"] if x["kind"] == "encounter" for ln in x.get("links", [])}
    for x in d["defs"]:
        if x["kind"] in ("npc", "enemy") and x["id"] not in placed | spawned:
            E(x["id"], "этот персонаж не поставлен ни в одну сцену и не входит во встречу (encounter)")
    if not lo <= len(d["scenes"]) <= hi:
        E("scenes", f"нужно {lo}–{hi} сцен, включая финальную")
    probs += _texts_ok("plan", [d["title"], d["premise"]] + [x.get("beat", "") for s in d["scenes"] for x in scene_points(s) if x.get("beat")])
    return probs


def done_structure(job: dict, q: Queue, d: dict) -> None:
    reg = registry(q, job["params"]["campaign"])
    reg.data["stages"]["structure"] = d
    reg.save()


ACCEPTORS.update({"adapt_read": acc_read, "adapt_facts": acc_facts, "adapt_structure": acc_structure})
DONE_HOOKS.update({"adapt_facts": done_facts, "adapt_structure": done_structure})


# ------------------------------------------------------------------------------ schemas of the planning stages

def read_schema() -> dict:
    ch = schemas.object_schema({"name": S, "who": S, "traits": S})
    pl = schemas.object_schema({"name": S, "look": S})
    return schemas.object_schema({"events": schemas.str_list(3, 14),
                                  "characters": {"type": "array", "items": ch, "maxItems": 10},
                                  "places": {"type": "array", "items": pl, "maxItems": 8},
                                  "facts": schemas.str_list(2, 14)})


def facts_schema(hi: int = 24, chars: int = 10, locs: int = 8) -> dict:
    ch = schemas.object_schema({"name": S, "role": S, "motive": S, "voice": S})
    loc = schemas.object_schema({"name": S, "look": S})
    fact = schemas.object_schema({"text": S, "parts": {"type": "array", "items": {"type": "integer"}, "minItems": 1,
                                                       "maxItems": 4}})
    return schemas.object_schema({"logline": S, "facts": {"type": "array", "items": fact, "minItems": 6, "maxItems": hi},
                                  "characters": {"type": "array", "items": ch, "minItems": 2, "maxItems": chars},
                                  "locations": {"type": "array", "items": loc, "minItems": 2, "maxItems": locs},
                                  "tone": S})


def structure_schema() -> dict:
    obj = schemas.object_schema({"id": LOCAL, "def": S, "what": S})
    scene = schemas.object_schema({"id": SCENE_ID, "name": S, "role": {"enum": ["start", "story", "encounter", "terminal"]},
                                   "look": S, "size": {"enum": ["small", "medium"]}, "intro": S,
                                   "objects": {"type": "array", "items": obj, "maxItems": 8}})
    tr = schemas.object_schema({"from": SCENE_ID, "to": SCENE_ID,
                                "requires": {"enum": ["none", "quest_done", "has_item", "flag"]}, "value": S})
    df = schemas.object_schema({"id": S, "kind": {"enum": PLAN_KINDS}, "name": S, "purpose": S,
                                "links": schemas.str_list(0, 6)})
    return schemas.object_schema({"title": S, "premise": S, "description": S,
                                  "scenes": {"type": "array", "items": scene, "minItems": 3, "maxItems": 5},
                                  "transitions": {"type": "array", "items": tr, "minItems": 2, "maxItems": 8},
                                  "defs": {"type": "array", "items": df, "minItems": 5, "maxItems": 18},
                                  "main_quest": S})


def points_schema(point_ids: list[str]) -> dict:
    pt = schemas.object_schema({"id": {"enum": point_ids}, "text": S})
    return schemas.object_schema({"points": {"type": "array", "items": pt, "minItems": len(point_ids),
                                             "maxItems": len(point_ids)}})


def acc_points(job: dict, q: Queue, d: dict) -> list[dict]:
    want = set(job["params"]["point_ids"])
    got = [x["id"] for x in d["points"]]
    probs = []
    if set(got) != want or len(got) != len(want):
        probs.append({"level": "error", "code": "points", "where": job["params"]["scene"],
                      "message": f"нужны тексты ровно для точек {sorted(want)}, сейчас {got}"})
    lo, hi = job["params"].get("chars", (120, 900))
    for x in d["points"]:
        probs += [pr.as_dict() for pr in checks.text_problems(x["id"], "text", x["text"])]
        if not lo <= len(x["text"]) <= hi:
            probs.append({"level": "error", "code": "length", "where": x["id"],
                          "message": f"текст {len(x['text'])} символов, нужно {lo}–{hi}"})
    return probs


ACCEPTORS["adapt_points"] = acc_points


@handler("plan")
class GivenPlan(Handler):
    """The campaign plan designed by the architect (a file in the repository) becomes the accepted structure stage:
    the same acceptance as a generated plan, nothing generated."""
    llm = False

    def run(self, job: dict, q: Queue) -> tuple[Any, list[dict]]:
        d = json.loads(Path(job["params"]["path"]).read_text(encoding="utf-8"))
        probs = acc_structure(job, q, d)
        if not [x for x in probs if x["level"] == "error"]:
            done_structure(job, q, d)
        return d, probs


# ------------------------------------------------------------------------------ planning

STRUCTURE_PROMPT = """Спроектируй по этой истории короткое приключение для Table Bound на 1–2 героев (30–45 минут игры).
Правила проекта:
- 3–5 сцен: первая — start, последняя — terminal (финал, без объектов), между ними story/encounter. Сцены — места из истории.
- Переходы между сценами (transitions): from → to. requires: none | quest_done (value — id задания) | has_item (value — id предмета).
  Переход в финал задавай с requires quest_done и value = main_quest.
- defs — новые определения кампании (id начинаются с «{prefix}»), 8–16 шт.: персонажи истории (npc) и у каждого свой
  dialogue (укажи его id в links), задания (quest; основное — main_quest; 1–2 дополнительных), предметы и объекты мира
  (world_object: двери, сундуки, сюжетные вещи; ключ — world_object с portable; группы group: open — ключи к двери,
  fill — содержимое сундука из существующих расходников), противники-нечисть (enemy) при необходимости.
  purpose — что это и как работает в игре (какое действие, какой предмет нужен, что даёт); links — связанные id.
- Основное задание должно выполняться действиями героя: взять предмет (collect), поговорить (dialogue),
  победить (defeat) или открыть/использовать объект (interact).
- В каждой сцене objects — что стоит на карте: id (латиница), def — id из defs (world_object, npc, enemy) или
  существующий объект библиотеки, what — как это выглядит.
- intro — что видят герои, войдя в сцену (2–3 предложения). Не добавляй событий и персонажей, которых нет в истории,
  кроме мелких бытовых деталей. Финал — счастливое возвращение героя, как в тексте."""


def _submitter(q: Queue, cid: str, model: str | None, ids: list[str]):
    def sub(jid: str, kind: str, params: dict, deps: list[str] | None = None, **kw: Any) -> None:
        ids.append(q.submit(_p(jid, cid), kind, params | {"campaign": cid}, model=model,
                            deps=[_p(x, cid) for x in (deps or [])], group=cid, **kw)["id"])
    return sub


def _source_parts(source: Path) -> list[str]:
    text = source.read_text(encoding="utf-8")
    head, _, rest = text.partition("\n\n")
    body = rest if "Источник:" in head else text
    return chunks(body)


def canon_jobs(q: Queue, cid: str, source: Path, model: str | None, full: bool = False) -> list[str]:
    """a-read-N + b-facts: the canon of the story with every fact traced to the parts of the text it comes from."""
    parts = _source_parts(source)
    ids: list[str] = []
    sub = _submitter(q, cid, model, ids)
    lang = ("Текст на английском: отвечай по-русски, имена и названия передавай русской транскрипцией "
            "(одинаково во всех ответах). " if re.search(r"[A-Za-z]{4,}", parts[0][:400]) and not
            re.search(r"[А-Яа-я]{4,}", parts[0][:400]) else "")
    for i, part in enumerate(parts):
        sub(f"a-read-{i + 1}", "json", {"source": part, "schema": read_schema(), "acceptor": "adapt_read",
            "prompt": f"{lang}Это часть {i + 1} из {len(parts)} повести. Выпиши: события по порядку, персонажей (кто такие, "
                      "черты), места (как выглядят), сюжетные факты, важные для игры. Только то, что есть в тексте.",
            "max_tokens": 3500})
    reads = [f"a-read-{i + 1}" for i in range(len(parts))]
    hi, chars, locs = (40, 16, 14) if full else (24, 10, 8)
    sub("b-facts", "json", {"schema": facts_schema(hi, chars, locs), "acceptor": "adapt_facts", "parts": len(parts),
        "facts_range": (12 if full else 6, hi), "use_deps": [_p(r, cid) for r in reads],
        "prompt": f"{lang}Сведи разборы частей (они идут по порядку, часть 1 — первая) в единый канон истории: logline "
                  f"(одно предложение), {'20–36' if full else '8–20'} ключевых сюжетных фактов в порядке событий (без "
                  "противоречий и выдумок; у каждого факта — номера частей, откуда он взят), персонажи (роль, мотив, "
                  "манера речи), локации (как выглядят), tone — интонация и атмосфера рассказа.",
        "max_tokens": 6000 if full else 4000, "timeout": 1200}, reads)
    return ids


def plan_jobs(q: Queue, cid: str, prefix: str, source: Path, model: str | None) -> list[str]:
    ids = canon_jobs(q, cid, source, model)
    sub = _submitter(q, cid, model, ids)
    sub("c-structure", "json", {"schema": structure_schema(), "acceptor": "adapt_structure", "prefix": prefix,
        "context": ["project", "campaign"], "prompt": STRUCTURE_PROMPT.format(prefix=prefix), "max_tokens": 7000,
        "temperature": 0.5, "timeout": 1200}, ["b-facts"])
    return ids


DEF_BRIEF = {
    "objects": "Двери с ключом: states locked/closed/open, unlock с open_group = группа ключа, blocks_movement для locked и "
               "closed. Ключи и сюжетные вещи — portable с действием take. Сундук: container, states closed/open, действие "
               "open, fill_group и fill_count. Действия с объектами (search, read, use, talk) могут ставить флаги (set_flag), "
               "выдавать предметы (give_item), начинать встречу (spawn_encounter) или задание (start_quest); проверка "
               "характеристики (check) — где действие трудное; не делай обязательное действие зависимым от одного броска "
               "без запасного пути (второе действие без проверки или другой способ).",
    "enemies": "Числа — по ориентирам баланса роли. Встреча (encounter) перечисляет своих противников.",
    "story": "Задания выдаются через start_quest в вариантах диалога (или activation initial для основного). Персонажи "
             "говорят своим голосом (см. манеру речи), реплики — по фактам истории. Проверки характеристик (check) в "
             "диалогах — с fail_ops или без них; у важного выбора есть вариант без проверки.\n"
             "Цель задания (objective): collect — взять предмет (target — предмет или объект мира с take), "
             "defeat — победить (target — enemy), interact — действие с объектом мира (target — world_object), "
             "dialogue — поговорить (target — dialogue), flag — флаг, выставленный в диалоге или действием (flag). "
             "Тип visit не используй. Флаги называй ровно так, как в плане.",
}


def build_jobs(q: Queue, cid: str, prefix: str, model: str | None) -> list[str]:
    """Second wave, planned from the accepted structure: definitions by chapter (objects and enemies first, then the
    story of each chapter in order, so links point to accepted ids), narrative texts per scene, maps, art, icons."""
    plan = result(q, _p("c-structure", cid))
    defs = plan["defs"]
    chapters = [c["id"] for c in plan.get("chapters", [])] or [None]
    ids: list[str] = []
    sub = _submitter(q, cid, model, ids)
    scene_name = {s["id"]: s["name"] for s in plan["scenes"]}

    def brief(group: set[str], chapter: str | None) -> str:
        mine = [x for x in defs if x["kind"] in group and (chapter is None or x.get("chapter") == chapter)]
        rows = [f"- {x['id']} ({x['kind']}) «{x['name']}»: {x['purpose']}" +
                (f" Связи: {', '.join(x['links'])}." if x.get("links") else "") for x in mine]
        where = [f"- {o['def']} стоит в сцене «{s['name']}»: {o['what']}" for s in plan["scenes"] for o in s["objects"]
                 if any(o["def"] == x["id"] for x in mine)]
        flow = [f"- {scene_name[t['from']]} → {scene_name[t['to']]}" + ("" if t["requires"] == "none" else
                f" (нужно: {t['requires']} {t['value']})") for t in plan["transitions"]]
        ch = next((c for c in plan.get("chapters", []) if c["id"] == chapter), None)
        head = (f"Глава «{ch['name']}»: {ch['summary']}\n" if ch else "")
        return (head + "Создай определения кампании по плану:\n" + "\n".join(rows) +
                ("\nГде они в игре:\n" + "\n".join(where) if where else "") +
                ("\nПереходы между сценами кампании:\n" + "\n".join(flow) if chapter else ""))

    def planned(group: set[str], chapter: str | None) -> dict[str, str]:
        return {x["id"]: x["kind"] for x in defs if x["kind"] in group and (chapter is None or x.get("chapter") == chapter)}

    def tag(stage: str, ch: str | None) -> str:
        return stage if ch is None else f"{stage}-{ch}"

    prev: list[str] = []                      # every earlier definition job: later chapters may link to them
    for ch in chapters:
        made: list[str] = []
        stage_d = planned(OBJ_KINDS, ch)
        if stage_d:
            sub(tag("d-objects", ch), "defs", {"kinds": sorted(set(stage_d.values())), "count": len(stage_d),
                "prefix": prefix, "planned": stage_d, "examples": 1, "max_tokens": 9000,
                "brief": brief(OBJ_KINDS, ch) + "\n" + DEF_BRIEF["objects"]}, prev)
            made.append(tag("d-objects", ch))
        stage_e = planned(ENEMY_KINDS, ch)
        if stage_e:
            sub(tag("e-enemies", ch), "defs", {"kinds": sorted(set(stage_e.values())), "count": len(stage_e),
                "prefix": prefix, "planned": stage_e, "examples": 1, "max_tokens": 7000,
                "brief": brief(ENEMY_KINDS, ch) + "\n" + DEF_BRIEF["enemies"]}, prev + made)
            made.append(tag("e-enemies", ch))
        stage_f = planned(STORY_KINDS, ch)
        if stage_f:
            sub(tag("f-story", ch), "defs", {"kinds": sorted(set(stage_f.values())), "count": len(stage_f),
                "prefix": prefix, "planned": stage_f, "examples": 1, "max_tokens": 12000, "timeout": 1500,
                "brief": brief(STORY_KINDS, ch) + f"\nОсновное задание кампании — {plan['main_quest']}.\n" + DEF_BRIEF["story"]},
                prev + made)
            made.append(tag("f-story", ch))
        prev += made
    for s in plan["scenes"]:
        pts = scene_points(s)
        objs = {o["id"]: o for o in s["objects"]}
        lines = [f"- {x['id']} (у «{objs[x['near']]['what'] if x['near'] in objs else 'входа'}»; читают "
                 f"{'все' if x.get('who') == 'all' else 'первый подошедший'}): {x['beat']}" for x in pts]
        terminal = s["role"] == "terminal"
        sub(f"g-texts-{s['id']}", "json", {"schema": points_schema([x["id"] for x in pts]), "acceptor": "adapt_points",
            "scene": s["id"], "point_ids": [x["id"] for x in pts], "chars": (160, 1100) if terminal else (120, 800),
            "context": ["campaign"],
            "prompt": f"Сцена «{s['name']}» ({s['look']}). Напиши тексты точек повествования: ведущий зачитывает их, "
                      "когда герои подходят к месту. Второе лицо множественного числа, 2–5 предложений, интонация "
                      "рассказчика оригинала, конкретные детали места; не решай за игроков, не добавляй событий сверх "
                      "черновика. " + ("Это финал: подведи итог выбора героев. " if terminal else "") +
                      "Черновики:\n" + "\n".join(lines),
            "max_tokens": 4000, "temperature": 0.8}, prev)
        exits = [{"id": "entry", "kind": "entry", "where": "вход в локацию"}]
        for t in plan["transitions"]:
            if t["from"] == s["id"]:
                exits.append({"id": f"to_{t['to']}", "kind": "exit", "where": f"выход в «{scene_name[t['to']]}»"})
        cols, rows = SIZES[s["size"]] if s.get("size") else (9, 6) if terminal else SIZES["small"]
        objs_l = [{"id": o["id"], "ref": o["def"], "what": o["what"]} for o in s["objects"]]
        sub(f"h-map-{s['id']}", "map", {"map_id": f"{prefix}map.{s['id']}", "cols": cols, "rows": rows,
            "brief": f"«{s['name']}» — {s['look']}", "objects": objs_l, "points": exits})
        sub(f"i-art-{s['id']}", "svg_map", {"map_job": _p(f"h-map-{s['id']}", cid),
            "theme": f"{s['name']}: {s.get('theme') or s['look']}",
            "labels": {o["id"]: o["what"] for o in s["objects"]}}, [f"h-map-{s['id']}"])
    icon_kinds = ("world_object", "item", "consumable", "weapon", "npc", "enemy") if plan.get("chapters") else ("world_object", "item")
    icons = [x for x in defs if x["kind"] in icon_kinds]
    for x in icons if plan.get("chapters") else icons[:4]:
        sub(f"j-icon-{x['id'].replace('.', '_')}", "svg_icon", {"subject": f"{x['name']} — {x['purpose'][:160]}",
            "note": plan.get("icon_style", "")})
    return ids


# ------------------------------------------------------------------------------ assembly / import / playtest

def _party() -> dict:
    """Who may play an adapted campaign: plans/party.json (1–3 heroes, every core class, the ready heroes)."""
    return json.loads((Path(__file__).parent / "plans" / "party.json").read_text(encoding="utf-8"))


def _has_field(kind: str, field: str) -> bool:
    return field in schemas.CLASSES[kind].model_fields


def _area_near(cell: dict, m: dict) -> list[dict]:
    cols, rows = m["grid"]["cols"], m["grid"]["rows"]
    x0, y0 = max(0, cell["x"] - 1), max(0, cell["y"] - 1)
    return [{"x": x0, "y": y0, "w": min(3, cols - x0), "h": min(3, rows - y0)}]


def assemble(q: Queue, cid: str, prefix: str) -> Path:
    """Deterministic: plan + accepted definitions + maps + texts -> backend-format campaign folder."""
    plan = result(q, _p("c-structure", cid))
    reg_dir = q.root / "campaigns" / cid
    build = reg_dir / "build"
    folder = build / cid
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "maps").mkdir(parents=True)
    defs = json.loads((reg_dir / "defs.json").read_text(encoding="utf-8"))["definitions"]
    for d in defs:
        if _has_field(d["kind"], "campaign_bound"):
            d["campaign_bound"] = True
        if d["kind"] == "dialogue":
            d["universal"] = False
        if d["kind"] == "dialogue":
            _link_dead_nodes(d)
        if d["kind"] == "encounter":
            _tiers_to_increments(d)
        if d["kind"] == "world_object":
            _state_guards(d)
        if d["id"] == plan["main_quest"]:          # the plan decides which quest is the main one
            d["optional"] = False
            d["activation"] = "initial"
    (folder / "defs.json").write_text(json.dumps({"campaign": cid, "definitions": defs}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    by_id = {d["id"]: d for d in defs}
    scenes, texts_out = [], {}
    for s in plan["scenes"]:
        m = _resettle(result(q, _p(f"h-map-{s['id']}", cid)))
        _free_chokepoints(m, {o["id"] for o in m["objects"] if _stands(by_id.get(o["ref"]))})
        cells = {o["id"]: o["cell"] for o in m["objects"]}
        hidden = {o["id"] for o in s["objects"] if o.get("hidden")}
        placements = [{"id": o["id"], "ref": o["ref"], "cell": o["cell"], "pinned": True} |
                      ({"hidden": True} if o["id"] in hidden else {}) for o in m["objects"]]
        m = dict(m, objects=[])
        (folder / "maps" / f"{m['id']}.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        tx = {x["id"]: x["text"] for x in (result(q, _p(f"g-texts-{s['id']}", cid)) or {"points": []})["points"]}
        entry = next(p for p in m["points"] if p["id"] == "entry")["cell"]
        narrative = []
        for x in scene_points(s):
            tid = f"{prefix}{s['id']}.{x['id']}"
            texts_out[tid] = tx.get(x["id"]) or x.get("beat", "")
            pt: dict[str, Any] = {"id": x["id"], "text_id": tid, "who": x.get("who", "any")}
            if s["role"] != "terminal":
                pt["area"] = _area_near(cells.get(x["near"], entry), m)
            narrative.append(pt)
        scene: dict[str, Any] = {"id": s["id"], "map_id": m["id"], "map_version": 1, "name": s["name"],
                                 "role": s["role"] if s["role"] in ("start", "transit", "encounter", "story", "free", "terminal") else "story",
                                 "placements": placements, "narrative": narrative}
        if s["role"] == "terminal":
            scene["outcome"] = "victory"
        scenes.append(scene)
        art = q.out(_p(f"i-art-{s['id']}", cid)) / "map.png"
        if art.is_file():
            (build / "art").mkdir(exist_ok=True)
            shutil.copy(art, build / "art" / f"{s['id']}.png")
    terminal = plan["scenes"][-1]["id"]
    trans = []
    for t in plan["transitions"]:
        cond: dict[str, Any] = {}
        if t["requires"] in ("quest_done", "has_item", "flag"):
            cond = {t["requires"]: t["value"]}
        if t["to"] == terminal:
            cond = {"quest_done": plan["main_quest"]}
        trans.append({"id": f"{t['from']}_to_{t['to']}", "from_scene": t["from"], "from_point": f"to_{t['to']}",
                      "to_scene": t["to"], "to_point": "entry", "condition": cond,
                      "two_way": t.get("two_way", t["to"] != terminal)})
    _spawn_orphan_encounters(defs, scenes, plan)
    _give_orphan_quests(defs, scenes, plan)
    _rest_after_fights(scenes, plan, texts_out, prefix)
    _fit_fights(defs, scenes, plan, folder, prefix)
    party = _party()
    party.update({k: v for k, v in (plan.get("party") or {}).items() if k in ("min_heroes", "max_heroes", "modes")})
    camp = {"id": cid, "name": plan["title"], "description": plan["description"], "premise": plan["premise"],
            "setting": plan.get("setting", "fantasy"), "kind": "story", "prep": "ai" if not plan.get("chapters") else "hybrid",
            "ruleset": "candidate-1", "duration": plan.get("duration", "short"),
            "party": party, "start_scene": plan["scenes"][0]["id"], "start_point": "entry", "seed": plan.get("seed", 404),
            "tags": plan.get("tags", ["ai", "adaptation"]), "texts": texts_out, "scenes": scenes, "transitions": trans,
            "quests": [{"quest": d["id"], "assigned_to": "party"} for d in defs if d["kind"] == "quest"]}
    (folder / "campaign.json").write_text(json.dumps(camp, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "defs.json").write_text(json.dumps({"campaign": cid, "definitions": defs}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return folder


def _tiers_to_increments(d: dict) -> None:
    """Member lines ADD up (every line with min_heroes <= party joins). A model often writes totals per party size
    («3 for one hero, 5 for two»): then two heroes would meet 8. Lines of one enemy whose count grows with
    min_heroes are read as totals and turned into increments (3, +2)."""
    last: dict[str, int] = {}
    for m in sorted(d.get("members", []), key=lambda m: m.get("min_heroes", 1)):
        prev = last.get(m["ref"])
        if prev is not None and m["count"] > prev:
            total = m["count"]
            m["count"] = total - prev
            last[m["ref"]] = total
        else:
            last[m["ref"]] = (prev or 0) + m["count"]
    d["members"] = [m for m in d.get("members", []) if m["count"] > 0]


def _link_dead_nodes(d: dict) -> None:
    """A dialogue node no option leads to is never shown (the model often writes the later part of a talk —
    «when the knife is found, call the council» — and forgets the way into it). The start node gets one more
    answer that leads there; if every answer of that node needs the same condition, so does the way in."""
    by = {n["id"]: n for n in d.get("nodes", [])}
    start = by.get(d.get("start"))
    if start is None:
        return
    seen, todo = set(), [start["id"]]
    while todo:
        nid = todo.pop()
        if nid in seen or nid not in by:
            continue
        seen.add(nid)
        todo += [o["next"] for o in by[nid].get("options", []) if o.get("next")]
    for n in d["nodes"]:
        if n["id"] in seen or not n.get("options"):
            continue
        conds = [json.dumps({k: v for k, v in (o.get("condition") or {}).items() if v}, sort_keys=True)
                 for o in n["options"]]
        cond = json.loads(conds[0]) if len(set(conds)) == 1 else {}
        start["options"].insert(max(0, len(start["options"]) - 1),
                                {"id": f"to_{n['id']}"[:64], "text": "Поговорить о другом", "condition": cond,
                                 "ops": [], "next": n["id"]})


def _state_guards(d: dict) -> None:
    """An action offered in every state (empty from_states) contradicts itself: «open» an open chest (and get its
    gift again), «unlock» what is already open. Such an action is offered only where it changes something: not in
    its own target state, and a lock is not worked once the thing is open."""
    states = d.get("states") or []
    opened = {i["to_state"] for i in d.get("interactions", []) if i["action"] == "open" and i.get("to_state")}
    for i in d.get("interactions", []):
        if i.get("from_states") or not i.get("to_state") or len(states) < 2:
            continue
        skip = {i["to_state"]} | (opened if i["action"] in ("unlock", "pick_lock", "force") else set())
        i["from_states"] = [x for x in states if x not in skip] or [x for x in states if x != i["to_state"]]


def _stands(d: dict | None) -> bool:
    """A character, or an object that blocks movement in its initial state, occupies its cell for walking."""
    if not d:
        return False
    if d["kind"] in ("npc", "enemy"):
        return True
    return bool((d.get("blocks_movement") or {}).get(d.get("initial_state") or "default"))


def _free_chokepoints(m: dict, standing: set[str]) -> list[str]:
    """Nobody may stand where they cut the map. A standing figure (a character, a blocking object) whose cell,
    taken as a wall, cuts any other floor off the entry is moved (in place) to the nearest free cell where it
    cuts nothing. A model happily puts the water spirit in the only corridor to the finale. Returns ids moved."""
    from .tasks import _bfs
    entry = next(p["cell"] for p in m["points"] if p["kind"] == "entry")
    start = (entry["x"], entry["y"])
    base = _bfs(m["blocked"], start)

    def cuts(c: tuple[int, int]) -> bool:
        mask = ["".join("#" if (x, y) == c else ch for x, ch in enumerate(r)) for y, r in enumerate(m["blocked"])]
        return len(_bfs(mask, start)) < len(base) - 1

    taken = {(o["cell"]["x"], o["cell"]["y"]) for o in m["objects"] if o.get("cell")}
    taken |= {(p["cell"]["x"], p["cell"]["y"]) for p in m["points"] if p.get("cell")}
    moved: list[str] = []
    for o in m["objects"]:
        if o["id"] not in standing or not o.get("cell"):
            continue
        here = (o["cell"]["x"], o["cell"]["y"])
        if here != start and not cuts(here):
            continue
        for c in sorted(base - taken - {start}, key=lambda c: (max(abs(c[0] - here[0]), abs(c[1] - here[1])), c)):
            if not cuts(c):
                o["cell"] = {"x": c[0], "y": c[1]}
                taken = (taken - {here}) | {c}
                moved.append(o["id"])
                break
    return moved


def _resettle(m: dict) -> dict:
    """Maps accepted before the movement rule learnt corners may hide a pocket only a corner-cut reaches:
    settle points/objects on floor the game can walk to and wall the pockets off (pure geometry, no model)."""
    from .tasks import seal, settle
    m = json.loads(json.dumps(m))
    entry = next(p["cell"] for p in m["points"] if p["kind"] == "entry")
    settle(m["blocked"], m["points"], m["objects"], m["id"])
    m["blocked"] = seal(m["blocked"], (entry["x"], entry["y"]))
    return m


def _ops_start(x: Any, qid: str) -> bool:
    """True if an op anywhere inside `x` (definition, trigger…) starts quest `qid`."""
    if isinstance(x, dict):
        if x.get("op") == "start_quest" and x.get("quest") == qid:
            return True
        return any(_ops_start(v, qid) for v in x.values())
    if isinstance(x, list):
        return any(_ops_start(v, qid) for v in x)
    return False


def _spawn_orphan_encounters(defs: list[dict], scenes: list[dict], plan: dict) -> None:
    """An encounter nothing spawns never happens, and a «defeat N» quest on its enemies can never be done.
    It starts when the heroes enter the scene where one of its enemies already stands, else the encounter
    scene of its chapter."""
    role = {s["id"]: s["role"] for s in plan["scenes"]}
    chapter_of = {s["id"]: s.get("chapter") for s in plan["scenes"]}
    plan_def = {d["id"]: d for d in plan.get("defs", [])}
    for d in defs:
        if d["kind"] != "encounter":
            continue
        eid = d["id"]
        spawned = lambda x: json.dumps(x, ensure_ascii=False).count(f'"encounter": "{eid}"') > 0  # noqa: E731
        if any(spawned(x) for x in defs if x is not d) or any(spawned(sc.get("triggers", [])) for sc in scenes):
            continue
        members = {m.get("ref") for m in d.get("members", [])}
        where = next((sc["id"] for sc in scenes if any(pl["ref"] in members for pl in sc["placements"])), None)
        if where is None:
            ch = (plan_def.get(eid) or {}).get("chapter")
            where = next((sid for sid, r in role.items() if r == "encounter" and chapter_of[sid] == ch), None)
        if where is None:
            continue
        scene = next(sc for sc in scenes if sc["id"] == where)
        scene.setdefault("triggers", []).append({"id": f"spawn_{eid.rsplit('.', 1)[-1]}"[:64], "source": "scene_enter",
                                                 "ops": [{"op": "spawn_encounter", "encounter": eid}], "once": True})


# The engine does not scale a placed enemy by party size: a campaign playable alone keeps its strongest
# enemies beatable by one hero (explorer: a lone 20-HP veteran beats a 36/5 boss in 4 of 6 seeds, 55/7: 1 of 3).
SOLO_CAP = {"boss": {"hp": 36, "damage": 5}, "elite": {"hp": 28, "damage": 5}}


def _solo_cap(role: str) -> dict | None:
    """The engine's EASY tier of the role (autobalance: x0.67 health, -1 damage), never above SOLO_CAP: the base
    line of a fight is written for one hero, bigger parties get the encounter lines with min_heroes >= 2.
    Measured with tools/balance/campaigns.py (docs/BALANCE.md)."""
    from app.game.autobalance import ENEMY_TIERS, ROLE_TEMPLATES
    t = ROLE_TEMPLATES.get(role)
    if t is None:
        return SOLO_CAP.get(role)
    _, ddmg, khp = ENEMY_TIERS["easy"]
    cap = {"hp": max(1, round(t["hp"] * khp)), "damage": max(1, t["damage"] + ddmg)}
    if role in SOLO_CAP:
        cap = {k: min(v, SOLO_CAP[role][k]) for k, v in cap.items()}
    return cap


def _fit_fights(defs: list[dict], scenes: list[dict], plan: dict, folder: Path, prefix: str) -> None:
    """Fights must be possible on the real engine:
    - a campaign spawns only its own encounters (a library «skeleton volley» in a serpent story is dropped);
    - an encounter spawned by a scene's trigger fits the scene's spawn capacity for the largest allowed party
      (the engine refuses a spawn over the cap — every time, silently for the players);
    - a «defeat N» quest asks for no more of an enemy than a lone hero can meet (placed + spawned for one)."""
    from app.game import rules as rules_mod
    from app.game.world import MapDef
    cap_rules = rules_mod.load("candidate-1").capacity
    by = {d["id"]: d for d in defs}
    for d in defs:
        for holder in _op_lists(d):
            holder[:] = [o for o in holder if not (o.get("op") == "spawn_encounter" and not o["encounter"].startswith(prefix))
                         and not (o.get("op") == "start_quest" and not o["quest"].startswith(prefix))]
    max_party = int((plan.get("party") or {}).get("max_heroes", 3))
    met: dict[str, int] = {}
    for sc in scenes:
        m = MapDef.model_validate(json.loads((folder / "maps" / f"{sc['map_id']}.json").read_text(encoding="utf-8")))
        cap = max(2, int(m.free_cells() // cap_rules.cells_per_enemy))
        for pl in sc["placements"]:
            met[pl["ref"]] = met.get(pl["ref"], 0) + 1
        for t in sc.get("triggers", []):
            for o in t["ops"]:
                enc = by.get(o.get("encounter", ""))
                if o.get("op") != "spawn_encounter" or enc is None:
                    continue
                lines = sorted(enc["members"], key=lambda x: x.get("min_heroes", 1))
                while sum(x["count"] for x in lines if x.get("min_heroes", 1) <= max_party) > cap:
                    top = lines[-1]
                    top["count"] -= 1
                    if top["count"] <= 0 and len(lines) > 1:
                        lines.pop()
                    elif top["count"] <= 0:
                        top["count"] = 1
                        break
                enc["members"] = lines
                for x in lines:
                    if x.get("min_heroes", 1) <= 1:
                        met[x["ref"]] = met.get(x["ref"], 0) + x["count"]
    if int((plan.get("party") or {}).get("min_heroes", 1)) <= 1:
        for d in defs:
            cap = _solo_cap(d.get("role", "")) if d["kind"] == "enemy" else None
            if cap:
                b = d["body"]
                b["hp"] = min(b.get("hp", cap["hp"]), cap["hp"])
                for a in b.get("attacks", []):
                    a["damage"] = min(a.get("damage", cap["damage"]), cap["damage"])
    for d in defs:
        ob = d.get("objective") or {}
        if d["kind"] == "quest" and ob.get("type") == "defeat" and ob.get("target") in met:
            ob["count"] = max(1, min(ob.get("count", 1), met[ob["target"]]))


def _op_lists(x: Any):
    """Every list of ops inside a definition (interactions, options, rewards…)."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("ops", "fail_ops", "rewards") and isinstance(v, list):
                yield v
            else:
                yield from _op_lists(v)
    elif isinstance(x, list):
        for v in x:
            yield from _op_lists(v)


REST_HEAL = 15


def _rest_after_fights(scenes: list[dict], plan: dict, texts: dict, prefix: str) -> None:
    """A long story is a chain of fights; a small party (or one hero) cannot carry every wound to the end. After
    an encounter scene was entered, the first time the heroes step into any neighbouring scene (either way
    through a two-way passage) they catch their breath: the party heals REST_HEAL and the narrator says so.
    The rest waits for the fight: entering the neighbour before it does not spend it. No rest in the finale."""
    role = {s["id"]: s["role"] for s in plan["scenes"]}
    near: dict[str, set[str]] = {}
    for t in plan["transitions"]:
        pairs = [(t["from"], t["to"])] + ([(t["to"], t["from"])] if t.get("two_way", True) else [])
        for a, b in pairs:
            if role.get(a) == "encounter" and role.get(b) != "terminal":
                near.setdefault(b, set()).add(a)
    flag = lambda e: f"{prefix.rstrip('.').replace('.', '_')}_fought_{e}"  # noqa: E731
    by = {sc["id"]: sc for sc in scenes}
    for e in sorted({x for v in near.values() for x in v}):
        if e in by:
            by[e].setdefault("triggers", []).append({"id": "fight_marked", "source": "scene_enter", "once": True,
                                                     "ops": [{"op": "set_flag", "flag": flag(e), "value": True}]})
    for sc in scenes:
        for e in sorted(near.get(sc["id"], ())):
            tid = f"{prefix}{sc['id']}.rest_{e}"
            texts[tid] = "Короткая передышка: вы перевязываете раны, переводите дух и проверяете оружие."
            sc.setdefault("triggers", []).append({"id": f"rest_{e}", "source": "scene_enter", "once": True,
                                                  "condition": {"flag": flag(e)},
                                                  "ops": [{"op": "heal", "amount": REST_HEAL, "target": "party"},
                                                          {"op": "narrate", "text_id": tid}]})


def _give_orphan_quests(defs: list[dict], scenes: list[dict], plan: dict) -> None:
    """A quest activated «by a trigger» that nothing starts can never be done, and a passage that needs it is
    shut for good. The model often describes where a quest is given but forgets the start_quest op; the
    place is mechanical: the scene a quest_done transition leaves from, else the scene where the target
    stands, else the first scene of the quest's chapter. The quest is given when the heroes enter it."""
    encounters = {d["id"]: json.dumps(d, ensure_ascii=False) for d in defs if d["kind"] == "encounter"}
    chapter_first = {}
    for s in plan["scenes"]:
        chapter_first.setdefault(s.get("chapter"), s["id"])
    plan_def = {d["id"]: d for d in plan.get("defs", [])}
    for d in defs:
        if d["kind"] != "quest" or d.get("activation", "trigger") != "trigger":
            continue
        qid = d["id"]
        if any(_ops_start(x, qid) for x in defs if x is not d) or any(_ops_start(sc.get("triggers", []), qid) for sc in scenes):
            continue
        target = (d.get("objective") or {}).get("target")
        where = next((t["from"] for t in plan["transitions"] if t["requires"] == "quest_done" and t["value"] == qid), None)
        if where is None and target:
            where = next((sc["id"] for sc in scenes if any(pl["ref"] == target for pl in sc["placements"])), None)
            if where is None:                         # an enemy that comes with an encounter placed somewhere
                encs = {e for e, body in encounters.items() if target in body}
                where = next((sc["id"] for sc in scenes if any(pl["ref"] in encs for pl in sc["placements"])
                              or any(o.get("encounter") in encs for t in sc.get("triggers", []) for o in t["ops"])), None)
        if where is None:
            where = chapter_first.get((plan_def.get(qid) or {}).get("chapter")) or plan["scenes"][0]["id"]
        scene = next(sc for sc in scenes if sc["id"] == where)
        scene.setdefault("triggers", []).append({"id": f"give_{qid.rsplit('.', 1)[-1]}"[:64], "source": "scene_enter",
                                                 "ops": [{"op": "start_quest", "quest": qid}], "once": True})


def validate_folder(folder: Path) -> list[dict]:
    from app.game.builtin_campaigns import BuiltinError, load_builtin, validate_builtin
    try:
        b = load_builtin(folder.name, folder.parent)
        issues = validate_builtin(b)
    except (BuiltinError, ValueError) as e:
        return [{"level": "error", "code": "load", "where": folder.name, "scene": None, "message": str(e)[:400]}]
    return [{"level": i.level, "code": i.code, "where": i.ref or i.scene or "", "scene": i.scene, "message": i.message}
            for i in issues if i.level in ("error", "warning")]


@handler("assemble")
class Assemble(Handler):
    llm = False

    def run(self, job: dict, q: Queue) -> tuple[Any, list[dict]]:
        p = job["params"]
        folder = assemble(q, p["campaign"], p["prefix"])
        issues = validate_folder(folder)
        # the assembly itself succeeds; its findings drive the repair stage (never a silent pass)
        return {"folder": str(folder), "errors": [i for i in issues if i["level"] == "error"],
                "warnings": [i for i in issues if i["level"] == "warning"]}, []


@handler("import_play")
class ImportPlay(Handler):
    """Install into a scratch store -> export a game package -> strict import into a FRESH game store (with the
    built-in content) -> publish -> the explorer plays the published version. No victory = the stage fails."""
    llm = False

    def run(self, job: dict, q: Queue) -> tuple[Any, list[dict]]:
        from app.game.builtin_campaigns import install_builtin
        from app.game.world import CampaignVersion
        from app.store.campaigns import Campaigns
        from app.store.db import open_store
        from app.store.transfer import Exporter, Importer
        from . import playtest

        p = job["params"]
        cid = p["campaign"]
        folder = Path(p["folder"])
        out = q.out(job["id"])
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            scratch = open_store(Path(td) / "scratch", seed=True)
            try:
                rep = install_builtin(scratch, [cid], root=folder.parent)
                entry = rep["campaigns"][cid]
                if entry.get("error"):
                    return rep, [{"level": "error", "code": "install", "where": cid, "message": entry.get("message", "")}]
                pkg, warnings = Exporter(scratch).export_campaign(cid)
            finally:
                scratch.close()
        (out / f"{cid}.tablebound.zip").write_bytes(pkg)
        game_dir = q.root / "campaigns" / cid / "game-data"
        if game_dir.exists():
            shutil.rmtree(game_dir)
        game = open_store(game_dir, builtin=True)       # a fresh store exactly as the application creates it
        try:
            imp = Importer(game).import_package(pkg)
            camps = Campaigns(game)
            if not camps.versions(cid):
                camps.publish(cid)
            ver = camps.get_version(cid, camps.versions(cid)[-1]["version"])
        finally:
            game.close()
        version = CampaignVersion.model_validate(ver)
        runs = []
        for tmpl in p.get("templates", ["hero_template.warrior.veteran", "hero_template.ranger.pathfinder"]):
            runs += playtest.play(version, tmpl, seeds=range(1, 4))
        wins = sum(1 for r in runs if r["outcome"] == "victory")
        res = {"package": str(out / f"{cid}.tablebound.zip"), "package_bytes": len(pkg), "export_warnings": warnings,
               "import": {k: (len(v) if isinstance(v, list) else v) for k, v in imp.items()}, "game_data": str(game_dir), "runs": runs, "victories": wins, "of": len(runs)}
        probs = []
        if wins == 0:
            r = runs[0]
            probs.append({"level": "error", "code": "not_finished", "where": cid,
                          "message": f"автопрохождение не дошло до победы ({r.get('error') or r.get('outcome')}); "
                                     f"герой побывал в сценах {r.get('scenes')}, задания: {r.get('quests')}; "
                                     f"последние действия: {'; '.join(str(x) for x in r.get('steps', [])[-6:])}"[:900]})
        return res, probs


STRUCTURAL = {"no_terminal_reachable", "quest_unreachable", "transition_unreachable", "scene_unreachable"}


def repair_job(q: Queue, cid: str, rnd: int, issues: list[dict], model: str | None) -> str:
    """Rework the campaign definitions the engine's validation names (errors and warnings) and everything that
    references them; a broken story flow (the finale cannot be reached) reworks all dialogues and quests."""
    defs = json.loads((q.root / "campaigns" / cid / "defs.json").read_text(encoding="utf-8"))["definitions"]
    by = {d["id"]: d for d in defs}
    plan = result(q, _p("c-structure", cid))
    placement_ref = {(s["id"], o["id"]): o["def"] for s in plan["scenes"] for o in s["objects"]}
    named: list[str] = []
    for e in issues:
        ref = placement_ref.get((e.get("scene"), e.get("where")), e.get("where") or "")
        if ref in by and ref not in named:
            named.append(ref)
    blamed = list(named)
    for d in defs:                                   # whoever references a named definition (a dialogue starting it, ...)
        text = json.dumps(d, ensure_ascii=False)
        if d["id"] not in blamed and any(f'"{i}"' in text for i in named):
            blamed.append(d["id"])
    if any(e.get("code") in STRUCTURAL for e in issues if e["level"] == "error"):
        blamed += [d["id"] for d in defs if d["kind"] in ("dialogue", "quest") and d["id"] not in blamed]
    if not blamed:
        blamed = [d["id"] for d in defs if d["kind"] in ("dialogue", "world_object", "quest")]
    blamed = blamed[:10]
    kinds = sorted({by[i]["kind"] for i in blamed})
    flow = "\n".join(f"- {t['from']} → {t['to']}" + ("" if t["requires"] == "none" else f" (нужно: {t['requires']} {t['value']})")
                     for t in plan["transitions"])
    where = "\n".join(f"- {s['id']}: " + ", ".join(f"{o['def']}" for o in s["objects"]) for s in plan["scenes"])
    lines = [f"- [{'ошибка' if e['level'] == 'error' else 'предупреждение'}] {e['where']}: {e['message']}" for e in issues[:20]]
    brief = ("Полная проверка кампании движком нашла проблемы:\n" + "\n".join(lines) +
             f"\nПереходы между сценами:\n{flow}\nЧто стоит на картах:\n{where}\n"
             f"Переход в финал открывается, когда выполнено основное задание {plan['main_quest']} (оно активно с начала). "
             "Герой должен суметь пройти всю цепочку только тем, что есть на картах и что выдают диалоги: каждое условие "
             "(has_item, flag, quest_done) должно где-то выполняться — предмет лежит на карте или выдаётся give_item, флаг "
             "ставит set_flag, задание выдаёт start_quest. Убери условия, которые нечем выполнить. "
             "Исправь перечисленные определения так, чтобы проблемы ушли. Не меняй id и вид; смысл истории сохрани.")
    jid = _p(f"l-repair-{rnd}", cid)
    q.submit(jid, "defs", {"kinds": kinds, "count": len(blamed), "rework": blamed, "campaign": cid, "examples": 1,
                           "brief": brief, "max_tokens": 10000}, model=model, group=cid)
    return jid


# ------------------------------------------------------------------------------ driver

def _done(q: Queue, jid: str) -> bool:
    j = q.get(jid)
    return bool(j) and j["status"] == "done"


def _failed(q: Queue, cid: str) -> list[str]:
    return [j["id"] for j in q.all() if j.get("group") == cid and j["status"] in ("failed", "cancelled")]


def run(cid: str, prefix: str, source: Path, model: str | None, max_repairs: int = 2, plan: Path | None = None) -> dict:
    """Idempotent: re-running continues from the first unfinished stage (accepted results are reused). With `plan`
    the structure is the architect's plan file (full campaign: chapters, narrative points); else it is generated."""
    q = Queue()
    t0 = time.time()
    for j in q.all():                       # a new run is a new try for what failed; accepted results stay
        if j.get("group") == cid and j["status"] in ("failed", "cancelled"):
            q.retry(j["id"])
    if plan is None:
        plan_jobs(q, cid, prefix, source, model)
    else:
        ids = canon_jobs(q, cid, source, model, full=True)
        _submitter(q, cid, None, ids)("c-structure", "plan", {"path": str(plan), "prefix": prefix,
                                                               "scenes_range": (4, 12), "full": True}, ["b-facts"])
    jobs.work(q, group=cid, idle_exit=2.0)
    if not _done(q, _p("c-structure", cid)):
        return {"status": "failed", "stage": "planning", "failed": _failed(q, cid)}
    build_jobs(q, cid, prefix, model)
    jobs.work(q, group=cid, idle_exit=2.0)
    failed = _failed(q, cid)
    bad = [j for j in failed if "--j-icon-" not in j]     # an icon is decoration: the campaign plays without it
    if bad:
        return {"status": "failed", "stage": "generation", "failed": bad}
    if failed:
        print(json.dumps({"warning": "icons failed, the campaign is built without them", "jobs": failed},
                         ensure_ascii=False), flush=True)
    rnd = 0                                      # resume after the rounds a previous run already finished
    while _done(q, _p(f"l-repair-{rnd}", cid)):
        rnd += 1
    last = rnd + max_repairs
    while True:
        aid = _p(f"k-assemble-{rnd}", cid)
        q.submit(aid, "assemble", {"campaign": cid, "prefix": prefix}, group=cid,
                 deps=[_p(f"l-repair-{rnd - 1}", cid)] if rnd else [])
        jobs.work(q, group=cid, idle_exit=2.0)
        rep = result(q, aid) or {}
        issues = rep.get("errors", [{"level": "error", "where": cid, "message": "сборка не выполнена"}])
        stage = "validation"
        if not issues:
            ip = _p(f"m-import-play-{rnd}", cid)
            q.submit(ip, "import_play", {"campaign": cid, "folder": rep["folder"]}, group=cid, max_attempts=1,
                     deps=[aid])
            jobs.work(q, group=cid, idle_exit=2.0)
            res = result(q, ip)
            if res and res.get("victories"):
                return {"status": "done", "stage": "import_play", "minutes": round((time.time() - t0) / 60, 1),
                        "folder": rep["folder"], "rounds": rnd, "victories": res["victories"], "of": res["of"],
                        "package": res["package"], "game_data": res["game_data"]}
            job = q.get(ip) or {}
            issues = (job.get("attempts") or [{}])[-1].get("problems") or [{"level": "error", "where": cid,
                                                                              "message": job.get("error", "импорт не выполнен")}]
            stage = "import_play"
        if rnd >= last:
            return {"status": "failed", "stage": stage, "rounds": rnd, "errors": issues[:20]}
        repair_job(q, cid, rnd, issues + rep.get("warnings", []), model)
        jobs.work(q, group=cid, idle_exit=2.0)
        if not _done(q, _p(f"l-repair-{rnd}", cid)):
            return {"status": "failed", "stage": "repair", "rounds": rnd, "errors": issues[:20]}
        rnd += 1


def status(cid: str) -> list[dict]:
    q = Queue()
    return [{"id": j["id"].split("--", 1)[1], "status": j["status"], "attempts": len(j["attempts"]),
             "first_try": j.get("first_try"), "wall_s": round(sum(a.get("wall_s", 0) for a in j["attempts"]), 1)}
            for j in q.all() if j.get("group") == cid]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.llm adapt")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("run")
    s.add_argument("--source", required=True)
    s.add_argument("--campaign", required=True)
    s.add_argument("--prefix", required=True)
    s.add_argument("--model")
    s = sub.add_parser("full", help="a full campaign from the architect's plan file (tools/llm/plans/<id>.json)")
    s.add_argument("--source", required=True)
    s.add_argument("--plan", required=True)
    s.add_argument("--campaign", required=True)
    s.add_argument("--prefix", required=True)
    s.add_argument("--model")
    s.add_argument("--repairs", type=int, default=3)
    s = sub.add_parser("canon", help="only the canon stages (a-read, b-facts) of a full campaign; the plan is designed separately")
    s.add_argument("--source", required=True)
    s.add_argument("--campaign", required=True)
    s.add_argument("--model")
    s = sub.add_parser("status")
    s.add_argument("--campaign", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "full":
        res = run(a.campaign, a.prefix, Path(a.source).resolve(), a.model, max_repairs=a.repairs, plan=Path(a.plan).resolve())
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res["status"] == "done" else 1
    if a.cmd == "canon":
        q = Queue()
        print(canon_jobs(q, a.campaign, Path(a.source).resolve(), a.model, full=True))
        return 0
    if a.cmd == "run":
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", a.campaign) or not re.fullmatch(r"[a-z][a-z0-9]{0,8}\.", a.prefix):
            print("campaign: [a-z][a-z0-9_]*, prefix: a short latin word with a trailing dot (e.g. 'pg.')")
            return 2
        res = run(a.campaign, a.prefix, Path(a.source).resolve(), a.model)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        runtime.stop()
        return 0 if res["status"] == "done" else 1
    for r in status(a.campaign):
        print(r)
    return 0
