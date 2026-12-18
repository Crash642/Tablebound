"""Task kinds of the queue (see jobs.Handler). Each builds a small prompt from the context levels and accepts the
answer only through the project's validators.

defs      game definitions of given kinds in the library format (schema narrowed to existing ids)
json      a structured analysis / planning answer; acceptance by a named acceptor (pipeline stages register theirs)
prose     Russian prose (narration, descriptions) with length and language checks
svg_icon  an icon in the game's pictogram format (24×24, flat, top-down), rendered and checked
map       map geometry (MapDef): mask, entry/exit points, object cells; validated by the engine and a BFS
svg_map   the drawing of a given map; walls/floor must agree with the engine mask cell by cell
"""

from __future__ import annotations

import json
import re
from collections import deque
from typing import Any, Callable

from . import checks, client, context, schemas, svg
from .jobs import Handler, Queue, Request, handler, result
from app.game.builtin_campaigns import core_catalog, load_all, catalog_for
from app.game.catalog import Catalog
from app.game.world import MapDef

SYSTEM = ("Ты — генератор игрового контента для настольной игры Table Bound. Отвечай строго в заданном формате JSON. "
          "Пиши по-русски, живо и конкретно, без канцелярита и штампов. Используй только механики из схемы.")


# ------------------------------------------------------------------------------ helpers

_BASE: Catalog | None = None


def base_catalog() -> Catalog:
    """Core corpus + every built-in campaign: what new content may reference and must not collide with."""
    global _BASE
    if _BASE is None:
        _BASE = catalog_for(load_all(), core_catalog())
    return _BASE


def campaign_defs(q: Queue, campaign: str | None) -> list[dict]:
    if not campaign:
        return []
    p = q.root / "campaigns" / campaign / "defs.json"
    return json.loads(p.read_text(encoding="utf-8"))["definitions"] if p.is_file() else []


def catalog_with(q: Queue, campaign: str | None) -> Catalog:
    from pydantic import TypeAdapter
    from app.game.catalog import Definition

    base = base_catalog()
    extra = campaign_defs(q, campaign)
    if not extra:
        return base
    ta = TypeAdapter(Definition)
    return Catalog(defs={**base.defs, **{d["id"]: ta.validate_python(d) for d in extra}})


def registry(q: Queue, campaign: str | None) -> context.Registry | None:
    return context.Registry(q.root / "campaigns" / campaign / "registry.json") if campaign else None


def _known(q: Queue, campaign: str | None, planned: dict[str, str] | None) -> dict[str, list[str]]:
    """Ids a reference may use. A campaign references only the core library and itself (it must stay
    self-contained: another campaign's story objects are not installed with it)."""
    if campaign:
        known: dict[str, list[str]] = {}
        for d in context.corpus():
            known.setdefault(d["kind"], []).append(d["id"])
    else:
        known = {k: list(v) for k, v in context.known_ids().items()}
    for d in campaign_defs(q, campaign):
        known.setdefault(d["kind"], []).append(d["id"])
    for i, k in (planned or {}).items():
        known.setdefault(k, []).append(i)
    return known


def _deps_text(q: Queue, job: dict) -> str:
    """Accepted results of the jobs this one depends on, when the job asks for them (`use_deps`)."""
    parts = []
    for d in job["params"].get("use_deps", []):
        r = result(q, d)
        if r is not None:
            parts.append(f"### Результат этапа «{d}»\n" + json.dumps(r, ensure_ascii=False, indent=0)[:6000])
    return "\n\n".join(parts)


def _problems(probs: list[checks.Problem]) -> list[dict]:
    return [p.as_dict() for p in probs]


# ------------------------------------------------------------------------------ defs

