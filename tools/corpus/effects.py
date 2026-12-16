"""The effect catalog everything else references (canonical types x potency tiers).

Potency follows the research candidate-1 scale (see `potency_of`); a stronger instance of one
canonical debuff replaces a weaker one (engine policy); buffs share the single slot.
"""

from __future__ import annotations

from .core import Registry

# canonical, polarity, mode, [(tier, name, potency, duration, body)], description template
DEBUFFS = [
    ("poison", "periodic", "Отравление", [
        ("weak", "Лёгкое отравление", 2, 2, {"damage": 1}),
        ("std", "Отравление", 4, 4, {"damage": 1}),
        ("strong", "Тяжёлое отравление", 7, 3, {"damage": 2})],
     "В начале своего хода цель теряет {damage} ОЗ, {duration} х."),
    ("bleed", "periodic", "Кровотечение", [
        ("weak", "Царапина", 2, 2, {"damage": 1}),
        ("std", "Кровотечение", 5, 2, {"damage": 2}),
        ("strong", "Глубокая рана", 8, 3, {"damage": 2})],
     "В начале своего хода цель теряет {damage} ОЗ, {duration} х."),
    ("burn", "periodic", "Горение", [
        ("weak", "Ожог", 3, 1, {"damage": 2}),
        ("std", "Горение", 6, 2, {"damage": 2}),
        ("strong", "Пламя", 9, 2, {"damage": 3})],
     "В начале своего хода цель теряет {damage} ОЗ, {duration} х."),
    ("slow", "modifier", "Замедление", [
        ("weak", "Скованность", 2, 2, {"movement_mod": -1}),
        ("std", "Замедление", 5, 2, {"movement_mod": -2}),
        ("strong", "Обледенение", 8, 3, {"movement_mod": -3})],
     "Движение цели уменьшено на {mv} клеток, {duration} х."),
    ("weakness", "modifier", "Слабость", [
        ("weak", "Усталость", 2, 2, {"damage_mod": -1}),
        ("std", "Слабость", 5, 3, {"damage_mod": -2}),
        ("strong", "Изнеможение", 8, 3, {"damage_mod": -3})],
     "Урон цели уменьшен на {dm}, {duration} х."),
    ("exposed", "modifier", "Уязвимость", [
        ("weak", "Открытая стойка", 2, 2, {"defense_mod": -1}),
        ("std", "Уязвимость", 5, 2, {"defense_mod": -2}),
        ("strong", "Разбитая защита", 8, 3, {"defense_mod": -3})],
     "Защита цели уменьшена на {df}, {duration} х."),
    ("blind", "modifier", "Ослепление", [
        ("weak", "Пыль в глазах", 2, 1, {"stat_mods": {"perception": -2}}),
        ("std", "Ослепление", 5, 2, {"stat_mods": {"perception": -3, "dexterity": -1}}),
        ("strong", "Полная слепота", 8, 3, {"stat_mods": {"perception": -4, "dexterity": -2}})],
     "Характеристики цели снижены ({stats}), {duration} х."),
    ("curse", "modifier", "Проклятие", [
        ("weak", "Дурной знак", 2, 3, {"stat_mods": {"luck": -1}}),
        ("std", "Проклятие", 5, 4, {"stat_mods": {"luck": -2}}),
        ("strong", "Чёрное проклятие", 8, 5, {"stat_mods": {"luck": -3, "endurance": -1}})],
     "Характеристики цели снижены ({stats}), {duration} х."),
    ("daze", "modifier", "Помутнение", [
        ("weak", "Рассеянность", 2, 2, {"stat_mods": {"intellect": -1}}),
        ("std", "Помутнение", 5, 2, {"stat_mods": {"intellect": -2, "perception": -1}}),
        ("strong", "Морок", 8, 3, {"stat_mods": {"intellect": -3, "perception": -2}})],
     "Характеристики цели снижены ({stats}), {duration} х."),
    ("sickness", "modifier", "Недуг", [
        ("weak", "Тошнота", 2, 2, {"stat_mods": {"endurance": -1}}),
        ("std", "Недуг", 5, 3, {"stat_mods": {"endurance": -1, "strength": -1}}),
        ("strong", "Лихорадка", 8, 4, {"stat_mods": {"endurance": -2, "strength": -1}})],
     "Характеристики цели снижены ({stats}), {duration} х."),
]

