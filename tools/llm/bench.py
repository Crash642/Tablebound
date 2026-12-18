"""Model comparison on Tablebound's own tasks (T01–T07), through the same queue and validators as production.

    python -m tools.llm bench run --models gemma4-12b,qwen4-35b-a3b    # submit + process, model by model
    python -m tools.llm bench report                                   # metrics table, icon sheets, review dossier

Every model gets the SAME jobs (same prompts, same seeds of the data, same acceptance rules). Results live in
<work>/bench (a queue of its own); the report goes to test-results/llm/ (ignored by git).
"""

from __future__ import annotations

import argparse
import html
import json
import statistics
import time
from pathlib import Path

from . import jobs, runtime
from .config import MODELS, ROOT, work_dir
from .tasks import ACCEPTORS

BENCH_DIR = "bench-r3"         # the task set revision: a changed task set or harness is measured in a fresh queue

SOURCE = ROOT / "tools" / "llm" / "sources" / "gogol_propavshaya_gramota.txt"
REPORT = ROOT / "test-results" / "llm"


def fragment() -> str:
    paras = SOURCE.read_text(encoding="utf-8").split("\n\n")
    return paras[4]


def _schema_analysis() -> dict:
    s = {"type": "string"}
    person = {"type": "object", "additionalProperties": False, "required": ["name", "who", "motive"],
              "properties": {"name": s, "who": s, "motive": s}}
    return {"type": "object", "additionalProperties": False,
            "required": ["summary", "characters", "events", "place", "mood_words", "style_notes"],
            "properties": {"summary": s, "characters": {"type": "array", "items": person, "minItems": 2, "maxItems": 8},
                           "events": {"type": "array", "items": s, "minItems": 4, "maxItems": 12},
                           "place": s, "mood_words": {"type": "array", "items": s, "minItems": 3, "maxItems": 10},
                           "style_notes": s}}


def _accept_analysis(job: dict, q: jobs.Queue, data: dict) -> list[dict]:
    from .checks import text_problems
    probs = []
    for field in ("summary", "place", "style_notes"):
        probs += [p.as_dict() for p in text_problems("analysis", field, data[field])]
    for c in data["characters"]:
        probs += [p.as_dict() for p in text_problems("analysis", "characters", c["name"] + ". " + c["motive"])]
    if len(data["summary"]) < 200:
        probs.append({"level": "error", "code": "short", "where": "summary", "message": "пересказ слишком короткий"})
    return probs


ACCEPTORS["bench_analysis"] = _accept_analysis

ICONS = [("chest", "сундук"), ("crate", "деревянный ящик"), ("locked_door", "запертая дверь с замком (вид сверху)"),
         ("campfire", "костёр"), ("potion", "зелье в склянке"), ("sword", "меч"),
         ("leshy", "леший — лесной дух из коряг и мха (голова/силуэт сверху)"),
         ("vodyanoy", "водяной — болотный дух с бородой из тины"),
         ("artifact", "магический артефакт — светящийся амулет с камнем"),
         ("story_object", "сюжетный объект — свёрнутая грамота с сургучной печатью")]
ANIMS = [("anim_fire", "костёр", "языки пламени колышутся (меняют высоту/прозрачность)"),
         ("anim_glow", "магический кристалл", "мягкое пульсирующее свечение (меняется радиус/прозрачность ореола)"),
         ("anim_lever", "рычаг на стене", "рычаг плавно поворачивается из одного положения в другое и обратно")]