@handler("defs")
class Defs(Handler):
    """params: kinds, brief, count, prefix, campaign?, planned? {id: kind}, rework? [ids], examples? n"""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        kinds = p["kinds"]
        known = _known(q, p.get("campaign"), p.get("planned"))
        sch = schemas.definition_schema(kinds, known, prefix=None if p.get("rework") else p.get("prefix"),
                                        min_items=1, max_items=max(1, p.get("count", 3)))
        ex = []
        for k in kinds:
            ex += context.examples(k, p.get("examples", 2))
        reg = registry(q, p.get("campaign"))
        ctx = [context.project_brief()]
        if reg is not None and reg.brief():
            ctx.append("## Кампания\n" + reg.brief())
        if p.get("rework"):
            cat = catalog_with(q, p.get("campaign"))
            olds = [context.prune(cat.defs[i].model_dump(mode="json")) for i in p["rework"] if i in cat.defs]
            ctx.append("## Переработай эти определения (сохрани id и вид)\n" + json.dumps(olds, ensure_ascii=False))
        refs = p.get("reference_kinds", [])
        for k in refs:
            ctx.append(f"## Существующие {k} (можно ссылаться)\n" + context.digest(k))
        deps = _deps_text(q, job)
        if deps:
            ctx.append(deps)
        ctx.append("## Примеры правильного формата\n" + "\n".join(json.dumps(e, ensure_ascii=False) for e in ex))
        prefix = p.get("prefix")
        task = (f"## Задача\n{p['brief']}\n\nВерни объект {{\"definitions\": [...]}} — {p.get('count', 3)} шт., "
                f"виды: {', '.join(kinds)}." + (f" Все id начинаются с «{prefix}»." if prefix and not p.get("rework") else ""))
        if p.get("planned"):
            task += "\nЗаранее запланированные id (используй именно их): " + ", ".join(f"{i} ({k})" for i, k in p["planned"].items())
        return Request(messages=[{"role": "system", "content": SYSTEM},
                                 {"role": "user", "content": "\n\n".join(ctx) + "\n\n" + task}],
                       schema=sch, temperature=p.get("temperature", 0.7), max_tokens=p.get("max_tokens", 6000))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        p = job["params"]
        data = client.parse_json(answer.content)
        defs = data.get("definitions", [])
        base = catalog_with(q, p.get("campaign"))
        if p.get("rework"):
            base = Catalog(defs={i: d for i, d in base.defs.items()})
        out, probs = checks.check_definitions(defs, base, prefix=None if p.get("rework") else p.get("prefix"),
                                              rework=bool(p.get("rework")))
        if p.get("planned"):
            missing = [i for i in p["planned"] if i not in {d["id"] for d in out}]
            for i in missing:
                probs.append(checks.Problem("error", "planned_missing", i, "запланированный id отсутствует в ответе"))
        want = p.get("count")
        if want and not p.get("rework") and len(defs) < want:
            probs.append(checks.Problem("error", "count", "definitions", f"нужно {want} определений, получено {len(defs)}"))
        return {"definitions": out}, _problems(probs)

    def on_done(self, job: dict, q: Queue, res: Any) -> None:
        camp = job["params"].get("campaign")
        if not camp:
            return
        path = q.root / "campaigns" / camp / "defs.json"
        cur = campaign_defs(q, camp)
        by = {d["id"]: d for d in cur}
        for d in res["definitions"]:
            by[d["id"]] = d
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"campaign": camp, "definitions": list(by.values())}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(path)
        reg = registry(q, camp)
        reg.add_ids(res["definitions"])
        reg.save()


# ------------------------------------------------------------------------------ json (analysis / planning)

ACCEPTORS: dict[str, Callable[[dict, Queue, Any], list[dict]]] = {}
DONE_HOOKS: dict[str, Callable[[dict, Queue, Any], None]] = {}


def _registered(name: str | None) -> None:
    """Acceptors live next to the code that plans the jobs (bench, pipeline); a separate worker imports them here."""
    if name and name not in ACCEPTORS:
        from . import bench, pipeline  # noqa: F401


@handler("json")
class Json(Handler):
    """params: prompt, schema, acceptor?, context? [project|campaign|deps], source?, think?, max_tokens?"""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        ctx = []
        levels = p.get("context", [])
        if "project" in levels:
            ctx.append(context.project_brief())
        reg = registry(q, p.get("campaign"))
        if "campaign" in levels and reg is not None and reg.brief():
            ctx.append("## Кампания\n" + reg.brief())
        if p.get("source"):
            ctx.append("## Исходный текст\n" + p["source"])
        deps = _deps_text(q, job)
        if deps:
            ctx.append(deps)
        return Request(messages=[{"role": "system", "content": p.get("system", SYSTEM)},
                                 {"role": "user", "content": "\n\n".join(ctx + ["## Задача\n" + p["prompt"]])}],
                       schema=p["schema"], temperature=p.get("temperature", 0.5), think=p.get("think", False),
                       max_tokens=p.get("max_tokens", 4096), timeout=p.get("timeout", 900))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        data = client.parse_json(answer.content)
        name = job["params"].get("acceptor")
        _registered(name)
        probs = ACCEPTORS[name](job, q, data) if name else []
        return data, probs

    def on_done(self, job: dict, q: Queue, res: Any) -> None:
        name = job["params"].get("acceptor")
        _registered(name)
        if name in DONE_HOOKS:
            DONE_HOOKS[name](job, q, res)


