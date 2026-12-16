"""Seeded procedural adventure generator over templates + library content (N5, no AI, offline).

Input = public parameters (context or a published table set, optional geography, length,
difficulty, features from the SUPPORTED list, seed, attempt budget). Output = an ordinary
`tb.scenario@1` document, accepted only after the same checks as a hand-written one:
compose.compile_document -> analysis.analyze (no soft locks, every node reachable) ->
analysis.control_playthrough on the real engine. A failed attempt is retried with a derived
seed, at most `max_attempts` times; then the refusal lists every attempt's reasons.

Determinism: random.Random(f"{GEN_VERSION}:{seed}:{attempt}") over candidate lists sorted by ref,
so the same seed + the same installed content versions + the same GEN_VERSION give the same
document (compare `canonical(doc)`). No clock, no uuid inside the document.

Neutral identifiers (n1, m1, r1, f1, "Локация 1") keep structure-level spoilers out of the
session state; titles/text come from small phrase tables per world (fantasy / scifi / generic).
"""

from __future__ import annotations

import json
import random
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.adventure.scenario import CURRENT_LOCK, parse_scenario
from app.content.analysis import analyze, control_playthrough
from app.content.compose import CompileError, compile_document
from app.content.entities import CharacterEntity, ItemEntity, installed_entities, local_key
from app.library.manifest import CONTEXT, Problem, loc
from app.library.registry import context_fits

GEN_VERSION = "gen.v1"
FEATURES = ("check", "key_gate", "talk", "find", "fork")
DC = {"easy": (6, 7), "normal": (8, 9), "hard": (10, 11)}
DMG = {"easy": 1, "normal": 2, "hard": 3}


class GenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    context: str | None = Field(None, pattern=CONTEXT)
    set_id: str | None = Field(None, max_length=64)
    set_version: int | None = Field(None, ge=1)
    maps: list[str] = Field(default_factory=list, max_length=10)  # chosen geography (refs); empty = all fitting
    allow: list[str] = Field(default_factory=list, max_length=20)
    party: int = Field(2, ge=1, le=8)  # G1 rules: exactly 2 (anything else is refused explicitly)
    length: int = Field(4, ge=2, le=12)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    features: list[Literal["check", "key_gate", "talk", "find", "fork"]] = Field(
        default_factory=lambda: ["check", "talk", "find", "key_gate"], min_length=1, max_length=5)
    max_damage: int | None = Field(None, ge=0, le=200)  # budget: total damage all failed checks may deal
    seed: int = Field(0, ge=0, le=2**31 - 1)
    max_attempts: int = Field(8, ge=1, le=50)


class GenerationError(Exception):
    def __init__(self, problems: list[Problem], attempts: list[dict[str, Any]] | None = None):
        super().__init__("; ".join(f"{p.path}: {p.message}" for p in problems[:5]))
        self.problems, self.attempts = problems, attempts or []


