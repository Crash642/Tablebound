"""Staged adaptation of a literary text into a playable Tablebound campaign (T08), driven through the job queue.

    python -m tools.llm adapt run --source tools/llm/sources/<text>.txt --campaign <id> --prefix <p>. [--model M]
    python -m tools.llm adapt status --campaign <id>

Stages (each a queue job; a stage sees only the accepted results it needs and the campaign registry):
  a-read-N     analysis of one chunk of the text (events, characters, places, facts)
  b-facts      merged canonical facts, characters and locations  -> registry (source of truth)
  c-structure  game design: scenes, transitions, planned definitions with purposes and links, main quest
  d-objects    world objects / groups / items                    (planned ids)
  e-enemies    enemies and encounters                            (planned ids)
  f-story      NPCs, dialogues, quests                           (planned ids; may reference d/e)
  g-texts      scene intros and the ending in the source's voice
  h-map-S      map geometry of scene S (fixed entry/exit points, every planned object on a floor cell)
  i-art-S      SVG drawing of scene S that agrees with the mask   (visual layer, rendered to PNG)
  j-icon-X     icons of story objects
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
    probs = _texts_ok("facts", d["facts"] + [d["logline"]])
    if not 6 <= len(d["facts"]) <= 24:
        probs.append({"level": "error", "code": "facts_count", "where": "facts", "message": "нужно 6–24 факта"})
    return probs


def done_facts(job: dict, q: Queue, d: dict) -> None:
    reg = registry(q, job["params"]["campaign"])
    reg.data["facts"] = d["facts"]
    reg.data["characters"] = d["characters"]
    reg.data["locations"] = d["locations"]
    reg.data["logline"] = d["logline"]
    reg.data["tone"] = d["tone"]
    reg.save()


def acc_structure(job: dict, q: Queue, d: dict) -> list[dict]:
    p = job["params"]
    prefix = p["prefix"]
    probs: list[dict] = []
    E = lambda where, msg, code="plan": probs.append({"level": "error", "code": code, "where": where, "message": msg})  # noqa: E731
    from .context import corpus
    core = {x["id"]: x["kind"] for x in corpus()}
    defs = {x["id"]: x for x in d["defs"]}
    if len(defs) != len(d["defs"]):
        E("defs", "id определений повторяются")
    for x in d["defs"]:
        if not re.fullmatch(re.escape(prefix) + r"[a-z0-9_.\-]{2,60}", x["id"]):
            E(x["id"], f"id должен начинаться с «{prefix}» и состоять из латиницы, цифр, точек и '_'")
        for ln in x.get("links", []):
            if ln not in defs and ln not in core:
                E(x["id"], f"связь «{ln}» не найдена ни в плане, ни в библиотеке")
    sids = [s["id"] for s in d["scenes"]]
    if len(sids) != len(set(sids)):
        E("scenes", "id сцен повторяются")
    roles = [s["role"] for s in d["scenes"]]
    if roles.count("start") != 1 or not roles or roles[0] != "start":
        E("scenes", "первая сцена — единственная с ролью start")
    if roles.count("terminal") != 1 or not roles or roles[-1] != "terminal":
        E("scenes", "последняя сцена — единственная с ролью terminal (финал)")
    for s in d["scenes"]:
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
    for t in d["transitions"]:
        if t["from"] not in sids or t["to"] not in sids:
            E("transitions", f"переход {t['from']}→{t['to']} ссылается на неизвестную сцену")
        if t["requires"] == "quest_done" and defs.get(t["value"], {}).get("kind") != "quest":
            E("transitions", f"переход {t['from']}→{t['to']}: value должен быть id задания из плана")
        if t["requires"] == "has_item" and defs.get(t["value"], {}).get("kind") not in ("world_object", "item"):
            E("transitions", f"переход {t['from']}→{t['to']}: value должен быть id предмета из плана")
        elif t["requires"] == "has_item":
            placed_here = any(o["def"] == t["value"] for s in d["scenes"] for o in s["objects"])
            given = any(t["value"] in x.get("links", []) for x in d["defs"] if x["kind"] in ("dialogue", "quest", "group"))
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
    given = {ln for x in d["defs"] if x["kind"] in ("dialogue", "group") for ln in x.get("links", [])}
    placed = {o["def"] for s in d["scenes"] for o in s["objects"]}
    for x in d["defs"]:
        if x["kind"] in ("world_object", "item", "consumable", "weapon") and x["id"] not in placed | given:
            E(x["id"], "этот предмет нигде не появляется: поставь его в сцену (objects) или укажи в links диалога "
                       "или группы, которые его выдают")
    for x in d["defs"]:
        if x["kind"] in ("npc", "enemy") and x["id"] not in placed:
            E(x["id"], "этот персонаж не поставлен ни в одну сцену")
    if not 3 <= len(d["scenes"]) <= 5:
        E("scenes", "нужно 3–5 сцен, включая финальную")
    probs += _texts_ok("plan", [d["title"], d["premise"]] + [s["intro"] for s in d["scenes"]])
    return probs


def done_structure(job: dict, q: Queue, d: dict) -> None:
    reg = registry(q, job["params"]["campaign"])
    reg.data["stages"]["structure"] = d
    reg.save()


def acc_texts(job: dict, q: Queue, d: dict) -> list[dict]:
    plan = result(q, _p("c-structure", job["params"]["campaign"]))
    want = {s["id"] for s in plan["scenes"]}
    probs = []
    got = {t["scene"] for t in d["scenes"]}
    if got != want:
        probs.append({"level": "error", "code": "scenes", "where": "scenes",
                      "message": f"нужны тексты ровно для сцен {sorted(want)}, сейчас {sorted(got)}"})
    for t in d["scenes"] + [{"scene": "ending", "text": d["ending"]}]:
        probs += [p.as_dict() for p in checks.text_problems(t["scene"], "text", t["text"])]
        if not 120 <= len(t["text"]) <= 900:
            probs.append({"level": "error", "code": "length", "where": t["scene"],
                          "message": f"текст {len(t['text'])} символов, нужно 120–900"})
    return probs


ACCEPTORS.update({"adapt_read": acc_read, "adapt_facts": acc_facts, "adapt_structure": acc_structure,
                  "adapt_texts": acc_texts})
DONE_HOOKS.update({"adapt_facts": done_facts, "adapt_structure": done_structure})


# ------------------------------------------------------------------------------ schemas of the planning stages

def read_schema() -> dict:
    ch = schemas.object_schema({"name": S, "who": S, "traits": S})
    pl = schemas.object_schema({"name": S, "look": S})
    return schemas.object_schema({"events": schemas.str_list(3, 14),
                                  "characters": {"type": "array", "items": ch, "maxItems": 10},
                                  "places": {"type": "array", "items": pl, "maxItems": 8},
                                  "facts": schemas.str_list(2, 14)})


def facts_schema() -> dict:
    ch = schemas.object_schema({"name": S, "role": S, "motive": S, "voice": S})
    loc = schemas.object_schema({"name": S, "look": S})
    return schemas.object_schema({"logline": S, "facts": schemas.str_list(6, 24),
                                  "characters": {"type": "array", "items": ch, "minItems": 2, "maxItems": 10},
                                  "locations": {"type": "array", "items": loc, "minItems": 2, "maxItems": 8},
                                  "tone": S})


def structure_schema() -> dict:
    obj = schemas.object_schema({"id": LOCAL, "def": S, "what": S})
    scene = schemas.object_schema({"id": SCENE_ID, "name": S, "role": {"enum": ["start", "story", "encounter", "terminal"]},
                                   "look": S, "size": {"enum": ["small", "medium"]}, "intro": S,
                                   "objects": {"type": "array", "items": obj, "maxItems": 8}})
    tr = schemas.object_schema({"from": SCENE_ID, "to": SCENE_ID,
                                "requires": {"enum": ["none", "quest_done", "has_item"]}, "value": S})
    df = schemas.object_schema({"id": S, "kind": {"enum": PLAN_KINDS}, "name": S, "purpose": S,
                                "links": schemas.str_list(0, 6)})
    return schemas.object_schema({"title": S, "premise": S, "description": S,
                                  "scenes": {"type": "array", "items": scene, "minItems": 3, "maxItems": 5},
                                  "transitions": {"type": "array", "items": tr, "minItems": 2, "maxItems": 8},
                                  "defs": {"type": "array", "items": df, "minItems": 5, "maxItems": 18},
                                  "main_quest": S})


def texts_schema(scene_ids: list[str]) -> dict:
    sc = schemas.object_schema({"scene": {"enum": scene_ids}, "text": S})
    return schemas.object_schema({"scenes": {"type": "array", "items": sc, "minItems": len(scene_ids),
                                             "maxItems": len(scene_ids)}, "ending": S})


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


def plan_jobs(q: Queue, cid: str, prefix: str, source: Path, model: str | None) -> list[str]:
    text = source.read_text(encoding="utf-8")
    head, _, rest = text.partition("\n\n")
    body = rest if "Источник:" in head else text
    parts = chunks(body)
    ids: list[str] = []
    sub = _submitter(q, cid, model, ids)
    for i, part in enumerate(parts):
        sub(f"a-read-{i + 1}", "json", {"source": part, "schema": read_schema(), "acceptor": "adapt_read",
            "prompt": f"Это часть {i + 1} из {len(parts)} повести. Выпиши: события по порядку, персонажей (кто такие, черты), "
                      "места (как выглядят), сюжетные факты, важные для игры. Только то, что есть в тексте.",
            "max_tokens": 3500})
    reads = [f"a-read-{i + 1}" for i in range(len(parts))]
    sub("b-facts", "json", {"schema": facts_schema(), "acceptor": "adapt_facts", "use_deps": [_p(r, cid) for r in reads],
        "prompt": "Сведи разборы частей в единый канон истории: logline (одно предложение), 8–20 ключевых сюжетных фактов "
                  "в порядке событий (без противоречий и выдумок), персонажи (роль, мотив, манера речи), локации "
                  "(как выглядят), tone — интонация и атмосфера рассказа.", "max_tokens": 4000}, reads)
    sub("c-structure", "json", {"schema": structure_schema(), "acceptor": "adapt_structure", "prefix": prefix,
        "context": ["project", "campaign"], "prompt": STRUCTURE_PROMPT.format(prefix=prefix), "max_tokens": 7000,
        "temperature": 0.5, "timeout": 1200}, ["b-facts"])
    return ids


def build_jobs(q: Queue, cid: str, prefix: str, model: str | None) -> list[str]:
    """Second wave, planned from the accepted structure."""
    plan = result(q, _p("c-structure", cid))
    defs = plan["defs"]
    ids: list[str] = []
    sub = _submitter(q, cid, model, ids)

    def brief(group: set[str]) -> str:
        rows = [f"- {x['id']} ({x['kind']}) «{x['name']}»: {x['purpose']}" +
                (f" Связи: {', '.join(x['links'])}." if x.get("links") else "") for x in defs if x["kind"] in group]
        where = [f"- {o['def']} стоит в сцене «{s['name']}»: {o['what']}" for s in plan["scenes"] for o in s["objects"]
                 if any(o["def"] == x["id"] and x["kind"] in group for x in defs)]
        return "Создай определения кампании по плану:\n" + "\n".join(rows) + ("\nГде они в игре:\n" + "\n".join(where) if where else "")

    def planned(group: set[str]) -> dict[str, str]:
        return {x["id"]: x["kind"] for x in defs if x["kind"] in group}

    stage_d = planned(OBJ_KINDS)
    if stage_d:
        sub("d-objects", "defs", {"kinds": sorted(set(stage_d.values())), "count": len(stage_d), "prefix": prefix,
            "planned": stage_d, "examples": 1, "max_tokens": 8000,
            "brief": brief(OBJ_KINDS) + "\nДвери с ключом: states locked/closed/open, unlock с open_group = группа ключа, "
                     "blocks_movement для locked и closed. Ключи и сюжетные вещи — portable с действием take. Сундук: "
                     "container, states closed/open, действие open, fill_group и fill_count."})
    stage_e = planned(ENEMY_KINDS)
    if stage_e:
        sub("e-enemies", "defs", {"kinds": sorted(set(stage_e.values())), "count": len(stage_e), "prefix": prefix,
            "planned": stage_e, "examples": 1, "brief": brief(ENEMY_KINDS) + "\nЧисла — по ориентирам баланса роли.",
            "max_tokens": 6000}, ["d-objects"] if stage_d else [])
    stage_f = planned(STORY_KINDS)
    deps_f = (["d-objects"] if stage_d else []) + (["e-enemies"] if stage_e else [])
    sub("f-story", "defs", {"kinds": sorted(set(stage_f.values())), "count": len(stage_f), "prefix": prefix,
        "planned": stage_f, "examples": 1, "max_tokens": 9000,
        "brief": brief(STORY_KINDS) + f"\nОсновное задание — {plan['main_quest']}. Задания выдаются через start_quest в "
                 "вариантах диалога (или activation initial для основного). Персонажи говорят своим голосом (см. манеру "
                 "речи), реплики — по фактам истории. Проверки характеристик (check) в диалогах — с fail_ops или без них.\n"
                 "Цель задания (objective): collect — взять предмет (target — предмет или объект мира с take), "
                 "defeat — победить (target — enemy), interact — действие с объектом мира (target — world_object), "
                 "dialogue — поговорить (target — dialogue), flag — флаг, выставленный в диалоге (flag). "
                 "Тип visit не используй. Основное задание должно выполняться в этой истории."},
        deps_f)
    sids = [s["id"] for s in plan["scenes"]]
    sub("g-texts", "json", {"schema": texts_schema(sids), "acceptor": "adapt_texts", "context": ["campaign"],
        "prompt": "Напиши тексты, которые ведущий зачитывает игрокам: для каждой сцены — вход в неё (2–4 предложения, "
                  "второе лицо, интонация рассказчика повести, без новых фактов), и ending — финал после победы. "
                  "Черновики:\n" + "\n".join(f"- {s['id']} «{s['name']}»: {s['intro']}" for s in plan["scenes"]),
        "max_tokens": 4000, "temperature": 0.8}, ["f-story"])
    for s in plan["scenes"]:
        pts = [{"id": "entry", "kind": "entry", "where": "вход в локацию"}]
        for t in plan["transitions"]:
            if t["from"] == s["id"]:
                other = next(x for x in plan["scenes"] if x["id"] == t["to"])
                pts.append({"id": f"to_{t['to']}", "kind": "exit", "where": f"выход в «{other['name']}»"})
        cols, rows = (16, 11) if s["size"] == "medium" else (12, 9)
        if s["role"] == "terminal":
            cols, rows = 9, 6
        objs = [{"id": o["id"], "ref": o["def"], "what": o["what"]} for o in s["objects"]]
        sub(f"h-map-{s['id']}", "map", {"map_id": f"{prefix}map.{s['id']}", "cols": cols, "rows": rows,
            "brief": f"«{s['name']}» — {s['look']}", "objects": objs, "points": pts})
        sub(f"i-art-{s['id']}", "svg_map", {"map_job": _p(f"h-map-{s['id']}", cid),
            "theme": f"{s['name']}: {s['look']}; славянское фэнтези",
            "labels": {o["id"]: o["what"] for o in s["objects"]}}, [f"h-map-{s['id']}"])
    for x in [x for x in defs if x["kind"] in ("world_object", "item")][:4]:
        sub(f"j-icon-{x['id'].replace('.', '_')}", "svg_icon", {"subject": f"{x['name']} — {x['purpose'][:160]}"})
    return ids


# ------------------------------------------------------------------------------ assembly / import / playtest

def _party() -> dict:
    from app.game.builtin_campaigns import load_builtin
    return json.loads(load_builtin("millers_letter").campaign.party.model_dump_json())


def _has_field(kind: str, field: str) -> bool:
    return field in schemas.CLASSES[kind].model_fields


def assemble(q: Queue, cid: str, prefix: str) -> Path:
    """Deterministic: plan + accepted definitions + maps + texts -> backend-format campaign folder."""
    plan = result(q, _p("c-structure", cid))
    texts = result(q, _p("g-texts", cid)) or {"scenes": [], "ending": ""}
    tx = {t["scene"]: t["text"] for t in texts["scenes"]}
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
        if d["id"] == plan["main_quest"]:          # the plan decides which quest is the main one
            d["optional"] = False
            d["activation"] = "initial"
    (folder / "defs.json").write_text(json.dumps({"campaign": cid, "definitions": defs}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    scenes, texts_out = [], {}
    for s in plan["scenes"]:
        m = result(q, _p(f"h-map-{s['id']}", cid))
        placements = [{"id": o["id"], "ref": o["ref"], "cell": o["cell"], "pinned": True} for o in m["objects"]]
        m = dict(m, objects=[])
        (folder / "maps" / f"{m['id']}.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        tid = f"{prefix}{s['id']}.intro"
        entry = next(p for p in m["points"] if p["id"] == "entry")["cell"]
        if s["role"] == "terminal":
            narrative = [{"id": "end", "text_id": f"{prefix}ending"}]
            texts_out[f"{prefix}ending"] = texts.get("ending") or s["intro"]
        else:
            texts_out[tid] = tx.get(s["id"], s["intro"])
            narrative = [{"id": "intro", "who": "any", "text_id": tid,
                          "area": [{"x": max(0, entry["x"] - 1), "y": max(0, entry["y"] - 1), "w": 3, "h": 3}]}]
        scene: dict[str, Any] = {"id": s["id"], "map_id": m["id"], "map_version": 1, "name": s["name"],
                                 "role": s["role"], "placements": placements, "narrative": narrative}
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
        if t["requires"] == "quest_done":
            cond = {"quest_done": t["value"]}
        elif t["requires"] == "has_item":
            cond = {"has_item": t["value"]}
        if t["to"] == terminal:
            cond = {"quest_done": plan["main_quest"]}
        trans.append({"id": f"{t['from']}_to_{t['to']}", "from_scene": t["from"], "from_point": f"to_{t['to']}",
                      "to_scene": t["to"], "to_point": "entry", "condition": cond, "two_way": t["to"] != terminal})
    camp = {"id": cid, "name": plan["title"], "description": plan["description"], "premise": plan["premise"],
            "setting": "fantasy", "kind": "story", "prep": "ai", "ruleset": "candidate-1", "duration": "short",
            "party": _party(), "start_scene": plan["scenes"][0]["id"], "start_point": "entry", "seed": 404,
            "tags": ["ai", "adaptation"], "texts": texts_out, "scenes": scenes, "transitions": trans,
            "quests": [{"quest": d["id"], "assigned_to": "party"} for d in defs if d["kind"] == "quest"]}
    (folder / "campaign.json").write_text(json.dumps(camp, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder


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


def run(cid: str, prefix: str, source: Path, model: str | None, max_repairs: int = 2) -> dict:
    """Idempotent: re-running continues from the first unfinished stage (accepted results are reused)."""
    q = Queue()
    t0 = time.time()
    for j in q.all():                       # a new run is a new try for what failed; accepted results stay
        if j.get("group") == cid and j["status"] in ("failed", "cancelled"):
            q.retry(j["id"])
    plan_jobs(q, cid, prefix, source, model)
    jobs.work(q, group=cid, idle_exit=2.0)
    if not _done(q, _p("c-structure", cid)):
        return {"status": "failed", "stage": "planning", "failed": _failed(q, cid)}
    build_jobs(q, cid, prefix, model)
    jobs.work(q, group=cid, idle_exit=2.0)
    bad = _failed(q, cid)
    if bad:
        return {"status": "failed", "stage": "generation", "failed": bad}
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
    s = sub.add_parser("status")
    s.add_argument("--campaign", required=True)
    a = ap.parse_args(argv)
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