# ------------------------------------------------------------------------------ prose

@handler("prose")
class Prose(Handler):
    """params: prompt, source?, min_chars, max_chars, campaign?"""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        ctx = []
        if p.get("source"):
            ctx.append("## Исходный текст\n" + p["source"])
        reg = registry(q, p.get("campaign"))
        if reg is not None and reg.brief():
            ctx.append("## Кампания\n" + reg.brief())
        sch = schemas.object_schema({"text": schemas.STR})
        return Request(messages=[{"role": "system", "content": SYSTEM},
                                 {"role": "user", "content": "\n\n".join(ctx + ["## Задача\n" + p["prompt"] +
                                  f"\nОбъём: {p.get('min_chars', 300)}–{p.get('max_chars', 1200)} символов. "
                                  "Верни {\"text\": \"...\"}."])}],
                       schema=sch, temperature=p.get("temperature", 0.8), max_tokens=p.get("max_tokens", 3000))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        p = job["params"]
        text = client.parse_json(answer.content)["text"].strip()
        probs = [x.as_dict() for x in checks.text_problems("text", "text", text)]
        n = len(text)
        if n < p.get("min_chars", 300) * 0.8 or n > p.get("max_chars", 1200) * 1.25:
            probs.append({"level": "error", "code": "length", "where": "text",
                          "message": f"объём {n} символов, нужно {p.get('min_chars', 300)}–{p.get('max_chars', 1200)}"})
        return {"text": text}, probs


# ------------------------------------------------------------------------------ svg icon

ICON_STYLE = ("Стиль игры: плоская пиктограмма вида строго сверху в квадрате 24×24, без перспективы и теней, "
              "толстый тёмный контур #1b1612 (stroke-width 1–1.5), насыщенные заливки из палитры: дерево #8b5a2b/#b4823f/#5a3818, "
              "латунь #d0a640, железо #9aa1aa, камень #8f8b84/#5c5953, бумага #eadfbe, огонь #f09a30/#ffd45c, вода #4f93cc, "
              "листва #3f7035/#23401e, магия #8e6bd8/#c7b4ff. Силуэт должен читаться при размере 24 пикселя: 3–10 крупных фигур, "
              "без мелких деталей и текста. Разрешены только элементы svg, g, path, rect, circle, ellipse, line, polyline, polygon, "
              "linearGradient/radialGradient/stop и анимации animate/animateTransform. Никаких style, script, image, text, внешних ссылок.")


@handler("svg_icon")
class SvgIcon(Handler):
    """params: subject (what to draw), note?, animated? (simple SMIL loop), out_png?"""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        anim = (" Добавь простую бесконечную SMIL-анимацию (animate/animateTransform, repeatCount=\"indefinite\"): "
                + p["animated"]) if p.get("animated") else ""
        sch = schemas.object_schema({"name": schemas.STR, "svg": schemas.STR})
        task = (f"Нарисуй SVG-иконку: {p['subject']}. {p.get('note', '')}{anim}\n"
                "Корневой элемент: <svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\">. "
                "Верни {\"name\": \"короткое русское название\", \"svg\": \"<svg ...>...</svg>\"}.")
        return Request(messages=[{"role": "system", "content": SYSTEM + " " + ICON_STYLE},
                                 {"role": "user", "content": task}],
                       schema=sch, temperature=p.get("temperature", 0.5), max_tokens=p.get("max_tokens", 3000))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        p = job["params"]
        data = client.parse_json(answer.content)
        code = svg.normalize(data["svg"])
        facts, probs = svg.check(code, view_box="0 0 24 24", max_bytes=8000, max_elements=60)
        if p.get("animated") and not facts.get("animated"):
            probs.append({"level": "error", "code": "no_animation", "where": "svg", "message": "нужна SMIL-анимация"})
        out = q.out(job["id"])
        if not [x for x in probs if x["level"] == "error"]:
            r = svg.render([{"svg": code, "w": 24, "h": 24, "scale": 4, "out": str(out / "icon96.png"),
                             "samples": [[x + 0.5, y + 0.5] for y in range(0, 24, 2) for x in range(0, 24, 2)]}])[0]
            if not r.get("ok"):
                probs.append({"level": "error", "code": "render", "where": "svg", "message": r.get("error", "")[:200]})
            else:
                drawn = sum(1 for s in r["samples"] if s[3] > 0)
                facts["coverage"] = round(drawn / len(r["samples"]), 2)
                if facts["coverage"] < 0.12:
                    probs.append({"level": "error", "code": "too_small", "where": "svg",
                                  "message": "рисунок занимает слишком малую часть квадрата 24×24 — увеличь фигуры"})
        return {"name": data["name"], "svg": code, "facts": facts}, probs


