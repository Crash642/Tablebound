"""A small hand-authored sample document on the procedural demo pack (tests and the demo runner)."""

FV = "demo.fantasy_village"
H1, H2 = "hero_ranger", "hero_healer"
KEY, AMULET = "item_key_iron", "item_amulet"


def cellar_doc():
    return {
        "format": "tb.scenario@1", "title": "Погреб старосты", "intro": "Староста просит заглянуть в погреб.",
        "context": "fantasy.kingdom.village", "heroes": [f"{FV}:hero.ranger", f"{FV}:hero.healer"],
        "items": [f"{FV}:item.key_iron", f"{FV}:item.amulet"],
        "maps": [{"id": "square", "asset": f"{FV}:map.square", "regions": {"well": [0, 0, 4, 4], "door": [8, 4, 12, 8]},
                  "spawn": {H1: [1, 1], H2: [2, 1]}, "reveal": ["well"]},
                 {"id": "cellar", "asset": f"{FV}:map.cellar", "regions": {"all": [0, 0, 8, 6]}}],
        "start": "elder",
        "nodes": [
            {"template": "talk@1", "id": "elder", "params": {
                "title": "Староста", "text": "У колодца ждёт староста.", "map": "square", "npc": "Староста",
                "label": "Расспросить", "line": "Вот ключ от погреба.", "give": KEY, "flag": "asked",
                "next": {"label": "К двери погреба", "to": "door"}}},
            {"template": "key_gate@1", "id": "door", "params": {
                "title": "Дверь погреба", "text": "Дубовая дверь.", "reveal": [["square", "door"]], "key": KEY,
                "open_label": "Отпереть", "open_text": "Ключ поворачивается.", "to": "cellar",
                "other": [{"label": "Вернуться к старосте", "to": "elder"}]}},
            {"template": "check_two_outcomes@1", "id": "cellar", "params": {
                "title": "Погреб", "text": "Темно и сыро.", "map": "cellar", "reveal": [["cellar", "all"]],
                "label": "Обыскать полки", "stat": "lovk", "dc": 8,
                "success": {"text": "На полке оберег.", "to": "exit", "give": AMULET},
                "failure": {"text": "Полка рушится.", "to": "exit", "damage": 2}}},
            {"template": "goto@1", "id": "exit", "params": {
                "title": "Выход", "text": "Лестница наверх.", "exits": [{"label": "Подняться", "to": "end"}]}},
            {"template": "ending@1", "id": "end", "params": {"title": "Погреб проверен", "text": "Староста доволен.",
                                                             "kind": "good"}},
        ]}
