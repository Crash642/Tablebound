"""SVG safety checks, rendering (Chromium via the e2e Playwright install) and the map geometry agreement check.

Safety is an allow-list: only drawing elements and SMIL animation, no scripts, no event handlers, no external or
cross-document references, no CSS (``style`` can carry ``url()``), no DOCTYPE/entities. A drawing that passes is
safe to inline in the game's interface.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .config import ROOT

SVG_NS = "http://www.w3.org/2000/svg"
TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "title", "desc", "defs",
        "linearGradient", "radialGradient", "stop", "animate", "animateTransform", "set", "use"}
ATTRS = {"d", "x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2", "points", "fill",
         "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-opacity",
         "fill-opacity", "fill-rule", "opacity", "transform", "viewBox", "id", "offset", "stop-color", "stop-opacity",
         "gradientUnits", "gradientTransform", "fx", "fy", "attributeName", "attributeType", "values", "dur",
         "repeatCount", "keyTimes", "keySplines", "calcMode", "from", "to", "by", "begin", "end", "type", "additive",
         "version", "preserveAspectRatio", "href", "stroke-miterlimit", "spreadMethod"}
URL = re.compile(r"url\(\s*#[A-Za-z0-9_\-]+\s*\)")
ANIM = {"animate", "animateTransform", "set"}


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def check(svg: str, *, view_box: str, max_bytes: int = 12000, max_elements: int = 120) -> tuple[dict, list[dict]]:
    """Static checks. Returns (facts, problems): facts = element counts, colours, animation presence."""
    probs: list[dict] = []
    P = lambda code, msg: probs.append({"level": "error", "code": code, "where": "svg", "message": msg})  # noqa: E731
    s = svg.strip()
    facts: dict = {"bytes": len(s.encode())}
    if len(s.encode()) > max_bytes:
        P("svg_too_big", f"SVG слишком большой: {len(s.encode())} байт, предел {max_bytes}")
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", s, re.I):
        P("svg_doctype", "DOCTYPE/ENTITY/стили запрещены")
    try:
        root = ET.fromstring(s)
    except ET.ParseError as e:
        P("svg_parse", f"SVG не разбирается как XML: {e}")
        return facts, probs
    if _local(root.tag) != "svg":
        P("svg_root", "корневой элемент должен быть <svg>")
    vb = " ".join((root.get("viewBox") or "").replace(",", " ").split())
    if vb != view_box:
        P("svg_viewbox", f"viewBox должен быть «{view_box}», сейчас «{vb}»")
    els = list(root.iter())
    facts["elements"] = len(els)
    facts["animated"] = any(_local(e.tag) in ANIM for e in els)
    colours = set()
    if len(els) > max_elements:
        P("svg_complex", f"слишком много элементов: {len(els)}, предел {max_elements}")
    for e in els:
        t = _local(e.tag)
        stray = ((e.text or "").strip() if t not in ("title", "desc") else "") + (e.tail or "").strip()
        if stray:
            P("svg_text", f"в SVG есть текст вне элементов: «{stray[:40]}» — каждый элемент начинается с «<»")
        if t not in TAGS:
            P("svg_tag", f"запрещённый элемент <{t}>")
            continue
        for a, v in e.attrib.items():
            name = _local(a)
            if name.startswith("on"):
                P("svg_handler", f"обработчики событий запрещены ({name})")
            elif name not in ATTRS:
                P("svg_attr", f"атрибут «{name}» не разрешён (элемент <{t}>)")
            elif name == "href" and not v.startswith("#"):
                P("svg_href", "ссылки допускаются только на элементы этого же рисунка (#id)")
            elif "url(" in v and not URL.fullmatch(v.strip()):
                P("svg_url", f"внешние url() запрещены: {v[:60]}")
            elif name in ("fill", "stroke", "stop-color") and v not in ("none", "currentColor") and not v.startswith("url("):
                colours.add(v.lower())
    facts["colours"] = sorted(colours)
    drawn = [e for e in els if _local(e.tag) in {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "use"}]
    if not drawn:
        P("svg_empty", "в рисунке нет ни одной фигуры")
    return facts, probs


TAG = re.compile(r"<([A-Za-z][\w:-]*)((?:\s+[\w:-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)(\s*/?)>")
ATTR = re.compile(r"\s+([\w:-]+)\s*=\s*(\"[^\"]*\"|'[^']*')")


def dedupe_attributes(s: str) -> str:
    """A repeated attribute (``fill="a" … fill="b"``) makes the whole drawing unparseable; keep the first one.
    Purely syntactic: the safety allow-list still checks every attribute that remains."""
    def fix(m: re.Match) -> str:
        seen: set[str] = set()
        kept = []
        for a in ATTR.finditer(m.group(2)):
            if a.group(1) not in seen:
                seen.add(a.group(1))
                kept.append(f" {a.group(1)}={a.group(2)}")
        return f"<{m.group(1)}{''.join(kept)}{m.group(3)}>"
    return TAG.sub(fix, s)


def fragment(text: str) -> str:
    """A tile fragment as a model writes it: a missing '<' before the first element is restored."""
    s = text.strip()
    return dedupe_attributes("<" + s if re.match(r"[a-zA-Z]+\s", s) else s)


def normalize(svg: str) -> str:
    """Add the SVG namespace when a model left it out (an <img> refuses an SVG without it)."""
    s = svg.strip()
    if s.startswith("<svg") and "xmlns=" not in s.split(">", 1)[0]:
        s = s.replace("<svg", f'<svg xmlns="{SVG_NS}"', 1)
    return dedupe_attributes(s)


def render(items: list[dict], *, timeout: float = 180) -> list[dict]:
    """Render SVGs to PNG (and sample pixels). item = {svg, w, h, out, scale?, bg?, samples?: [[x, y], ...]}.

    Returns per item {"ok", "samples": [[r, g, b, a], ...], "error"?}. One browser for the whole batch."""
    items = [dict(it) for it in items]
    for it in items:
        if it.get("out"):
            it["out"] = str(Path(it["out"]).resolve())
        if it.get("svg"):
            it["svg"] = normalize(it["svg"])
    with tempfile.TemporaryDirectory() as td:
        spec = Path(td) / "spec.json"
        spec.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        res = Path(td) / "res.json"
        proc = subprocess.run(["node", str(Path(__file__).with_name("render.mjs")), str(spec), str(res)],
                              cwd=str(ROOT / "e2e"), capture_output=True, text=True, timeout=timeout, encoding="utf-8")
        if proc.returncode != 0 or not res.is_file():
            raise RuntimeError(f"render failed: {proc.stderr[-800:]}")
        return json.loads(res.read_text(encoding="utf-8"))


def sheet(html: str, out: Path, width: int = 1200, *, timeout: float = 120) -> None:
    """Screenshot a contact-sheet HTML page (full page) to PNG."""
    render([{"html": html, "w": width, "h": 0, "out": str(out)}], timeout=timeout)


def _lum(rgba: list[int]) -> float:
    r, g, b = rgba[:3]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def geometry_agreement(blocked: list[str], samples: list[list[int]], *, wall_max_lum: float = 75.0) -> tuple[float, list[str]]:
    """Map SVG vs the engine mask: each cell gets 5 samples (centre + 4 inner points); a wall cell must be dark in
    at least 3 of them, a floor cell light in at least 3. Returns (share of agreeing cells, mismatching cells)."""
    rows, cols = len(blocked), len(blocked[0])
    bad, good = [], 0
    for y in range(rows):
        for x in range(cols):
            pts = samples[(y * cols + x) * 5:(y * cols + x) * 5 + 5]
            dark = sum(1 for p in pts if _lum(p) <= wall_max_lum)
            wall = blocked[y][x] == "#"
            if (wall and dark >= 3) or (not wall and dark <= 2):
                good += 1
            else:
                bad.append(f"({x},{y}) {'стена' if wall else 'пол'}")
    return good / (rows * cols), bad


def cell_samples(cols: int, rows: int, cell: int) -> list[list[float]]:
    pts = []
    for y in range(rows):
        for x in range(cols):
            cx, cy = (x + 0.5) * cell, (y + 0.5) * cell
            d = cell * 0.28
            pts += [[cx, cy], [cx - d, cy - d], [cx + d, cy - d], [cx - d, cy + d], [cx + d, cy + d]]
    return pts