# ------------------------------------------------------------------------------ map geometry

def _bfs(blocked: list[str], start: tuple[int, int]) -> set[tuple[int, int]]:
    """Floor reachable from `start` by the game's movement rule (app.game.grid): eight neighbours, but a
    diagonal step may not cut the corner between two blocked orthogonal cells."""
    rows, cols = len(blocked), len(blocked[0])
    seen, dq = {start}, deque([start])
    while dq:
        x, y = dq.popleft()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if dx and dy and blocked[y][nx] == "#" and blocked[ny][x] == "#":
                    continue
                if (nx, ny) not in seen and 0 <= nx < cols and 0 <= ny < rows and blocked[ny][nx] == ".":
                    seen.add((nx, ny))
                    dq.append((nx, ny))
    return seen


def build_mask(cols: int, rows: int, walls: list[dict]) -> list[str]:
    """Border + wall rectangles -> the `blocked` mask (rectangles are clipped to the grid)."""
    g = [["#" if x in (0, cols - 1) or y in (0, rows - 1) else "." for x in range(cols)] for y in range(rows)]
    for w in walls:
        for y in range(max(0, w["y"]), min(rows, w["y"] + w["h"])):
            for x in range(max(0, w["x"]), min(cols, w["x"] + w["w"])):
                g[y][x] = "#"
    return ["".join(r) for r in g]


def seal(blocked: list[str], start: tuple[int, int]) -> list[str]:
    """Floor cells nobody can reach from the entry are walls in effect: write them as walls."""
    reach = _bfs(blocked, start)
    return ["".join(c if c == "#" or (x, y) in reach else "#" for x, c in enumerate(r)) for y, r in enumerate(blocked)]


def diagram(m: MapDef, mask: list[str], reach: set[tuple[int, int]]) -> str:
    marks = {(p.cell.x, p.cell.y): ("E" if p.kind == "entry" else "X") for p in m.points if p.cell}
    marks.update({(o.cell.x, o.cell.y): "o" for o in m.objects if o.cell})
    head = "   " + "".join(str(x % 10) for x in range(len(mask[0])))
    rows = [f"{y:2d} " + "".join(marks.get((x, y)) or ("#" if c == "#" else "." if (x, y) in reach else "~")
                                 for x, c in enumerate(r)) for y, r in enumerate(mask)]
    return "\n".join([head] + rows)


def settle(mask: list[str], points: list[dict], objects: list[dict], map_id: str) -> list[dict]:
    """Move every exit or object that stands in a wall, shares a cell or is cut off from the entry onto the
    nearest free floor cell the entry reaches (in place). A model often puts a throne *on* the dais it drew
    as a wall and repeats that on every repair; the fix is mechanical, so it is made here and reported as a
    warning. An entry in a wall is left alone: with no entry there is nothing to measure against."""
    entry = next((x["cell"] for x in points if x["kind"] == "entry"), None)
    if not entry or mask[entry["y"]][entry["x"]] == "#":
        return []
    reach = _bfs(mask, (entry["x"], entry["y"]))
    taken = {(entry["x"], entry["y"])}
    out = []
    for x in [p for p in points if p["kind"] != "entry"] + objects:
        c = (x["cell"]["x"], x["cell"]["y"])
        if c in reach and c not in taken:
            taken.add(c)
            continue
        free = sorted((abs(fx - c[0]) + abs(fy - c[1]), fy, fx) for fx, fy in reach if (fx, fy) not in taken)
        if not free:
            continue
        _, fy, fx = free[0]
        x["cell"] = {"x": fx, "y": fy}
        taken.add((fx, fy))
        out.append({"level": "warning", "code": "settled", "where": map_id,
                    "message": f"{x['id']} перенесён с ({c[0]},{c[1]}) на свободную клетку ({fx},{fy})"})
    return out