CONTROLS = [
    ("stun", "Оглушение", [
        ("weak", "Шок", 3, 1, "easy"),
        ("std", "Оглушение", 6, 2, "normal"),
        ("strong", "Нокаут", 9, 3, "hard")],
     "Цель не действует. В свой ход делает проверку выхода ({exit}); успех снимает оглушение и тратит ход. До {duration} х."),
    ("root", "Обездвиживание", [
        ("weak", "Подсечка", 3, 1, None),
        ("std", "Сети", 6, 2, None),
        ("strong", "Каменные оковы", 9, 3, None)],
     "Цель не может перемещаться, но может действовать на месте, {duration} х."),
    ("silence", "Немота", [
        ("weak", "Сбитое дыхание", 3, 1, None),
        ("std", "Немота", 6, 2, None),
        ("strong", "Печать молчания", 9, 3, None)],
     "Цель не может использовать способности, {duration} х."),
]

BUFFS = [
    ("might", "Мощь", [
        ("weak", "Прилив сил", 3, 3, {"damage_mod": 1}),
        ("std", "Мощь", 5, 2, {"damage_mod": 2}),
        ("strong", "Ярость берсерка", 8, 1, {"damage_mod": 3})],
     "Урон +{dm}, {duration} х."),
    ("guarded", "Стойкость", [
        ("weak", "Осторожность", 3, 3, {"defense_mod": 1}),
        ("std", "Стойкость", 5, 2, {"defense_mod": 2}),
        ("strong", "Каменная кожа", 8, 2, {"defense_mod": 3, "movement_mod": -1})],
     "Защита +{df}{mvtxt}, {duration} х."),
    ("haste", "Ускорение", [
        ("weak", "Лёгкий шаг", 3, 3, {"movement_mod": 1}),
        ("std", "Ускорение", 5, 2, {"movement_mod": 2})],
     "Движение +{mv}, {duration} х."),
    ("focus", "Сосредоточение", [
        ("weak", "Ясность мысли", 3, 3, {"stat_mods": {"intellect": 1}}),
        ("std", "Сосредоточение", 5, 3, {"stat_mods": {"intellect": 2}})],
     "Характеристики: {stats}, {duration} х."),
    ("keen", "Зоркость", [
        ("weak", "Острый глаз", 3, 3, {"stat_mods": {"perception": 1}}),
        ("std", "Зоркость", 5, 3, {"stat_mods": {"perception": 2}})],
     "Характеристики: {stats}, {duration} х."),
    ("fortune", "Удача", [
        ("weak", "Попутный ветер", 3, 3, {"stat_mods": {"luck": 1}}),
        ("std", "Благословение удачи", 5, 3, {"stat_mods": {"luck": 2}})],
     "Характеристики: {stats}, {duration} х."),
    ("nimble", "Проворство", [
        ("weak", "Гибкость", 3, 3, {"stat_mods": {"dexterity": 1}}),
        ("std", "Проворство", 5, 2, {"stat_mods": {"dexterity": 2}})],
     "Характеристики: {stats}, {duration} х."),
    ("vigor", "Бодрость", [
        ("weak", "Свежие силы", 3, 3, {"stat_mods": {"endurance": 1}}),
        ("std", "Бодрость", 5, 3, {"stat_mods": {"endurance": 1, "strength": 1}})],
     "Характеристики: {stats}, {duration} х."),
]

REGEN = [("weak", "Тёплое восстановление", 3, 3, 1), ("std", "Регенерация", 5, 3, 2)]
HEALS = [("minor", "Малое исцеление", 3), ("std", "Исцеление", 5), ("major", "Большое исцеление", 8),
         ("full", "Полное исцеление", 12)]
BLASTS = [("spark", "Искровой разряд", 2), ("std", "Удар молнии", 4), ("strong", "Огненный взрыв", 6)]
CLEANSES = [
    ("antidote", "Нейтрализация яда", ["poison"]),
    ("bandage", "Остановка крови", ["bleed"]),
    ("douse", "Тушение пламени", ["burn"]),
    ("warmth", "Согревание", ["slow"]),
    ("clarity", "Ясный взор", ["blind", "daze"]),
    ("ward", "Снятие порчи", ["curse", "weakness"]),
    ("purify", "Очищение тела", ["poison", "bleed", "burn", "sickness"]),
    ("release", "Освобождение", ["root", "silence", "slow"]),
    ("panacea", "Полное очищение", ["poison", "bleed", "burn", "slow", "weakness", "exposed", "blind", "curse",
                                   "daze", "sickness", "root", "silence"]),
]

STAT_RU = {"strength": "сила", "dexterity": "ловкость", "intellect": "интеллект", "endurance": "выносливость",
           "perception": "восприятие", "luck": "удача"}


def _stats_txt(m: dict) -> str:
    return ", ".join(f"{STAT_RU[k]} {v:+d}" for k, v in sorted(m.items()))


