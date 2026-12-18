"""Map backgrounds of the shipped campaigns (night task §11): the local model draws a themed TILE SET, the code lays
it out by the map's own mask into a PNG, strictly top-down.

    python -m tools.llm mapart submit  [--campaign witches,shadow_kingdom]   # queue one tile-set job per theme
    python -m tools.llm mapart compose [--campaign …] [--sheet out.png]     # PNG per map + media manifest + map.image

Only the terrain is drawn (floor variants, walls, small decor): objects, characters, doors and secrets are drawn by
the game on top, so a closed area never carries a hidden thing in its background. The geometry comes from the map
(``blocked``), never from the model; every background is checked against the mask (walls darker than floor in at
least 97% of the cells, sampled like the renderer does). The PNG and an ``asset_manifest.json``
(tablebound.local_asset_manifest/1, licence "original") go to ``backend/content/campaigns/<id>/media/``; the
built-in install imports that pack through the ordinary validated media import, and each map names its picture in
``image`` — one source for the game, the GM, the public table and the workshop preview.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Any

from . import client, schemas, svg
from .config import ROOT
from .jobs import Handler, Queue, Request, handler, result

TILE = 64                                   # model tile = one map cell at the maps' cell_px
VIEW = f"0 0 {TILE} {TILE}"
CAMPAIGNS = ROOT / "backend" / "content" / "campaigns"
SYSTEM = ("Ты — художник плиток для настольной игры Table Bound. Рисуешь компактный SVG вида строго сверху. "
          "Отвечай строго в заданном формате JSON.")

# theme -> what the place is (prompt) ; maps -> theme. Slavic village/forest/mill/mountain for «Ведьмы»,
# palace/passages/garden/street for «Царство теней» (original drawings, no assets of other games).
THEMES: dict[str, str] = {
    "village": "славянская деревня на ярмарке: пол — сочная трава и утоптанная тропа; непроходимое — соломенные крыши хат "
               "(вид сверху: золотисто-бурая солома штрихами, тёмный конёк); декор — пучки травы, ромашки, щепа, лужица",
    "forest": "ночной славянский лес: пол — мох, опавшие листья, хвоя; непроходимое — густые кроны деревьев сверху "
              "(тёмно-зелёные округлые купы с тенью); декор — папоротник, гриб, корень, камешки",
    "mill": "заброшенная водяная мельница у омута: пол — мокрые потемневшие доски и ил; непроходимое — замшелые "
            "каменные стены; декор — тина, обломок доски, кувшинка, лужа",
    "mountain": "Лысая гора ночью: пол — серый камень и сухая трава; непроходимое — тёмные скалы сверху (грани, трещины); "
                "декор — валун, кости, сухой куст, светлячок",
    "hut": "изба ведьмы изнутри: пол — широкие деревянные половицы; непроходимое — бревенчатые стены и печь сверху; "
           "декор — пучок трав, черепок, коврик-дорожка, свеча",
    "palace": "древний дворец Валузии: пол — полированный мрамор с узором плит; непроходимое — массивная резная каменная "
              "кладка с золотой полосой; декор — лепесток розы, трещина, золотая инкрустация, ковровая кайма",
    "passages": "тайные ходы внутри дворцовых стен: пол — тёмные неровные каменные плиты; непроходимое — грубая тёмная "
                "скальная кладка; декор — паутина, капля воды, обломок, бледный гриб",
    "garden": "ночной дворцовый сад: пол — дорожка из гравия и подстриженный газон; непроходимое — живая изгородь и "
              "кусты сверху; декор — опавшие лепестки, фонарик, камешек, лист",
    "street": "праздничная улица древней столицы: пол — брусчатка; непроходимое — красные черепичные крыши домов сверху; "
              "декор — роза, конфетти, монета, пятно воды",
    "study": "кабинет советника: пол — тёмный дубовый паркет ёлочкой; непроходимое — книжные шкафы сверху; "
             "декор — свиток, перо, чернильное пятно, ковёр",
}
MAPS: dict[str, dict[str, str]] = {
    "witches": {"wt.map.fair": "village", "wt.map.yard": "village", "wt.map.epilogue": "village",
                "wt.map.forest": "forest", "wt.map.mill": "mill", "wt.map.mountain": "mountain",
                "wt.map.hut": "hut", "wt.map.cellar": "hut"},
    "shadow_kingdom": {"sk.map.hall": "palace", "sk.map.council": "palace", "sk.map.epilogue": "palace",
                       "sk.map.tu_chamber": "palace", "sk.map.passages": "passages", "sk.map.ambush": "passages",
                       "sk.map.accursed": "passages", "sk.map.garden": "garden", "sk.map.street": "street",
                       "sk.map.study": "study"},
}
FLOORS, DECOR = 3, 4


def job_id(theme: str) -> str:
    return f"mapart--tiles-{theme}"


# ------------------------------------------------------------------------------ the model's tile set

def _lum(rgba: list[int]) -> float:
    r, g, b = rgba[:3]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@handler("svg_tileset")
class SvgTileset(Handler):
    """params: theme (key of THEMES). The model draws floor ×3, wall ×2, decor ×4 (transparent) as 64×64 SVG
    fragments; the code renders each one and checks: floors and walls fill the tile, walls are clearly darker than
    floors, decor leaves the corners transparent. Tiles are rendered to PNG in the job folder."""

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        theme = job["params"]["theme"]
        arr = lambda n: {"type": "array", "items": schemas.STR, "minItems": n, "maxItems": n}  # noqa: E731
        sch = schemas.object_schema({"floor": arr(FLOORS), "wall": arr(2), "decor": arr(DECOR)})
        task = (f"Нарисуй набор плиток для карты местности, вид строго сверху (как на настольной карте), без перспективы и "
                f"без теней на сторону. Место: {THEMES[theme]}.\n"
                f"Каждая плитка — фрагмент SVG (только элементы, без тега <svg>) в квадрате 0…{TILE} × 0…{TILE}; плитки "
                "кладутся рядом друг с другом по сетке и могут поворачиваться на 90°, поэтому рисунок пола не должен иметь "
                "явной стороны и края должны стыковаться.\n"
                f"- floor — {FLOORS} варианта пола одной местности (основной, чуть другой, с мелкой деталью): залей квадрат "
                "целиком (первый элемент — rect 0 0 64 64), затем 8–25 мелких фигур фактуры (штрихи, пятна, швы) близких "
                "оттенков. Пол светлый или средний по яркости.\n"
                "- wall — 2 варианта непроходимого: залито целиком, заметно ТЕМНЕЕ пола (яркость в 2–3 раза ниже), с "
                "фактурой из 8–25 фигур.\n"
                f"- decor — {DECOR} мелких украшения поверх пола: прозрачный фон (углы квадрата пустые), фигура не больше "
                "трети клетки, 3–12 элементов, мягкие цвета, не похоже на предмет, который можно взять.\n"
                "Разрешены только g, path, rect, circle, ellipse, line, polyline, polygon, linearGradient/radialGradient/stop. "
                "Никаких style, script, image, text, анимаций, внешних ссылок.")
        return Request(messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}],
                       schema=sch, temperature=job["params"].get("temperature", 0.6), max_tokens=9000)

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        d = client.parse_json(answer.content)
        named = [(f"floor{i}", svg.fragment(f)) for i, f in enumerate(d["floor"])] + \
                [(f"wall{i}", svg.fragment(f)) for i, f in enumerate(d["wall"])] + \
                [(f"decor{i}", svg.fragment(f)) for i, f in enumerate(d["decor"])]
        probs: list[dict] = []
        for name, frag in named:
            _, pr = svg.check(f'<svg xmlns="{svg.SVG_NS}" viewBox="{VIEW}">{frag}</svg>', view_box=VIEW,
                              max_bytes=7000, max_elements=60)
            probs += [dict(x, where=name, message=f"плитка {name}: {x['message']}") for x in pr]
        if [p for p in probs if p["level"] == "error"]:
            return {"tiles": dict(named)}, probs
        out = q.out(job["id"])
        corners = [[1, 1], [62, 1], [1, 62], [62, 62]]
        inner = [[16 + 8 * i, 16 + 8 * j] for i in range(5) for j in range(5)]
        rs = svg.render([{"svg": f'<svg xmlns="{svg.SVG_NS}" viewBox="{VIEW}">{frag}</svg>', "w": TILE, "h": TILE,
                          "scale": 1, "out": str(out / f"{name}.png"), "samples": corners + inner} for name, frag in named])
        lum: dict[str, float] = {}
        for (name, _), r in zip(named, rs):
            if not r.get("ok"):
                probs.append({"level": "error", "code": "render", "where": name, "message": f"плитка {name} не рисуется"})
                continue
            s = r["samples"]
            if name.startswith(("floor", "wall")):
                if min(p[3] for p in s) < 250:
                    probs.append({"level": "error", "code": "fill", "where": name,
                                  "message": f"плитка {name} должна быть залита целиком (первый элемент — rect 0 0 64 64)"})
                lum[name] = sum(_lum(p) for p in s[4:]) / len(s[4:])
            elif max(p[3] for p in s[:4]) > 10:
                probs.append({"level": "error", "code": "decor_bg", "where": name,
                              "message": f"у украшения {name} углы должны оставаться прозрачными (без фона)"})
        floors = [v for k, v in lum.items() if k.startswith("floor")]
        walls = [v for k, v in lum.items() if k.startswith("wall")]
        if floors and walls and max(walls) > min(floors) - 30:
            probs.append({"level": "error", "code": "contrast", "where": "wall",
                          "message": f"стены (яркость до {max(walls):.0f}) должны быть заметно темнее пола "
                                     f"(от {min(floors):.0f}): сделай wall темнее или пол светлее"})
        return {"tiles": dict(named), "luminance": {k: round(v, 1) for k, v in lum.items()}}, probs


# ------------------------------------------------------------------------------ composition

def _h(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _match(tile, ref):
    """``tile`` with the mean colour of ``ref`` (its own texture kept): variants differ in pattern, not in tone, so
    the floor reads as one surface instead of a patchwork of squares."""
    from PIL import Image, ImageStat

    a, b = ImageStat.Stat(tile.convert("RGB")).mean, ImageStat.Stat(ref.convert("RGB")).mean
    bands = [band.point(lambda v, d=b[i] - a[i]: max(0, min(255, int(v + d)))) for i, band in enumerate(tile.split()[:3])]
    return Image.merge("RGBA", (*bands, tile.split()[3]))


def compose(m: dict, tiles: Path, *, seed: str):
    """The PNG background of map ``m`` from the rendered tile files in ``tiles`` (Pillow image, cell = cell_px)."""
    from PIL import Image, ImageDraw, ImageFilter

    cols, rows = m["grid"]["cols"], m["grid"]["rows"]
    C = int(round(m["grid"]["cell_px"]))
    load = lambda n: Image.open(tiles / f"{n}.png").convert("RGBA").resize((C, C), Image.LANCZOS)  # noqa: E731
    floor = [load(f"floor{i}") for i in range(FLOORS)]
    wall = [load(f"wall{i}") for i in range(2)]
    floor = [floor[0]] + [_match(t, floor[0]) for t in floor[1:]]
    wall = [wall[0], _match(wall[1], wall[0])]
    decor = [load(f"decor{i}") for i in range(DECOR)]
    blocked = m["blocked"]
    is_wall = lambda x, y: not (0 <= x < cols and 0 <= y < rows) or blocked[y][x] == "#"  # noqa: E731
    img = Image.new("RGBA", (cols * C, rows * C), (0, 0, 0, 255))
    for y in range(rows):
        for x in range(cols):
            h = _h(seed, x, y)
            if is_wall(x, y):
                t = wall[0 if h % 5 else 1]
            else:
                t = floor[0 if h % 20 < 13 else (1 if h % 20 < 19 else 2)]
                t = t.rotate(90 * ((h >> 4) % 4))
            img.alpha_composite(t, (x * C, y * C))
    # soft contact shadow of the walls on the floor next to them (strictly top-down, no direction)
    shade = Image.new("L", img.size, 0)
    sd = ImageDraw.Draw(shade)
    for y in range(rows):
        for x in range(cols):
            if is_wall(x, y):
                sd.rectangle([x * C, y * C, (x + 1) * C - 1, (y + 1) * C - 1], fill=150)
    shade = shade.filter(ImageFilter.GaussianBlur(C * 0.16))
    dark = Image.new("RGBA", img.size, (8, 8, 10, 255))
    mask = Image.new("L", img.size, 0)
    for y in range(rows):                      # only the floor gets the shadow; walls keep their own look
        for x in range(cols):
            if not is_wall(x, y):
                mask.paste(shade.crop((x * C, y * C, (x + 1) * C, (y + 1) * C)), (x * C, y * C))
    img = Image.composite(dark, img, mask.point(lambda v: int(v * 0.55)))
    # broad, soft light variation over the whole place (breaks the grid of identical tiles; top-down, no direction)
    rnd0 = random.Random(_h(seed, "light"))
    low = Image.new("L", (max(2, cols // 3 + 2), max(2, rows // 3 + 2)))
    low.putdata([rnd0.randrange(0, 256) for _ in range(low.width * low.height)])
    low = low.resize(img.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(C * 0.8))
    lit = Image.new("RGBA", img.size, (255, 244, 220, 255))
    img = Image.composite(lit, img, low.point(lambda v: int(v * 0.09)))
    img = Image.composite(dark, img, low.point(lambda v: int((255 - v) * 0.12)))
    # a little decor on some floor cells, never on the entry/exit cells
    marks = {(p["cell"]["x"], p["cell"]["y"]) for p in m.get("points", [])}
    rnd = random.Random(_h(seed, "decor"))
    for y in range(rows):
        for x in range(cols):
            if is_wall(x, y) or (x, y) in marks or _h(seed, "d", x, y) % 100 >= 24:
                continue
            d = decor[rnd.randrange(DECOR)].rotate(90 * rnd.randrange(4))
            k = rnd.uniform(0.7, 1.0)
            d = d.resize((int(C * k), int(C * k)), Image.LANCZOS)
            img.alpha_composite(d, (x * C + rnd.randrange(0, C - d.width + 1), y * C + rnd.randrange(0, C - d.height + 1)))
    return img.convert("RGB")


def agreement(m: dict, img) -> tuple[float, list[str]]:
    """Background vs mask, sampled the way the engine renderer sees it: each wall cell must read darker than each
    floor cell by the split between the two medians (≥ 97% of cells)."""
    C = int(round(m["grid"]["cell_px"]))
    px = img.load()
    vals: dict[tuple[int, int], float] = {}
    for y, row in enumerate(m["blocked"]):
        for x, _ in enumerate(row):
            pts = [(x * C + C // 2, y * C + C // 2), (x * C + C // 4, y * C + C // 4), (x * C + 3 * C // 4, y * C + C // 4),
                   (x * C + C // 4, y * C + 3 * C // 4), (x * C + 3 * C // 4, y * C + 3 * C // 4)]
            vals[(x, y)] = sorted(_lum(list(px[p])) for p in pts)[2]
    walls = sorted(v for (x, y), v in vals.items() if m["blocked"][y][x] == "#")
    floors = sorted(v for (x, y), v in vals.items() if m["blocked"][y][x] != "#")
    if not walls or not floors:
        return 1.0, []
    cut = (walls[len(walls) // 2] + floors[len(floors) // 2]) / 2
    bad = [f"({x},{y})" for (x, y), v in vals.items() if (m["blocked"][y][x] == "#") != (v < cut)]
    return 1 - len(bad) / len(vals), bad


def asset_id(map_id: str) -> str:
    return f"{map_id}.bg".replace("_", "-")


def compose_campaign(cid: str, q: Queue, sheet: list | None = None) -> dict:
    folder = CAMPAIGNS / cid
    media = folder / "media"
    media.mkdir(exist_ok=True)
    report: dict[str, Any] = {}
    entries = []
    for map_id, theme in MAPS[cid].items():
        mp = folder / "maps" / f"{map_id}.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        res = result(q, job_id(theme))
        if res is None:
            report[map_id] = {"error": f"no tile set for {theme} (run: mapart submit, then work)"}
            continue
        img = compose(m, q.out(job_id(theme)), seed=f"{cid}/{map_id}")
        share, bad = agreement(m, img)
        report[map_id] = {"theme": theme, "agreement": round(share, 3), "mismatch": bad[:10], "size": list(img.size)}
        if share < 0.97:
            report[map_id]["error"] = "the picture does not follow the mask"
            continue
        aid = asset_id(map_id)
        out = media / f"{aid}.png"
        img.save(out, "PNG", optimize=True)
        data = out.read_bytes()
        entries.append({"id": aid, "status": "selected", "kind": "map", "file": out.name, "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "license": "original",
                        "author": "Tablebound (локальная генерация: плитки — локальная модель, сборка — код)",
                        "attribution": "", "tags": [cid, theme, "background"],
                        "source": {"tool": "tools/llm/mapart.py", "tileset_job": job_id(theme)},
                        "transformations": ["tile layout by the map mask", "contact shadow", "decor scatter"]})
        if m.get("image") != aid:
            m["image"] = aid
            text = mp.read_text(encoding="utf-8")
            mp.write_text(json.dumps(m, ensure_ascii=False, indent=1) + ("\n" if text.endswith("\n") else ""), encoding="utf-8")
        if sheet is not None:
            sheet.append((f"{cid} · {map_id} · {theme}", out))
    mpath = media / "asset_manifest.json"
    others = [e for e in (json.loads(mpath.read_text(encoding="utf-8")).get("assets", []) if mpath.exists() else [])
              if e.get("kind") != "map"]          # the voice-over (tools/llm/voice.py) shares the manifest
    mpath.write_text(json.dumps(
        {"schema": "tablebound.local_asset_manifest/1", "assets": entries + others}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    return report


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.llm mapart")
    ap.add_argument("action", choices=["submit", "compose"])
    ap.add_argument("--campaign", default="witches,shadow_kingdom")
    ap.add_argument("--sheet", default="")
    a = ap.parse_args(argv)
    q = Queue()
    camps = [c for c in a.campaign.split(",") if c]
    if a.action == "submit":
        for theme in sorted({t for c in camps for t in MAPS[c].values()}):
            r = q.submit(job_id(theme), "svg_tileset", {"theme": theme}, max_attempts=4, group="mapart")
            print(r["id"], r["status"])
        return 0
    sheet: list = []
    rep = {c: compose_campaign(c, q, sheet) for c in camps}
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if a.sheet and sheet:
        from PIL import Image, ImageDraw
        W = 900
        thumbs = []
        for title, p in sheet:
            im = Image.open(p)
            k = W / im.width
            thumbs.append((title, im.resize((W, int(im.height * k)))))
        H = sum(t.height + 28 for _, t in thumbs)
        out = Image.new("RGB", (W, H), (20, 22, 26))
        y = 0
        dr = ImageDraw.Draw(out)
        for title, t in thumbs:
            dr.text((8, y + 6), title, fill=(230, 230, 230))
            out.paste(t, (0, y + 28))
            y += t.height + 28
        out.save(a.sheet)
    return 1 if any("error" in v for r in rep.values() for v in r.values()) else 0