def map_problems(m: MapDef, raw_blocked: list[str] | None = None) -> list[dict]:
    """Errors of a generated map. `raw_blocked` — the mask before sealing (reachability is judged on it)."""
    probs = []
    P = lambda code, msg: probs.append({"level": "error", "code": code, "where": m.id, "message": msg})  # noqa: E731
    if m.grid is None:
        P("no_grid", "карте нужна сетка")
        return probs
    mask = raw_blocked or m.blocked
    entries = [p for p in m.points if p.kind == "entry" and p.cell]
    if not entries:
        P("no_entry", "нужна точка входа (kind entry)")

    def near(x: int, y: int) -> str:
        free = [(abs(fx - x) + abs(fy - y), fx, fy) for fy, r in enumerate(mask) for fx, c in enumerate(r) if c == "."]
        if not free:
            return ""
        _, fx, fy = min(free)
        return f"; ближайшая свободная клетка — ({fx},{fy})"

    def blocked(x: int, y: int) -> bool:
        return mask[y][x] == "#"

    for p in list(m.points) + list(m.objects):
        if p.cell and blocked(p.cell.x, p.cell.y):
            P("in_wall", f"{p.id} стоит в стене ({p.cell.x},{p.cell.y}){near(p.cell.x, p.cell.y)} — сдвинь его или стену")
    cells = [(p.id, (p.cell.x, p.cell.y)) for p in list(m.points) + list(m.objects) if p.cell]
    if len({c for _, c in cells}) != len(cells):
        P("same_cell", "две точки или объекта стоят на одной клетке")
    if entries and not probs:
        reach = _bfs(mask, (entries[0].cell.x, entries[0].cell.y))
        inner = (m.grid.cols - 2) * (m.grid.rows - 2)
        for pid, c in cells:
            if c not in reach:
                P("unreachable", f"{pid} отрезан стенами от входа — оставь проход шириной хотя бы в клетку")
        if len(reach) < inner * 0.35:
            P("cramped", f"от входа доступно только {len(reach)} клеток из {inner}: стен слишком много")

    walls = sum(r[1:-1].count("#") for r in mask[1:-1])
    if walls < 4:
        P("no_inner_walls", "внутри карты нет препятствий: добавь стены комнат, деревья, заборы или воду")
    if probs and entries:
        e = entries[0].cell
        reach = _bfs(mask, (e.x, e.y)) if not blocked(e.x, e.y) else set()
        P("layout", "как сейчас выглядит карта (# стена, . пол, куда можно дойти от входа, ~ отрезанный пол, "
                    "E вход, X выход, o объект; слева номер строки y, сверху x по модулю 10):\n" + diagram(m, mask, reach) +
                    "\nСдвинь точку или объект на клетку пола; если они отрезаны — укороти или сдвинь прямоугольник стены "
                    "между ~ и ., чтобы появился проход.")
    return probs