def bench_jobs(model: str) -> list[dict]:
    frag = fragment()
    j: list[dict] = []
    add = lambda tid, kind, params, **kw: j.append({"id": f"{model}--{tid}", "kind": kind, "model": model,  # noqa: E731
                                                     "params": params, "group": f"bench-{model}", **kw})
    # T01: understanding + style
    add("t01-analysis", "json", {"source": frag, "schema": _schema_analysis(), "acceptor": "bench_analysis",
        "prompt": "Проанализируй фрагмент: пересказ (5–8 предложений, без искажения фактов), персонажи и их мотивы, "
                  "ключевые события по порядку, место действия, слова настроения, особенности авторского стиля.",
        "max_tokens": 3000})
    add("t01-scene", "prose", {"source": frag, "min_chars": 600, "max_chars": 1100,
        "prompt": "Напиши текст, который ведущий зачитает игрокам при входе в пекло (место, где дед застал пир нечистой силы). "
                  "Сохрани атмосферу и интонацию Гоголя — живую разговорную речь рассказчика, юмор и жуть, — но не пересказывай "
                  "сцену дословно. Обращайся к игрокам во втором лице. Не придумывай фактов, которых нет в тексте."})
    # T02: adaptation into the engine's definitions
    planned = {"gm.npc.witch": "npc", "gm.dlg.witch": "dialogue", "gm.quest.hat": "quest", "gm.quest.cards": "quest",
               "gm.story.hat": "world_object"}
    add("t02-adapt", "defs", {"kinds": ["npc", "dialogue", "quest", "world_object"], "count": 5, "prefix": "gm.",
        "planned": planned, "use_deps": [], "examples": 1, "max_tokens": 7000,
        "brief": "Адаптируй фрагмент (ниже кратко) в игровую сцену «Пир в пекле». Нужны: ведьма-хозяйка пира (npc с диалогом); "
                 "диалог с ней: 2–3 узла, варианты ответа, хотя бы одна проверка характеристики (check) с последствиями "
                 "успеха (ops) и провала (fail_ops), выдача заданий через start_quest; основное задание — вернуть шапку "
                 "с грамотой (collect цели gm.story.hat); дополнительное — выиграть у ведьм в карты (flag gm_cards_won, "
                 "флаг ставит успешный вариант диалога); сюжетный предмет — шапка деда (world_object story_object, "
                 "portable, действие take). Факты: дед ищет шапку с гетьманской грамотой; ведьмы предлагают сыграть в дурня; "
                 "дважды проигрывает; на третий раз крестит карты и выигрывает.\n\nФрагмент:\n" + frag[:3500]})
    # T03: characters and balance
    add("t03-enemies", "defs", {"kinds": ["enemy"], "count": 3, "prefix": "gm.", "examples": 2,
        "brief": "Три противника нечистой силы для этой сцены, разные роли: мелкий бес (minion), свиноголовый чёрт-громила "
                 "(brute), ведьма-колдунья (caster). Числа — в пределах ориентиров баланса для своих ролей. "
                 "Атаки и способности — только из существующих определений."})
    add("t03-heroes", "defs", {"kinds": ["hero_template"], "count": 2, "prefix": "gm.", "examples": 2,
        "reference_kinds": ["class"],
        "brief": "Два готовых героя по мотивам повести: запорожец-гуляка (воин) и знахарка с хутора (целитель). "
                 "Характеристики по правилам героя, стартовые вещи и экипировка — только из существующих."})
    add("t03-rework", "defs", {"kinds": ["enemy"], "count": 1, "rework": ["enemy.bandit.bruiser"], "examples": 1,
        "brief": "Переработай этого противника: дай ему выразительный flavor (что видит игрок), осмысленное имя атаки, "
                 "поправь числа, если они выбиваются из ориентиров роли. Остальное не меняй."})
    # T04: linked items / objects / events
    planned4 = {"gm.key.cellar": "world_object", "gm.open.cellar": "group", "gm.door.cellar": "world_object",
                "gm.fill.cellar": "group", "gm.chest.cellar": "world_object", "gm.event.hellfire": "event",
                "gm.weapon.poker": "weapon"}
    add("t04-items", "defs", {"kinds": ["world_object", "group", "event", "weapon"], "count": 7, "prefix": "gm.",
        "planned": planned4, "examples": 1, "max_tokens": 7000,
        "brief": "Связанный набор для подвала шинкаря: ключ от погреба (world_object key, portable, take); группа open с этим "
                 "ключом; дверь погреба (door: locked/closed/open, unlock по группе ключа, blocks_movement для locked и closed); "
                 "группа fill из 2–3 существующих расходников (consumable); сундук (container, fill_group, fill_count 1, open); "
                 "негативное событие «Пекельный жар» (event: damage или apply_effect существующего эффекта, impact по ориентирам); "
                 "оружие «Шинкарская кочерга» (melee, по ориентирам)."})
    # T05: icons
    for key, subj in ICONS:
        add(f"t05-{key}", "svg_icon", {"subject": subj})
    # T06: map + drawing + animations
    add("t06-map", "map", {"map_id": "gm.map.inn", "cols": 16, "rows": 11,
        "brief": "шинок у дороги: общий зал со столами, кухня с печью, кладовая и задний двор с колодцем",
        "objects": [{"id": "stove", "ref": "world_object.env.campfire", "what": "печь на кухне"},
                    {"id": "chest", "ref": "world_object.env.campfire", "what": "сундук в кладовой"},
                    {"id": "well", "ref": "world_object.env.campfire", "what": "колодец во дворе"}]})
    add("t06-map-svg", "svg_map", {"map_job": f"{model}--t06-map", "theme": "деревянный шинок и двор, славянское фэнтези",
        "labels": {"stove": "печь", "chest": "сундук", "well": "колодец"}}, deps=[f"{model}--t06-map"])
    for key, subj, how in ANIMS:
        add(f"t06-{key}", "svg_icon", {"subject": subj, "animated": how})
    # T07: more structured data of different kinds
    add("t07-effects", "defs", {"kinds": ["effect"], "count": 2, "prefix": "gm.", "examples": 2,
        "brief": "Два эффекта: «Чертовщина» — дебафф control root на 1 ход (ноги сами пускаются в пляс); «Святая вода» — "
                 "мгновенное лечение небольшой силы."})
    add("t07-consumables", "defs", {"kinds": ["consumable"], "count": 3, "prefix": "gm.", "examples": 2,
        "brief": "Три расходника хутора: горилка (лечение небольшое), освящённая свеча (снимает дебафф через remove_effect "
                 "существующего канона), ладанка (кратковременный бафф защиты через существующий эффект)."})
    add("t07-gear", "defs", {"kinds": ["gear"], "count": 3, "prefix": "gm.", "examples": 2,
        "brief": "Снаряжение козака: жупан (armor), смушковая шапка (accessory), казацкий щит (shield) — по ориентирам."})
    add("t07-encounter", "defs", {"kinds": ["encounter", "group"], "count": 2, "prefix": "gm.", "examples": 1,
        "planned": {"gm.enc.feast": "encounter", "gm.loot.feast": "group"},
        "brief": "Встреча «Пир нечистой силы»: 2–3 вида существующих противников-нечисти или зверей (подбери по названиям), "
                 "одна строка для одиночки (min_heroes 1) и дополнительная для двоих (min_heroes 2), сложность normal; "
                 "группа наград reward из 2 существующих расходников."})
    add("t07-npcs", "defs", {"kinds": ["npc", "dialogue"], "count": 2, "prefix": "gm.", "examples": 1,
        "planned": {"gm.npc.innkeeper": "npc", "gm.dlg.innkeeper": "dialogue"},
        "brief": "Шинкарь у дороги (npc villager) и короткий диалог с ним: 2 узла, слух про пекло и совет, как вернуть шапку "
                 "(narrate не нужен), выход из разговора."})
    add("t07-events", "defs", {"kinds": ["event"], "count": 3, "prefix": "gm.", "examples": 2,
        "brief": "Три случайных события дороги: «Ведьмин свист» (negative), «Добрый попутчик» (positive, лечение), "
                 "«Огоньки на болоте» (neutral). impact — по ориентирам категории."})
    return j


