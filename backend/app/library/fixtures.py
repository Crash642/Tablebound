"""Small procedural demo packs (night slice N1): `demo.fantasy_village` and `demo.scifi_station`.

Images are drawn by code at build time (Pillow), so no binary is committed and the licence is the
project's own (MIT, procedural). They exist to exercise the library/sets/editor/generator paths,
not as final art. `build_pack(dir, world, **overrides)` writes a ready-to-import pack directory;
overrides let tests produce deliberately broken packs from a valid one.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

LICENSE = {"spdx": "MIT", "author": "Tablebound contributors", "original": True}
PROV = {"original": True, "method": "procedural", "tool": "app.library.fixtures", "created": "2026-12-16"}

WORLDS: dict[str, dict[str, Any]] = {
    "fantasy": {
        "id": "demo.fantasy_village", "title": {"ru": "Деревня у леса", "en": "Village by the forest"},
        "context": "fantasy.kingdom.village", "palette": ((86, 120, 60), (140, 110, 70), (200, 180, 120)),
        "maps": {"map.square": ("Площадь", 1200, 800, 100, ["outdoor", "village", "square"]),
                 "map.cellar": ("Погреб", 800, 600, 100, ["indoor", "cellar", "dark"]),
                 "map.forest": ("Опушка", 1000, 700, 100, ["outdoor", "forest"])},
        "items": {"item.herb": ("Целебная трава", {"op": "heal", "amount": 2}),
                  "item.elixir": ("Эликсир", {"op": "heal", "amount": 5}),
                  "item.key_iron": ("Железный ключ", {"op": "key"}),
                  "item.amulet": ("Оберег", {"op": "stat_bonus", "stat": "razum", "value": 1})},
        "heroes": {"hero.ranger": ("Лесничая", "Следопыт", {"sila": 1, "lovk": 2, "razum": 0}, 10, ["item.herb"]),
                   "hero.healer": ("Знахарь", "Травник", {"sila": 0, "lovk": 1, "razum": 2}, 8, ["item.elixir"])},
        "npcs": {"npc.elder": ("Староста", "npc"), "npc.wolf": ("Серый волк", "enemy")},
    },
    "scifi": {
        "id": "demo.scifi_station", "title": {"ru": "Станция «Пелагия»", "en": "Pelagia station"},
        "context": "scifi.orbit.station", "palette": ((40, 52, 70), (70, 90, 120), (120, 200, 220)),
        "maps": {"map.dock": ("Стыковочный узел", 1200, 800, 100, ["indoor", "dock", "station"]),
                 "map.lab": ("Лаборатория", 800, 600, 100, ["indoor", "lab"]),
                 "map.core": ("Реакторный отсек", 1000, 700, 100, ["indoor", "reactor", "dark"])},
        "items": {"item.medpatch": ("Медпластырь", {"op": "heal", "amount": 2}),
                  "item.medkit": ("Аптечка", {"op": "heal", "amount": 6}),
                  "item.keycard": ("Карта доступа", {"op": "key"}),
                  "item.visor": ("Сканер-визор", {"op": "stat_bonus", "stat": "lovk", "value": 1})},
        "heroes": {"hero.pilot": ("Пилот", "Навигатор", {"sila": 1, "lovk": 2, "razum": 0}, 10, ["item.medpatch"]),
                   "hero.tech": ("Техник", "Инженер", {"sila": 0, "lovk": 0, "razum": 3}, 8, ["item.medkit"])},
        "npcs": {"npc.ai": ("Бортовой ИИ", "npc"), "npc.drone": ("Сбойный дрон", "enemy")},
    },
}


def _map_png(w: int, h: int, cell: int, pal, seed: int) -> Image.Image:
    img = Image.new("RGB", (w, h), pal[0])
    d = ImageDraw.Draw(img)
    for i, (x, y) in enumerate(((x, y) for y in range(0, h, cell) for x in range(0, w, cell))):
        if (i * 7 + seed) % 5 == 0:
            d.rectangle((x + 4, y + 4, x + cell - 4, y + cell - 4), fill=pal[1])
    d.rectangle((cell, cell, w - cell, h - cell), outline=pal[2], width=6)
    return img


def _icon_png(size: int, pal, seed: int, shape: str) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = size // 8
    if shape == "round":
        d.ellipse((m, m, size - m, size - m), fill=pal[2] + (255,), outline=pal[1] + (255,), width=4)
    else:
        d.polygon([(size // 2, m), (size - m, size // 2), (size // 2, size - m), (m, size // 2)], fill=pal[2] + (255,))
    d.text((size // 2 - 4, size // 2 - 6), "ABCDEFGHIJ"[seed % 10], fill=pal[0] + (255,))
    return img


def _save(img: Image.Image, path: Path) -> tuple[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG", optimize=False)
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def build_pack(dest: Path, world: str, version: str = "1.0.0", mutate=None) -> Path:
    """Write the pack for `world` into dest/<pack id>; `mutate(manifest_dict, pack_dir)` may break it."""
    w = WORLDS[world]
    root = dest / w["id"]
    root.mkdir(parents=True, exist_ok=True)
    pal = w["palette"]
    assets: list[dict[str, Any]] = []
    for i, (aid, (title, mw, mh, cell, tags)) in enumerate(w["maps"].items()):
        sha, n = _save(_map_png(mw, mh, cell, pal, i), root / "maps" / f"{aid}.png")
        assets.append({"id": aid, "category": "map", "file": f"maps/{aid}.png", "sha256": sha, "bytes": n,
                       "mime": "image/png", "title": {"ru": title}, "tags": tags,
                       "map": {"width_px": mw, "height_px": mh, "cell_px": cell}, "provenance": PROV})
    for i, aid in enumerate(list(w["items"]) + list(w["heroes"]) + list(w["npcs"])):
        cat = "item_icon" if aid.startswith("item.") else "token"
        sha, n = _save(_icon_png(128, pal, i, "diamond" if cat == "item_icon" else "round"),
                       root / "icons" / f"{aid}.png")
        assets.append({"id": f"{cat}.{aid.split('.', 1)[1]}", "category": cat, "file": f"icons/{aid}.png",
                       "sha256": sha, "bytes": n, "mime": "image/png", "tags": [aid.split(".")[0]],
                       "fallback": f"tb.core:fallback.{cat}", "provenance": PROV})
    entities: list[dict[str, Any]] = []
    for aid, (title, use) in w["items"].items():
        entities.append({"kind": "item", "id": aid, "title": {"ru": title}, "use": use, "tags": ["item", use["op"]],
                         "media": {"icon": f"{w['id']}:item_icon.{aid.split('.', 1)[1]}"}})
    for aid, (title, htitle, stats, hp, items) in w["heroes"].items():
        entities.append({"kind": "character", "role": "hero", "id": aid, "title": {"ru": title},
                         "hero_title": {"ru": htitle}, "stats": stats, "hp": hp,
                         "items": [f"{w['id']}:{x}" for x in items], "tags": ["hero"],
                         "media": {"token": f"{w['id']}:token.{aid.split('.', 1)[1]}"}})
    for aid, (title, role) in w["npcs"].items():
        entities.append({"kind": "character", "role": role, "id": aid, "title": {"ru": title}, "tags": [role],
                         "media": {"token": f"{w['id']}:token.{aid.split('.', 1)[1]}"}})
    manifest = {"manifest_version": 1, "id": w["id"], "version": version, "title": w["title"],
                "requires": {"tablebound": ">=0.3 <1"}, "style": "procedural-demo", "contexts": [w["context"]],
                "license_default": LICENSE, "assets": assets, "entities": entities}
    manifest = json.loads(json.dumps(manifest))  # own copy: mutations never touch module constants
    if mutate:
        mutate(manifest, root)
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return root


def rehash(manifest: dict[str, Any], root: Path, asset_id: str) -> None:
    """Update sha256/bytes of one asset after a test replaced its file."""
    for a in manifest["assets"]:
        if a["id"] == asset_id:
            data = (root / a["file"]).read_bytes()
            a["sha256"], a["bytes"] = hashlib.sha256(data).hexdigest(), len(data)