PHRASES: dict[str, dict[str, list[str]]] = {
    "fantasy": {
        "title": ["Тропа через деревню", "Тихий вечер у колодца", "Поручение старосты", "Огни над крышами"],
        "intro": ["Деревня просит помощи: что-то неладно за околицей.",
                  "Староста собирает смельчаков — время выходить в путь.",
                  "Вечер, дым над крышами и тревожные слухи."],
        "place": ["Старая изгородь", "Тропа у мельницы", "Двор кузницы", "Покосившийся амбар", "Каменный мостик",
                  "Колодец", "Окраина леса", "Заросший сад"],
        "check_label": ["Перебраться через завал", "Разглядеть следы", "Вскрыть ставни", "Успокоить пса"],
        "ok": ["Получилось — путь свободен.", "Ловко! Дальше легче.", "Удача на вашей стороне."],
        "fail": ["Неудача — ушибы, но идти можно.", "Не вышло с первого раза, вы идёте в обход.",
                 "Оступились, но не сдались."],
        "door": ["Запертая калитка", "Дверь погреба", "Тяжёлые ворота"],
        "find": ["Под мешками что-то блестит.", "В дупле спрятан свёрток.", "На полке старый сундучок."],
        "talk": ["Расскажу, что видел у реки.", "Берите, вам пригодится.", "Будьте осторожны после заката."],
        "end_good": ["Деревня спит спокойно", "Дело сделано"],
        "end_bad": ["Горький урок", "Не в этот раз"],
    },
    "scifi": {
        "title": ["Тихий сигнал", "Смена на станции", "Сбой в секции Б", "Последний рейс шаттла"],
        "intro": ["Станция молчит третьи сутки — пора разобраться.", "Аварийный маяк мигает в пустом отсеке.",
                  "Диспетчер просит проверить дальние модули."],
        "place": ["Шлюзовая камера", "Технический коридор", "Склад запчастей", "Обзорная палуба", "Серверная",
                  "Медотсек", "Шахта лифта", "Командный пост"],
        "check_label": ["Перезапустить панель", "Пролезть через вентиляцию", "Обойти защиту", "Стабилизировать поле"],
        "ok": ["Система отвечает — проход открыт.", "Точно по расчёту.", "Индикаторы зелёные."],
        "fail": ["Искры и ожог — но путь найден.", "Сбой, приходится в обход.", "Резкий толчок, синяки."],
        "door": ["Гермодверь", "Шлюз с замком", "Заблокированный люк"],
        "find": ["В ящике контейнер с маркировкой.", "За панелью тайник.", "На полу брошенный кейс."],
        "talk": ["Данные повреждены, но я помогу.", "Возьмите, вам нужнее.", "Не доверяйте автоматике."],
        "end_good": ["Станция снова в эфире", "Миссия выполнена"],
        "end_bad": ["Сигнал потерян", "Эвакуация"],
    },
}
GENERIC = PHRASES["fantasy"]