def potency_of(e: dict) -> int:
    """Research candidate-1 potency scale (model-only): modifier = sum of |mods|; periodic = HP per tick;
    stun = exit difficulty (easy 1 / normal 2 / hard 3); root/silence = its turns; instant = HP/4 or cleansed types."""
    import math
    if e["mode"] == "modifier":
        return sum(abs(v) for v in e.get("stat_mods", {}).values()) + abs(e.get("defense_mod", 0)) + \
            abs(e.get("damage_mod", 0)) + abs(e.get("movement_mod", 0))
    if e["mode"] == "periodic":
        return e.get("damage", 0) or e.get("heal", 0)
    if e["mode"] == "control":
        if e["control"] == "stun":
            return {"easy": 1, "normal": 2, "hard": 3}.get(e.get("exit_check"), 3)
        return e["duration_turns"]
    if e.get("cleanses"):
        return min(len(e["cleanses"]), 5)
    return max(1, math.ceil(max(e.get("damage", 0), e.get("heal", 0)) / 4))


def build(reg: Registry) -> dict:
    E = _build(reg)
    for rid in E.values():
        eff = reg.records[rid]["effect"]
        eff["potency"] = potency_of(eff)
    return E


def _build(reg: Registry) -> dict:
    E: dict = {}
    for canon, mode, _fam, tiers, tpl in DEBUFFS:
        for tier, name, pot, dur, body in tiers:
            eff = {"canonical": canon, "polarity": "debuff", "mode": mode, "potency": pot, "duration_turns": dur, **body}
            desc = tpl.format(damage=body.get("damage", 0), duration=dur, mv=-body.get("movement_mod", 0),
                              dm=-body.get("damage_mod", 0), df=-body.get("defense_mod", 0),
                              stats=_stats_txt(body.get("stat_mods", {})))
            E[(canon, tier)] = reg.add("effect", canon, tier, name, origin="builtin", description=desc,
                                       tags=["debuff", mode], effect=eff)
    for canon, _fam, tiers, tpl in CONTROLS:
        for tier, name, pot, dur, exit_check in tiers:
            eff = {"canonical": canon, "polarity": "debuff", "mode": "control", "potency": pot,
                   "duration_turns": dur, "control": canon}
            if exit_check:
                eff["exit_check"] = exit_check
            E[(canon, tier)] = reg.add("effect", canon, tier, name, origin="builtin",
                                       description=tpl.format(exit=exit_check, duration=dur),
                                       tags=["debuff", "control"], effect=eff)
    for canon, _fam, tiers, tpl in BUFFS:
        for tier, name, pot, dur, body in tiers:
            eff = {"canonical": canon, "polarity": "buff", "mode": "modifier", "potency": pot, "duration_turns": dur, **body}
            mvtxt = f", движение {body['movement_mod']}" if canon == "guarded" and "movement_mod" in body else ""
            desc = tpl.format(dm=body.get("damage_mod", 0), df=body.get("defense_mod", 0), mv=body.get("movement_mod", 0),
                              duration=dur, stats=_stats_txt(body.get("stat_mods", {})), mvtxt=mvtxt)
            E[(canon, tier)] = reg.add("effect", canon, tier, name, origin="builtin",
                                       description=desc + " Занимает единственный слот временного усиления.",
                                       tags=["buff"], effect=eff)
    for tier, name, pot, dur, heal in REGEN:
        E[("regen", tier)] = reg.add("effect", "regen", tier, name, origin="builtin",
                                     description=f"В начале своего хода цель восстанавливает {heal} ОЗ, {dur} х. Занимает слот усиления.",
                                     tags=["buff", "periodic"],
                                     effect={"canonical": "regen", "polarity": "buff", "mode": "periodic", "potency": pot,
                                             "duration_turns": dur, "heal": heal})
    for tier, name, heal in HEALS:
        E[("heal", tier)] = reg.add("effect", "heal", tier, name, origin="builtin",
                                    description=f"Мгновенно восстанавливает {heal} ОЗ. Не занимает слот усиления.",
                                    tags=["instant"],
                                    effect={"canonical": "heal", "polarity": "buff", "mode": "instant",
                                            "potency": min(heal, 20), "duration_turns": 0, "heal": heal})
    for tier, name, dmg in BLASTS:
        E[("blast", tier)] = reg.add("effect", "blast", tier, name, origin="builtin",
                                     description=f"Мгновенно наносит {dmg} урона.", tags=["instant"],
                                     effect={"canonical": "blast", "polarity": "debuff", "mode": "instant",
                                             "potency": dmg, "duration_turns": 0, "damage": dmg})
    for variant, name, cl in CLEANSES:
        E[("cleanse", variant)] = reg.add("effect", "cleanse", variant, name, origin="builtin",
                                          description="Мгновенно снимает состояния: " + ", ".join(cl) + ".",
                                          tags=["instant", "cleanse"],
                                          effect={"canonical": f"cleanse_{variant}", "polarity": "buff", "mode": "instant",
                                                  "potency": min(2 + len(cl), 20), "duration_turns": 0, "cleanses": cl})
    return E