@handler("map")
class MapGeometry(Handler):
    """params: brief, map_id, cols, rows, objects? [{id, ref, what}], points? [{id, kind, where}], campaign?

    The model lays out obstacles as rectangles and puts points/objects on cells; the mask is built by code
    (border walls + rectangles), so a map is always rectangular and closed. Floor the entry cannot reach is
    sealed as wall; a point or object that is cut off or stands in a wall is an error the model fixes."""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        cols, rows = p["cols"], p["rows"]
        objs = p.get("objects", [])
        cell = {"type": "object", "additionalProperties": False, "required": ["x", "y"],
                "properties": {"x": {"type": "integer", "minimum": 1, "maximum": cols - 2},
                               "y": {"type": "integer", "minimum": 1, "maximum": rows - 2}}}
        fixed = p.get("points") or [{"id": "entry", "kind": "entry", "where": "вход у края карты"},
                                    {"id": "exit", "kind": "exit", "where": "выход у противоположного края"}]
        point = schemas.object_schema({"id": {"enum": [x["id"] for x in fixed]}, "kind": {"enum": ["entry", "exit"]},
                                       "cell": cell})
        wall = schemas.object_schema({"what": schemas.STR,
                                      "x": {"type": "integer", "minimum": 1, "maximum": cols - 2},
                                      "y": {"type": "integer", "minimum": 1, "maximum": rows - 2},
                                      "w": {"type": "integer", "minimum": 1, "maximum": cols - 2},
                                      "h": {"type": "integer", "minimum": 1, "maximum": rows - 2}})
        objp = schemas.object_schema({"id": {"enum": [o["id"] for o in objs]} if objs else schemas.STR, "cell": cell})
        sch = schemas.object_schema({
            "name": schemas.STR, "description": schemas.STR,
            "walls": {"type": "array", "items": wall, "minItems": 2, "maxItems": 14},
            "points": {"type": "array", "items": point, "minItems": len(fixed), "maxItems": len(fixed)},
            "objects": {"type": "array", "items": objp, "minItems": len(objs), "maxItems": len(objs)},
            "tags": schemas.str_list(1, 4)})
        what = "\n".join(f"- {o['id']}: {o['what']}" for o in objs) or "- (нет)"
        pts = "\n".join(f"- {x['id']} ({x['kind']}): {x['where']}" for x in fixed)
        task = (f"Спланируй локацию для клеточной игры (строго вид сверху), поле {cols}×{rows} клеток: {p['brief']}\n"
                f"Координаты: x = 0…{cols - 1} слева направо, y = 0…{rows - 1} сверху вниз. Внешний край (x=0, x={cols - 1}, "
                f"y=0, y={rows - 1}) — уже стена.\n"
                "walls — непроходимые препятствия прямоугольниками {what, x, y, w, h} (стены комнат, заборы, деревья, "
                "скалы, вода): 3–10 штук, оставь между ними проходы шириной 1–2 клетки, не перегораживай поле целиком.\n"
                f"Точки (каждая ровно один раз, на свободной клетке у края поля, вход и выходы — у разных краёв):\n{pts}\n"
                f"Объекты — каждый на своей свободной клетке, не внутри прямоугольника стены и не в проходе:\n{what}\n"
                "tags — 1–3 темы из: indoor, outdoor, wood, stone, forest, village, field, ruins.")
        return Request(messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}],
                       schema=sch, temperature=p.get("temperature", 0.6), max_tokens=p.get("max_tokens", 3000))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        p = job["params"]
        d = client.parse_json(answer.content)
        cols, rows = p["cols"], p["rows"]
        refs = {o["id"]: o["ref"] for o in p.get("objects", [])}
        mask = build_mask(cols, rows, d["walls"])
        entry = next((x["cell"] for x in d["points"] if x["kind"] == "entry"), None)
        settled = settle(mask, d["points"], d["objects"], p["map_id"])
        raw = {"id": p["map_id"], "version": 1, "name": d["name"], "description": d["description"],
               "grid": {"cols": cols, "rows": rows, "cell_px": 64}, "blocked": mask,
               "points": d["points"],
               "objects": [{"id": o["id"], "ref": refs.get(o["id"], "world_object.env.campfire"), "cell": o["cell"]}
                           for o in d["objects"]],
               "tags": d["tags"], "setting": "fantasy"}
        try:
            m = MapDef.model_validate(raw)
        except ValueError as e:
            lines = [x.strip() for x in str(e).splitlines()[1:3]]
            return raw, [{"level": "error", "code": "schema", "where": p["map_id"], "message": " ".join(lines)[:300]}]
        probs = settled + map_problems(m)
        if p.get("points"):
            got = {x.id: x.kind for x in m.points}
            for x in p["points"]:
                if got.get(x["id"]) != x["kind"]:
                    probs.append({"level": "error", "code": "point_missing", "where": p["map_id"],
                                  "message": f"нужна точка {x['id']} вида {x['kind']}"})
        probs += [x.as_dict() for x in checks.text_problems(p["map_id"], "name", d["name"])]
        out = json.loads(m.model_dump_json())
        if entry and not any(x["level"] == "error" for x in probs):
            out["blocked"] = seal(mask, (entry["x"], entry["y"]))
        return out, probs


