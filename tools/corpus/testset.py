"""A small INCOMPATIBLE test set (setting `scifi`) proving that setting filters keep it out of fantasy pools."""

from __future__ import annotations

from .core import Registry


def build(reg: Registry) -> None:
    shock = reg.add("effect", "shock", "std", "Электрошок", origin="builtin", description="Оглушение током, выход — обычная проверка, 1 х.",
                    effect={"canonical": "stun", "polarity": "debuff", "mode": "control", "potency": 5, "duration_turns": 1,
                            "control": "stun", "exit_check": "normal"})
    boost = reg.add("effect", "boost", "std", "Боевой стимулятор", origin="builtin", description="Урон +2, 2 х.",
                    effect={"canonical": "might", "polarity": "buff", "mode": "modifier", "potency": 5, "duration_turns": 2, "damage_mod": 2})
    reg.add("weapon", "plasma", "cutter", "Плазменный резак", category="ranged", description="Дальний бой: дальность 5, урон 4, точность −1.",
            attack={"name": "Плазменный луч", "stat": "perception", "range": 5, "damage": 4, "accuracy": -1, "on_hit": []})
    reg.add("weapon", "stun", "baton", "Шоковая дубинка", category="melee", description="Ближний бой: урон 1, может оглушить.",
            attack={"name": "Разряд", "stat": "strength", "range": 1, "damage": 1, "accuracy": 0,
                    "on_hit": [{"op": "apply_effect", "effect": shock, "target": "enemy"}]})
    reg.add("gear", "exo", "frame", "Экзокаркас", slot="armor", defense=3, movement_mod=-1, stat_mods={"strength": 1, "dexterity": -1},
            description="Доспех: защита +3, движение −1, сила +1, ловкость −1.")
    stim = reg.add("consumable", "stim", "combat", "Инъектор стимулятора", target="self", range=0,
                   ops=[{"op": "apply_effect", "effect": boost, "target": "self"}], description="Усиление «Боевой стимулятор».")
    drone = reg.add("enemy", "drone", "sentry", "Охранный дрон", subtype="drone", role="archer",
                    body={"stats": {"strength": 0, "dexterity": 3, "intellect": 2, "endurance": 1, "perception": 4, "luck": 0}, "hp": 7,
                          "attacks": [{"name": "Лазер", "stat": "perception", "range": 6, "damage": 2, "accuracy": 1, "on_hit": []}],
                          "abilities": []},
                    behaviour={"profile": "cautious", "weights": {"attack": 0.6, "retreat": 0.3, "hold": 0.1}},
                    description="Летающий дрон, держит дистанцию.")
    enc = reg.add("encounter", "drone", "patrol", "Патруль дронов", members=[{"ref": drone, "count": 3}], difficulty="normal", min_cells=21,
                  description="Три охранных дрона.")
    card = reg.add("world_object", "key", "keycard", "Ключ-карта допуска", subtype="key", portable=True, interactions=[{"action": "take"}],
                   description="Открывает шлюзы группы «Допуск: шлюзы».")
    og = reg.add("group", "open", "airlock", "Допуск: шлюзы", purpose="open", members=[card], description="Любая ключ-карта группы.")
    reg.add("world_object", "door", "bulkhead", "Гермошлюз", subtype="door", states=["locked", "closed", "open"], initial_state="locked",
            blocks_movement={"locked": True, "closed": True, "open": False},
            interactions=[{"action": "unlock", "from_states": ["locked"], "open_group": og, "to_state": "closed"},
                          {"action": "open", "from_states": ["closed"], "to_state": "open"}],
            description="Шлюз: открывается ключ-картой допуска.")
    reg.add("event", "outage", "power", "Отключение питания", category="negative", scope="local", impact=1.8,
            ops=[{"op": "spawn_encounter", "encounter": enc}], contexts=["station"], tags=["negative", "station"],
            description="Свет гаснет, появляется патруль дронов.")
    reg.add("event", "supply", "drop", "Сброс припасов", category="positive", scope="local", impact=0.5,
            ops=[{"op": "give_item", "item": stim}], contexts=["station"], tags=["positive", "station"],
            description="Находка: инъектор стимулятора.")
    reg.add("item", "chip", "data", "Чип с данными", material="кремний", description="Обычная вещь без механики.")
    reg.add("group", "events", "scifi_negative", "События станции: отрицательные", purpose="event_pool",
            query={"kinds": ["event"], "tags_all": ["negative"], "setting": "scifi"}, description="Запрос: только sci-fi события.")