def canonical(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _pool(lib, req: GenRequest, db=None) -> tuple[str, list[str], dict[str, tuple], list[Problem]]:
    """(context, candidate map refs, entity pool, problems) for the request."""
    probs: list[Problem] = []
    ents = installed_entities(lib, db)
    allow = tuple(req.allow)
    if req.set_id is not None:
        from app.content.authoring import set_version
        try:
            sdoc, _ = set_version(lib, req.set_id, req.set_version or 1)
        except KeyError:
            return "", [], {}, [Problem(path="set_id", code="unknown_set_version", message="версия набора не найдена")]
        context, maps = sdoc.context, list(sdoc.maps)
        allow = tuple(sdoc.allow) + allow
        pool = {r: ents[r] for r in sdoc.entities if r in ents}
    elif req.context is not None:
        context = req.context
        maps = [a.ref for a in lib.search(category="map", context=context, allow=allow, limit=200)]
        pool = {r: v for r, v in ents.items() if context_fits(v[2], context) or r in allow}
    else:
        return "", [], {}, [Problem(path="context", code="schema", message="нужен context или set_id")]
    if req.maps:
        for i, ref in enumerate(req.maps):
            pr = lib.check_ref(ref, category="map", context=context, allow=allow, path=f"maps[{i}]", db=db)
            if pr:
                probs.append(pr)
            elif ref not in maps and req.set_id is not None:
                probs.append(Problem(path=f"maps[{i}]", code="not_in_set", message=f"{ref} не входит в набор"))
        maps = [m for m in req.maps if m in maps or req.set_id is None]
    return context, sorted(set(maps)), pool, probs


def _build(lib, req: GenRequest, context: str, maps: list[str], pool: dict, rng: random.Random) -> dict[str, Any]:
    world = context.split(".")[0]
    ph = PHRASES.get(world, GENERIC)
    pick = lambda key: rng.choice(ph[key])  # noqa: E731
    heroes = sorted(r for r, (e, _, _) in pool.items() if isinstance(e, CharacterEntity) and e.role == "hero"
                    and e.stats is not None and e.hp is not None)
    items = {op: sorted(r for r, (e, _, _) in pool.items() if isinstance(e, ItemEntity) and e.use.get("op") == op)
             for op in ("heal", "key", "stat_bonus")}
    npcs = sorted(r for r, (e, _, _) in pool.items() if isinstance(e, CharacterEntity) and e.role == "npc")
    title = lambda ref: loc(pool[ref][0].title) or ref.split(":")[1]  # noqa: E731
    hero_refs = rng.sample(heroes, 2)
    use_maps = rng.sample(maps, min(len(maps), max(1, 1 + req.length // 3)))
    geo: dict[str, dict[str, Any]] = {}
    for i, ref in enumerate(use_maps):
        a = lib.get(ref)
        g = a.meta["map"]
        geo[ref] = {"id": f"m{i + 1}", "cols": g["width_px"] // g["cell_px"], "rows": g["height_px"] // g["cell_px"],
                    "regions": {}, "name": f"Локация {i + 1}"}
    # the plan: feature per step; dependencies inserted (a key source before every gate)
    steps: list[str] = []
    key_item = items["key"][0] if items["key"] else None
    for _ in range(req.length):
        f = rng.choice(req.features)
        if f == "key_gate":  # dependency: a key source right before every gate (the gate consumes the key)
            steps.append(rng.choice(["find_key", "talk_key"]))
        steps.append(f)
    n_total = len(steps) + 2  # + intro + final trial
    used_items: set[str] = {i for r in hero_refs for i in pool[r][0].items}  # starting gear is never loot
    flags = 0
    nodes: list[dict[str, Any]] = []

    def map_for(i: int) -> str:
        return use_maps[min(len(use_maps) - 1, i * len(use_maps) // n_total)]

    def region(i: int) -> list:
        g = geo[map_for(i)]
        w, h = rng.randint(2, max(2, min(4, g["cols"] // 2))), rng.randint(2, max(2, min(4, g["rows"] // 2)))
        x0, y0 = rng.randint(0, g["cols"] - w), rng.randint(0, g["rows"] - h)
        rid = f"r{len(g['regions']) + 1}"
        g["regions"][rid] = [x0, y0, x0 + w, y0 + h]
        return [g["id"], rid]

    def common(i: int, title_: str, text: str, rest: bool = False) -> dict[str, Any]:
        return {"title": title_, "text": text, "map": geo[map_for(i)]["id"], "rest": rest, "reveal": [region(i)]}

    nid = lambda i: f"n{i}"  # noqa: E731
    lo, hi = DC[req.difficulty]
    dmg = DMG[req.difficulty]
    nodes.append({"template": "goto@1", "id": nid(0), "params": {
        **common(0, pick("place"), pick("intro"), rest=True), "exits": [{"label": "Отправиться в путь", "to": nid(1)}]}})
    for k, f in enumerate(steps, start=1):
        nxt = {"label": "Идти дальше", "to": nid(k + 1)}
        if f == "check":
            flags += 1
            give = None
            spare = [r for r in items["heal"] + items["stat_bonus"] if r not in used_items]
            if spare and rng.random() < 0.5:
                give = rng.choice(spare)
                used_items.add(give)
            nodes.append({"template": "check_two_outcomes@1", "id": nid(k), "params": {
                **common(k, pick("place"), "Препятствие на пути."), "label": pick("check_label"),
                "stat": rng.choice(["sila", "lovk", "razum"]), "dc": rng.randint(lo, hi),
                "success": {"text": pick("ok"), "to": nid(k + 1), "flag": f"f{flags}",
                            **({"give": local_key(give)} if give else {})},
                "failure": {"text": pick("fail"), "to": nid(k + 1), "damage": dmg}}})
        elif f in ("find", "find_key"):
            if f == "find_key":
                give = key_item
            else:
                spare = [r for r in items["heal"] + items["stat_bonus"] if r not in used_items]
                give = rng.choice(spare) if spare else None
            if give is None:  # nothing left to find: a plain passage keeps the step count
                nodes.append({"template": "goto@1", "id": nid(k), "params": {
                    **common(k, pick("place"), "Тихое место."), "exits": [nxt]}})
                continue
            if f == "find":
                used_items.add(give)
            nodes.append({"template": "find@1", "id": nid(k), "params": {
                **common(k, pick("place"), "Здесь стоит осмотреться."), "label": "Осмотреться",
                "found": f"{pick('find')} {title(give)}.", "give": local_key(give), "next": nxt}})
        elif f in ("talk", "talk_key"):
            npc = title(rng.choice(npcs)) if npcs else "Незнакомец"
            give = key_item if f == "talk_key" else None
            if give is None and rng.random() < 0.4:
                spare = [r for r in items["heal"] if r not in used_items]
                give = rng.choice(spare) if spare else None
                if give:
                    used_items.add(give)
            flags += 1
            nodes.append({"template": "talk@1", "id": nid(k), "params": {
                **common(k, npc, f"{npc} ждёт вас."), "npc": npc, "label": "Поговорить", "line": pick("talk"),
                "flag": f"f{flags}", **({"give": local_key(give)} if give else {}), "next": nxt}})
        elif f == "key_gate":
            nodes.append({"template": "key_gate@1", "id": nid(k), "params": {
                **common(k, pick("door"), "Заперто. Нужен ключ."), "key": local_key(key_item),
                "open_label": "Открыть", "open_text": "Замок поддаётся.", "to": nid(k + 1), "consume": True,
                "other": [{"label": "Вернуться назад", "to": nid(k - 1)}] if k > 1 else []}})
        elif f == "fork":
            nodes.append({"template": "goto@1", "id": nid(k), "params": {
                **common(k, pick("place"), "Дорога расходится."),
                "exits": [{"label": "Короткий путь", "to": nid(k + 1)}, {"label": "Длинный путь", "to": nid(k + 1)}]}})
    last = len(steps) + 1
    nodes.append({"template": "check_two_outcomes@1", "id": nid(last), "params": {
        **common(last, pick("place"), "Последнее испытание."), "label": pick("check_label"),
        "stat": rng.choice(["sila", "lovk", "razum"]), "dc": rng.randint(lo, hi),
        "success": {"text": pick("ok"), "to": "end_good"}, "failure": {"text": pick("fail"), "to": "end_bad"}}})
    nodes.append({"template": "ending@1", "id": "end_good", "params": {"title": pick("end_good"), "text": "Хороший финал.",
                                                                      "kind": "good"}})
    nodes.append({"template": "ending@1", "id": "end_bad", "params": {"title": pick("end_bad"), "text": "Горький финал.",
                                                                     "kind": "bitter"}})
    hk = [local_key(r) for r in hero_refs]
    first = use_maps[0]
    doc_maps = []
    for ref in use_maps:
        g = geo[ref]
        m: dict[str, Any] = {"id": g["id"], "asset": ref, "name": g["name"], "regions": g["regions"]}
        if ref == first:
            m["spawn"] = {hk[0]: [0.5, 0.5], hk[1]: [1.5, 0.5]}
        doc_maps.append(m)
    item_refs = sorted({r for r in used_items} | ({key_item} if key_item and any(
        s in ("find_key", "talk_key") for s in steps) else set()))
    return {"format": "tb.scenario@1", "title": pick("title"), "intro": pick("intro"), "context": context,
            "allow": sorted(set(req.allow) & (set(use_maps) | set(hero_refs) | set(item_refs))),
            "heroes": hero_refs, "items": item_refs, "maps": doc_maps, "start": nid(0), "nodes": nodes}


def _damage(doc: dict[str, Any]) -> int:
    return sum(n["params"]["failure"].get("damage", 0) for n in doc["nodes"]
               if n.get("template") == "check_two_outcomes@1")


def generate(lib, raw: Any, db=None) -> dict[str, Any]:
    """Returns {"doc", "scenario", "report", "attempt", "seed"}; raises GenerationError."""
    try:
        req = GenRequest.model_validate(raw)
    except ValidationError as e:
        raise GenerationError([Problem(path=".".join(str(x) for x in err["loc"]) or "(root)", code="unsupported"
                                       if err["type"] == "literal_error" else "schema", message=str(err["msg"]))
                               for err in e.errors()[:20]]) from None
    if req.party != 2:
        raise GenerationError([Problem(path="party", code="party_size",
                                       message="правила G1: ровно два героя; другие составы не поддерживаются")])
    context, maps, pool, probs = _pool(lib, req, db)
    if probs:
        raise GenerationError(probs)
    heroes = [r for r, (e, _, _) in pool.items() if isinstance(e, CharacterEntity) and e.role == "hero"
              and e.stats is not None]
    if not maps:
        probs.append(Problem(path="maps", code="no_maps", message=f"нет карт для {context}"))
    if len(heroes) < 2:
        probs.append(Problem(path="heroes", code="no_heroes", message="нужно минимум два героя в контексте/наборе"))
    if "key_gate" in req.features and not any(isinstance(e, ItemEntity) and e.use.get("op") == "key"
                                              for e, _, _ in pool.values()):
        probs.append(Problem(path="features", code="no_key_item",
                             message="для «key_gate» нужен предмет-ключ в контексте/наборе"))
    if probs:
        raise GenerationError(probs)
    attempts: list[dict[str, Any]] = []
    for attempt in range(req.max_attempts):
        rng = random.Random(f"{GEN_VERSION}:{req.seed}:{attempt}")
        doc = _build(lib, req, context, maps, pool, rng)
        if req.max_damage is not None and _damage(doc) > req.max_damage:
            attempts.append({"attempt": attempt, "problems": [{"code": "budget_exceeded",
                                                               "message": f"урон {_damage(doc)} > {req.max_damage}"}]})
            continue
        try:
            scn_json, lock = compile_document(lib, doc, "gen_check", "generator", db=db)
        except CompileError as e:
            attempts.append({"attempt": attempt, "problems": [p.model_dump() for p in e.problems[:5]]})
            continue
        tok = CURRENT_LOCK.set(lock)
        try:
            scn = parse_scenario(json.dumps(scn_json, ensure_ascii=False))
        finally:
            CURRENT_LOCK.reset(tok)
        rep, aprobs = analyze(scn)
        if aprobs:
            attempts.append({"attempt": attempt, "problems": [p.model_dump() for p in aprobs[:5]]})
            continue
        ctl = control_playthrough(scn)
        if not ctl["ok"]:
            attempts.append({"attempt": attempt, "problems": [{"code": "control_failed", "message": ctl["reason"]}]})
            continue
        return {"doc": doc, "scenario": scn_json, "attempt": attempt, "seed": req.seed, "generator": GEN_VERSION,
                "report": {"analysis": rep.as_dict(), "control": {"ending": ctl["ending"], "steps": len(ctl["steps"])}},
                "rejected_attempts": attempts}
    codes = sorted({p["code"] for a in attempts for p in a["problems"]})
    raise GenerationError([Problem(path="(generator)", code="attempts_exhausted",
                                   message=f"{req.max_attempts} попыток без проверенного результата: {', '.join(codes)}")],
                          attempts)


def summary(doc: dict[str, Any]) -> dict[str, Any]:
    """Author-side digest of a variant (for comparing seeds)."""
    return {"title": doc["title"], "heroes": doc["heroes"], "maps": [m["asset"] for m in doc["maps"]],
            "templates": [n.get("template") for n in doc["nodes"]], "items": doc["items"]}