def run(models: list[str]) -> None:
    q = jobs.Queue(work_dir() / BENCH_DIR)
    for m in models:
        if not MODELS[m].path().is_file():
            print(f"skip {m}: model file missing")
            continue
        for spec in bench_jobs(m):
            q.submit(spec["id"], spec["kind"], spec["params"], model=spec["model"], deps=spec.get("deps"),
                     group=spec["group"])
        t0 = time.time()
        st = runtime.start(m)
        load = {"load_s": st.get("load_s"), **runtime.gpu_mb(), "server_rss_mb": runtime.state().get("rss_mb"),
                **runtime.system_ram()}
        (q.root / "loads").mkdir(exist_ok=True)
        (q.root / "loads" / f"{m}.json").write_text(json.dumps(load | {"fit": runtime.fit_report(st["log"])}, ensure_ascii=False),
                                                    encoding="utf-8")
        jobs.work(q, group=f"bench-{m}", idle_exit=2.0)
        print(f"{m}: {round(time.time() - t0)} s")
    runtime.stop()


# ------------------------------------------------------------------------------ report

def _med(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 1) if xs else None


def collect(q: jobs.Queue) -> dict[str, dict]:
    per: dict[str, dict] = {}
    for j in q.all():
        m = j["model"]
        r = per.setdefault(m, {"jobs": 0, "done": 0, "first_try": 0, "structured": 0, "structured_first": 0,
                               "gen_tps": [], "prompt_tps": [], "ttft": [], "wall": 0.0, "attempts": 0,
                               "vram": [], "rss": [], "runtime_errors": 0, "by_task": {}})
        r["jobs"] += 1
        atts = j["attempts"]
        r["attempts"] += len(atts)
        r["wall"] += sum(a.get("wall_s", 0) for a in atts)
        for a in atts:
            mt = a.get("metrics") or {}
            r["gen_tps"].append(mt.get("gen_tps"))
            r["prompt_tps"].append(mt.get("prompt_tps"))
            r["ttft"].append(mt.get("ttft_s"))
            res = a.get("resources") or {}
            r["vram"].append(res.get("vram_used_mb"))
            r["rss"].append(res.get("server_rss_mb"))
            r["runtime_errors"] += sum(1 for p in a.get("problems", []) if p.get("code") in ("runtime", "crash", "truncated"))
        done = j["status"] == "done"
        first = done and len(atts) >= 1 and atts[0].get("accepted")
        r["done"] += done
        r["first_try"] += bool(first)
        if j["kind"] in ("defs", "json", "map"):
            r["structured"] += 1
            r["structured_first"] += bool(first)
        task = j["id"].split("--", 1)[1]
        r["by_task"][task] = {"status": j["status"], "attempts": len(atts),
                              "wall_s": round(sum(a.get("wall_s", 0) for a in atts), 1),
                              "errors": [p["message"][:160] for a in atts for p in a.get("problems", []) if p["level"] == "error"][:6]}
    for m, r in per.items():
        for k in ("gen_tps", "prompt_tps", "ttft"):
            r[k] = _med(r[k])
        r["vram_peak_mb"] = max([v for v in r.pop("vram") if v] or [0])
        r["rss_peak_mb"] = max([v for v in r.pop("rss") if v] or [0])
        r["wall"] = round(r["wall"], 1)
        lf = q.root / "loads" / f"{m}.json"
        if lf.is_file():
            r["load"] = json.loads(lf.read_text(encoding="utf-8"))
    return per