# ------------------------------------------------------------------------------ map drawing

MAP_CELL = 32
TILE = f"0 0 {MAP_CELL} {MAP_CELL}"


def _scoped(fragment: str, scope: str) -> str:
    """Make the ids of one tile unique in the composed map (gradients of different tiles must not collide)."""
    ids = re.findall(r'\bid="([A-Za-z0-9_\-]+)"', fragment)
    for i in ids:
        fragment = re.sub(rf'(id="|url\(#|href="#){re.escape(i)}\b', rf"\g<1>{scope}_{i}", fragment)
    return fragment


def compose_map(m: dict, tiles: dict) -> str:
    """The map picture: the model's tiles placed by the game geometry (one <use> per cell / object / point)."""
    cols, rows = m["grid"]["cols"], m["grid"]["rows"]
    C = MAP_CELL
    defs = [f'<g id="t_{k}">{_scoped(v, "t_" + k)}</g>' for k, v in
            [("floor", tiles["floor"]), ("floor2", tiles["floor_alt"]), ("wall", tiles["wall"]),
             ("entry", tiles["entry"]), ("exit", tiles["exit"])]]
    defs += [f'<g id="o_{o["id"]}">{_scoped(o["svg"], "o_" + o["id"])}</g>' for o in tiles["objects"]]
    body = []
    for y, row in enumerate(m["blocked"]):
        for x, c in enumerate(row):
            t = "wall" if c == "#" else ("floor2" if ((x * 73856093) ^ (y * 19349663)) % 9 < 2 else "floor")
            body.append(f'<use href="#t_{t}" x="{x * C}" y="{y * C}"/>')
    for p in m["points"]:
        body.append(f'<use href="#t_{"entry" if p["kind"] == "entry" else "exit"}" x="{p["cell"]["x"] * C}" y="{p["cell"]["y"] * C}"/>')
    have = {o["id"] for o in tiles["objects"]}
    for o in m["objects"]:
        if o["id"] in have:
            body.append(f'<use href="#o_{o["id"]}" x="{o["cell"]["x"] * C}" y="{o["cell"]["y"] * C}"/>')
    return (f'<svg xmlns="{svg.SVG_NS}" viewBox="0 0 {cols * C} {rows * C}"><defs>{"".join(defs)}</defs>'
            f'{"".join(body)}</svg>')