def report() -> Path:
    q = jobs.Queue(work_dir() / BENCH_DIR)
    per = collect(q)
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "bench_metrics.json").write_text(json.dumps(per, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = ["| Модель | Готово | С 1-й попытки (все) | Структур. с 1-й | Генерация ток/с | Промпт ток/с | TTFT с | Время всех задач с | VRAM пик МБ | RAM сервера МБ | Загрузка с |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m, r in per.items():
        rows.append(f"| {m} | {r['done']}/{r['jobs']} | {r['first_try']}/{r['jobs']} | {r['structured_first']}/{r['structured']} | "
                    f"{r['gen_tps']} | {r['prompt_tps']} | {r['ttft']} | {r['wall']} | {r['vram_peak_mb']:.0f} | "
                    f"{r['rss_peak_mb']:.0f} | {r.get('load', {}).get('load_s')} |")
    (REPORT / "bench_table.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    # icon / map contact sheet
    cells = []
    for m in per:
        icons = []
        for key, _ in ICONS + [(a[0], a[1]) for a in ANIMS]:
            jid = f"{m}--t05-{key}" if not key.startswith("anim") else f"{m}--t06-{key}"
            r = jobs.result(q, jid)
            svgc = r["svg"] if r else ""
            icons.append(f"<td>{svgc.replace('<svg', '<svg width=48 height=48', 1) if svgc else '—'}<br>"
                         f"{svgc.replace('<svg', '<svg width=24 height=24', 1) if svgc else ''}<br><small>{key}</small></td>")
        mp = jobs.result(q, f"{m}--t06-map-svg")
        mapc = mp["svg"].replace("<svg", "<svg width=384", 1) if mp else "—"
        agr = mp["facts"].get("agreement") if mp else None
        cells.append(f"<tr><th>{html.escape(m)}</th>{''.join(icons)}<td>{mapc}<br><small>совпадение с маской: {agr}</small></td></tr>")
    page = ("<html><body style='background:#2a2520;color:#eee;font:12px sans-serif'><table cellpadding=6>"
            + "".join(cells) + "</table></body></html>")
    (REPORT / "bench_sheet.html").write_text(page, encoding="utf-8")
    from . import svg as svgmod
    svgmod.sheet(page, REPORT / "bench_sheet.png", width=1700)
    # review dossier: the texts side by side
    out = []
    for m in per:
        out.append(f"\n\n######## {m}")
        for tid in ("t01-analysis", "t01-scene", "t02-adapt", "t03-enemies", "t03-heroes", "t03-rework", "t07-npcs"):
            r = jobs.result(q, f"{m}--{tid}")
            out.append(f"\n=== {tid}\n" + (json.dumps(_brief(r), ensure_ascii=False, indent=1) if r else "— нет результата"))
    (REPORT / "bench_dossier.txt").write_text("\n".join(out), encoding="utf-8")
    return REPORT


def _brief(r):
    from .context import prune
    if isinstance(r, dict) and "definitions" in r:
        keep = []
        for d in r["definitions"]:
            d = prune({k: v for k, v in d.items() if k not in ("setting", "status", "origin", "version")})
            keep.append(d)
        return keep
    return r


# ------------------------------------------------------------------------------ T09: long continuous run

LONG = "long"


def long_submit(model: str) -> int:
    """Real production load for a 45–60 minute run in the main queue (group `long`): player texts (flavor) for the
    library's enemies and NPCs that have none, icons of every object and item of the library, maps with drawings. The results stay
    in the work folder; nothing is merged into the library."""
    from .context import corpus
    q = jobs.Queue()
    lib = corpus()
    n = 0

    def add(jid: str, kind: str, params: dict, deps: list[str] | None = None) -> None:
        nonlocal n
        q.submit(f"{LONG}--{jid}", kind, params, model=model, deps=[f"{LONG}--{d}" for d in deps or []], group=LONG)
        n += 1

    for kind, label in (("enemy", "противников"), ("npc", "персонажей")):
        ids = [d["id"] for d in lib if d["kind"] == kind and not d.get("flavor")]
        for i in range(0, len(ids), 4):
            part = ids[i:i + 4]
            add(f"flavor-{kind}-{i // 4 + 1:02d}", "defs", {
                "kinds": [kind], "count": len(part), "rework": part, "examples": 1, "max_tokens": 7000,
                "brief": f"У этих {label} нет текста для игрока. Добавь каждому flavor: 1–2 предложения о том, "
                         "как он выглядит и ведёт себя, без чисел и игровых терминов, в духе славянского фэнтези. "
                         "Остальные поля не меняй."})
    objs = [d for d in lib if d["kind"] in ("world_object", "item", "tool", "consumable", "weapon", "gear")]
    for d in objs:
        add(f"icon-{d['id'].replace('.', '_')}", "svg_icon", {"subject": f"{d['name']} — {(d.get('flavor') or '')[:140]}"})
    places = ["заброшенная мельница у пруда", "погост с часовней", "двор корчмы с конюшней", "пещера с подземным ручьём",
              "сторожевая башня на холме", "болотная гать с островками", "изба знахарки с огородом", "лесная поляна с капищем"]
    for i, place in enumerate(places, 1):
        add(f"map-{i}", "map", {"map_id": f"long.map.{i}", "cols": 14, "rows": 10, "brief": place,
                                "objects": [{"id": "fire", "ref": "world_object.env.campfire", "what": "костёр или очаг"}]})
        add(f"art-{i}", "svg_map", {"map_job": f"{LONG}--map-{i}", "theme": f"{place}; славянское фэнтези",
                                    "labels": {"fire": "костёр"}}, [f"map-{i}"])
    return n


def long_report() -> str:
    """Stability and resources of the `long` group, from the queue records and the event log."""
    q = jobs.Queue()
    js = [j for j in q.all() if j.get("group") == LONG]
    events = []
    ev = q.root / "events.jsonl"
    if ev.is_file():
        for line in ev.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
    mine = {j["id"] for j in js}
    done_events: dict[str, int] = {}
    for e in events:
        if e.get("job") in mine and e.get("event") == "done":
            done_events[e["job"]] = done_events.get(e["job"], 0) + 1
    atts = sorted((a for j in js for a in j["attempts"] if a.get("started")), key=lambda a: a["started"])
    res = [(a["started"], a.get("resources") or {}) for a in atts if a.get("resources")]

    def series(key: str) -> dict:
        xs = [r.get(key) for _, r in res if r.get(key) is not None]
        if not xs:
            return {}
        k = max(1, len(xs) // 10)
        return {"first": xs[0], "last": xs[-1], "min": min(xs), "max": max(xs),
                "first_tenth": round(statistics.mean(xs[:k]), 1), "last_tenth": round(statistics.mean(xs[-k:]), 1)}

    status: dict[str, int] = {}
    for j in js:
        status[j["status"]] = status.get(j["status"], 0) + 1
    llm = [j for j in js if j["kind"] != "assemble"]
    done = [j for j in llm if j["status"] == "done"]
    out = {
        "jobs": len(js), "status": status,
        "first_try": sum(1 for j in done if j.get("first_try")), "done": len(done), "llm_jobs": len(llm),
        "attempts": len(atts),
        "runtime_errors": [p["message"][:160] for a in atts for p in a.get("problems", []) if p.get("code") in ("runtime", "crash")],
        "cancelled_attempts": sum(1 for a in atts if a.get("outcome") == "cancelled"),
        "interrupted_attempts": sum(1 for a in atts if a.get("outcome") == "interrupted"),
        "regenerated_after_accept": {k: v for k, v in done_events.items() if v > 1},
        "recovered": sum(1 for e in events if e.get("job") in mine and e.get("event") == "recovered"),
        "requeued": sum(1 for e in events if e.get("job") in mine and e.get("event") == "requeued"),
        "worker_starts": [e["t"] for e in events if e.get("event") == "worker_start" and atts and e["t"] >= atts[0]["started"]],
        "span": [atts[0]["started"], atts[-1]["started"]] if atts else None,
        "busy_minutes": round(sum(a.get("wall_s", 0) for a in atts) / 60, 1),
        "gen_tps_median": _med([(a.get("metrics") or {}).get("gen_tps") for a in atts]),
        "vram_used_mb": series("vram_used_mb"), "server_rss_mb": series("server_rss_mb"),
        "worker_rss_mb": series("worker_rss_mb"),
    }
    path = ROOT / "test-results" / "llm" / "long_run.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return json.dumps(out, ensure_ascii=False, indent=1)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.llm bench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("run")
    s.add_argument("--models", required=True)
    sub.add_parser("report")
    s = sub.add_parser("long")
    s.add_argument("--model", required=True)
    sub.add_parser("long-report")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        run([m.strip() for m in a.models.split(",") if m.strip()])
    elif a.cmd == "long":
        print(f"submitted {long_submit(a.model)} jobs (group {LONG}); start: python -m tools.llm work --detach --keep")
    elif a.cmd == "long-report":
        print(long_report())
    else:
        print(report())
    return 0