@handler("svg_map")
class SvgMap(Handler):
    """params: map (MapDef json) or map_job (id of a `map` job), theme, labels? {object id: what}

    The model draws the visual language of the place — floor (two variants), wall, entry/exit marks and one
    tile per object (fire/glow may be animated); the code lays the tiles out by the game's own mask, so the
    picture matches the geometry by construction. The render is still checked: walls must read as walls
    (dark) and floor as floor (light) in at least 97% of the cells."""

    def _map(self, job: dict, q: Queue) -> dict:
        p = job["params"]
        return p.get("map") or result(q, p["map_job"])

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        p = job["params"]
        m = self._map(job, q)
        labels = p.get("labels", {})
        ids = [o["id"] for o in m["objects"]]
        obj = schemas.object_schema({"id": {"enum": ids} if ids else schemas.STR, "svg": schemas.STR})
        sch = schemas.object_schema({"floor": schemas.STR, "floor_alt": schemas.STR, "wall": schemas.STR,
                                     "entry": schemas.STR, "exit": schemas.STR,
                                     "objects": {"type": "array", "items": obj, "minItems": len(ids), "maxItems": len(ids)}})
        objs = "\n".join(f"- {o['id']}: {labels.get(o['id'], o['id'])}" for o in m["objects"]) or "- (нет)"
        task = (f"Нарисуй набор плиток для карты локации, вид строго сверху, без перспективы: {p.get('theme', '')}\n"
                f"Каждая плитка — фрагмент SVG (только элементы, без тега <svg>) в квадрате 0…{MAP_CELL} × 0…{MAP_CELL}. "
                "Карта собирается из плиток по сетке игры.\n"
                "- floor и floor_alt — пол (два варианта, чтобы не было однообразно): светлый — доски #a07a4a/#8c6a3e/#b08a58, "
                "камень #9a958c/#b0aa9e или трава #6f8f4a/#7d9b55 с 2–5 штрихами фактуры; плитка залита целиком.\n"
                "- wall — непроходимое: тёмное (#2e2a26, #3a352f, швы #24201c, можно тёмную листву #1f2a1a), залито целиком.\n"
                "- entry и exit — метки входа и выхода поверх пола: прозрачный фон, стрелка или порог в центре, не больше половины клетки.\n"
                "- objects — по плитке на каждый объект поверх пола: прозрачный фон, яркая крупная пиктограмма вида сверху, "
                "занимает 70–90% клетки (примерно от 3 до 29 по каждой оси), контур #1b1612, 3–10 фигур. Огонь, свечение и магию оживи простой SMIL-анимацией "
                "(animate по opacity/r/fill, repeatCount=\"indefinite\", 1–3 с).\n"
                f"Объекты:\n{objs}\n"
                "Разрешены только g, path, rect, circle, ellipse, line, polyline, polygon, linearGradient/radialGradient/stop "
                "(внутри плитки), animate/animateTransform. Никаких style, script, image, text, внешних ссылок.")
        return Request(messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}],
                       schema=sch, temperature=p.get("temperature", 0.5), max_tokens=p.get("max_tokens", 6000))

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        m = self._map(job, q)
        d = client.parse_json(answer.content)
        for k in ("floor", "floor_alt", "wall", "entry", "exit"):
            d[k] = svg.fragment(d[k])
        for o in d["objects"]:
            o["svg"] = svg.fragment(o["svg"])
        probs: list[dict] = []
        facts: dict = {"tiles": {}}
        named = [(k, d[k]) for k in ("floor", "floor_alt", "wall", "entry", "exit")] + [(o["id"], o["svg"]) for o in d["objects"]]
        for name, frag in named:
            f, pr = svg.check(f'<svg xmlns="{svg.SVG_NS}" viewBox="{TILE}">{frag}</svg>', view_box=TILE,
                              max_bytes=6000, max_elements=60)
            facts["tiles"][name] = {"elements": f.get("elements"), "animated": f.get("animated")}
            probs += [dict(x, where=name, message=f"плитка {name}: {x['message']}") for x in pr]
        if len({o["id"] for o in d["objects"]}) != len(d["objects"]):
            probs.append({"level": "error", "code": "objects", "where": "objects", "message": "у каждого объекта — своя плитка"})
        code = compose_map(m, d)
        cols, rows = m["grid"]["cols"], m["grid"]["rows"]
        W, H = cols * MAP_CELL, rows * MAP_CELL
        facts["bytes"] = len(code.encode())
        if not [x for x in probs if x["level"] == "error"]:
            r = svg.render([{"svg": code, "w": W, "h": H, "scale": 1, "bg": "#ffffff",
                             "out": str(q.out(job["id"]) / "map.png"), "samples": svg.cell_samples(cols, rows, MAP_CELL)}])[0]
            if not r.get("ok"):
                probs.append({"level": "error", "code": "render", "where": "svg", "message": r.get("error", "")[:200]})
            else:
                share, bad = svg.geometry_agreement(m["blocked"], r["samples"])
                facts["agreement"] = round(share, 3)
                facts["mismatch"] = bad[:20]
                if share < 0.97:
                    probs.append({"level": "error", "code": "geometry", "where": "svg",
                                  "message": f"на картинке не различить стены и пол в {len(bad)} клетках (например: "
                                             f"{', '.join(bad[:6])}): wall должна быть тёмной, floor и floor_alt — светлыми, "
                                             "плитки объектов и меток — с прозрачным фоном"})
        return {"svg": code, "tiles": d, "facts": facts}, probs


from . import mapart  # noqa: E402,F401  (registers the svg_tileset handler: map backgrounds, §11)

__all__ = ["base_catalog", "catalog_with", "campaign_defs", "registry", "ACCEPTORS", "DONE_HOOKS", "map_problems", "build_mask", "seal", "compose_map"]
