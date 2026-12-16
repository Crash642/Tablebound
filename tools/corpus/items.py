"""Weapons, gear, consumables, tools and ordinary items: archetypes x explicit property variants.

Every non-trivial property carries a counterweight that matters in play (accuracy, damage,
movement, defense, a stat, a risk check, single use)."""

from __future__ import annotations

from .core import CorpusError, Registry
from .effects import STAT_RU

G = {"m": 0, "f": 1, "n": 2, "p": 3}


def adj(forms: tuple[str, str, str, str], gender: str) -> str:
    return forms[G[gender]]


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ------------------------------------------------------------------ weapons
# family, noun phrase, gender, category, stat, range, damage, accuracy, two_handed, attack name, icon, applicable props
# base damage follows research candidate-1 (melee 3-6, ranged 3-5, spells 3-4); ranged attacks use perception,
# finesse/thrown weapons dexterity or strength, magic intellect
WEAPONS = [
    ("sword", "меч", "m", "melee", "strength", 1, 4, 0, False, "Рубящий удар", "icon.item.sword", ["precise", "serrated", "flaming", "hexing"]),
    ("axe", "боевой топор", "m", "melee", "strength", 1, 5, -1, False, "Рубящий удар", "icon.item.axe", ["serrated", "frost", "flaming"]),  # no "heavy": 6/−2 is the flail base
    ("mace", "булава", "f", "melee", "strength", 1, 3, 0, False, "Дробящий удар", "icon.item.mace", ["heavy", "stunning", "precise"]),
    ("spear", "копьё", "n", "melee", "strength", 2, 4, -1, True, "Выпад", "icon.item.trident", ["precise", "serrated", "poisoned"]),
    ("dagger", "кинжал", "m", "melee", "dexterity", 1, 3, 2, False, "Укол", "icon.item.dagger", ["poisoned", "serrated", "frost"]),
    ("greatsword", "двуручный меч", "m", "melee", "strength", 1, 6, 0, True, "Размашистый удар", "icon.item.sword", ["precise", "flaming"]),
    ("warhammer", "боевой молот", "m", "melee", "strength", 1, 5, -1, True, "Сокрушающий удар", None, ["stunning", "heavy"]),
    ("rapier", "рапира", "f", "melee", "dexterity", 1, 4, 0, False, "Укол", "icon.item.sword", ["precise", "poisoned"]),
    ("club", "дубина", "f", "melee", "strength", 1, 3, 0, False, "Удар дубиной", None, ["heavy", "stunning"]),
    ("flail", "цеп", "m", "melee", "strength", 1, 6, -2, False, "Хлёсткий удар", "icon.item.flail", ["stunning", "serrated"]),
    ("shortbow", "короткий лук", "m", "ranged", "perception", 6, 3, 1, True, "Выстрел", "icon.item.bow", ["heavy", "poisoned", "long", "flaming"]),
    ("longbow", "длинный лук", "m", "ranged", "perception", 9, 4, -1, True, "Выстрел", "icon.item.bow", ["precise", "serrated"]),
    ("crossbow", "арбалет", "m", "ranged", "perception", 6, 5, 0, True, "Выстрел болтом", "icon.item.crossbow", ["heavy", "long", "frost"]),
    ("sling", "праща", "f", "ranged", "perception", 5, 3, 0, False, "Бросок камня", None, ["stunning", "long"]),
    ("knives", "метательные ножи", "p", "ranged", "dexterity", 4, 3, 1, False, "Бросок ножа", "icon.item.dagger", ["poisoned", "serrated"]),
    ("javelin", "дротики", "p", "ranged", "strength", 4, 4, 0, False, "Бросок дротика", None, ["heavy", "serrated"]),
    ("staff", "посох", "m", "magic", "intellect", 5, 4, 0, True, "Магический снаряд", "icon.item.staff", ["flaming", "frost", "long", "hexing"]),
    ("wand", "жезл", "m", "magic", "intellect", 6, 3, 1, False, "Искра", None, ["flaming", "frost", "hexing", "heavy"]),
    ("grimoire", "гримуар", "m", "magic", "intellect", 4, 3, 0, False, "Слово силы", "icon.item.spellbook", ["hexing", "stunning", "long"]),
]

PROPS = {
    # key: (adjective forms, change fn description, applies)
    "heavy": (("тяжёлый", "тяжёлая", "тяжёлое", "тяжёлые"), "урон +1, точность −1"),
    "precise": (("выверенный", "выверенная", "выверенное", "выверенные"), "точность +1, урон −1"),
    "serrated": (("зазубренный", "зазубренная", "зазубренное", "зазубренные"), "вызывает кровотечение, точность −1"),
    "poisoned": (("отравленный", "отравленная", "отравленное", "отравленные"), "отравляет, урон −1"),
    "flaming": (("пылающий", "пылающая", "пылающее", "пылающие"), "поджигает, урон −1"),
    "frost": (("морозный", "морозная", "морозное", "морозные"), "замедляет, урон −1"),
    "stunning": (("оглушающий", "оглушающая", "оглушающее", "оглушающие"), "может оглушить, урон −1, точность −1"),
    "long": (("дальнобойный", "дальнобойная", "дальнобойное", "дальнобойные"), "дальность +2, точность −1"),
    "hexing": (("сглазный", "сглазная", "сглазное", "сглазные"), "насылает дурной знак, точность −1"),
}


def _apply_prop(prop: str, rng_: int, dmg: int, acc: int, E: dict):
    on_hit = []
    if prop == "heavy":
        dmg, acc = dmg + 1, acc - 1
    elif prop == "precise":
        dmg, acc = dmg - 1, acc + 1
    elif prop == "serrated":
        acc -= 1
        on_hit = [{"op": "apply_effect", "effect": E[("bleed", "weak")], "target": "enemy"}]
    elif prop == "poisoned":
        dmg -= 1
        on_hit = [{"op": "apply_effect", "effect": E[("poison", "std")], "target": "enemy"}]
    elif prop == "flaming":
        dmg -= 1
        on_hit = [{"op": "apply_effect", "effect": E[("burn", "weak")], "target": "enemy"}]
    elif prop == "frost":
        dmg -= 1
        on_hit = [{"op": "apply_effect", "effect": E[("slow", "weak")], "target": "enemy"}]
    elif prop == "stunning":
        dmg, acc = dmg - 1, acc - 1
        on_hit = [{"op": "apply_effect", "effect": E[("stun", "weak")], "target": "enemy"}]
    elif prop == "long":
        rng_, acc = rng_ + 2, acc - 1
    elif prop == "hexing":
        acc -= 1
        on_hit = [{"op": "apply_effect", "effect": E[("curse", "weak")], "target": "enemy"}]
    return rng_, max(dmg, 1), max(min(acc, 4), -4), on_hit


CRUSHING = {"mace"}
HEAVY_2H = {"greatsword", "warhammer"}   # heavy weapon counterweight: movement −1 while equipped
CAT_RU = {"melee": "ближний бой", "ranged": "дальний бой", "magic": "магия"}


def _weapon_desc(cat, stat, rng_, dmg, acc, two, extra="", mv=0):
    s = (f"{CAT_RU[cat].capitalize()}. Атака: проверка ({STAT_RU[stat]}{acc:+d}) против защиты цели, "
         f"дальность {rng_}, урон {dmg}.")
    if two:
        s += " Двуручное: щит не используется."
    if mv:
        s += f" Тяжёлое: движение {mv:+d}."
    if extra:
        s += " Свойство: " + extra + "."
    return s


def build_weapons(reg: Registry, E: dict) -> dict:
    W = {}
    for fam, noun, g, cat, stat, rng_, dmg, acc, two, aname, icon, props in WEAPONS:
        media = {"icon": icon} if icon else {}
        mvm = -1 if fam in HEAVY_2H else 0
        base_hit = [{"op": "apply_effect", "effect": E[("exposed", "weak")], "target": "enemy"}] if fam in CRUSHING else []
        base_txt = "дробит защиту (открытая стойка)" if base_hit else ""
        W[(fam, "base")] = reg.add(
            "weapon", fam, "base", cap(noun), origin="builtin", media=media, tags=[cat],
            description=_weapon_desc(cat, stat, rng_, dmg, acc, two, base_txt, mvm), category=cat, two_handed=two, movement_mod=mvm,
            attack={"name": aname, "stat": stat, "range": rng_, "damage": dmg, "accuracy": acc, "on_hit": base_hit})
        for p in props:
            forms, txt = PROPS[p]
            r2, d2, a2, on_hit = _apply_prop(p, rng_, dmg, acc, E)
            if fam in CRUSHING:
                on_hit = [{"op": "apply_effect", "effect": E[("exposed", "weak")], "target": "enemy"}] + on_hit
                txt += "; дробит защиту"
            W[(fam, p)] = reg.add(
                "weapon", fam, p, cap(f"{adj(forms, g)} {noun}"), media=media, tags=[cat, p],
                description=_weapon_desc(cat, stat, r2, d2, a2, two, txt, mvm), category=cat, two_handed=two, movement_mod=mvm,
                attack={"name": aname, "stat": stat, "range": r2, "damage": d2, "accuracy": a2, "on_hit": on_hit})
    return W


# ------------------------------------------------------------------ gear
ARMOR = [  # family, noun, gender, defense, movement, stat_mods, icon, props
    ("padded", "стёганка", "f", 1, 0, {}, "icon.item.armor_leather", ["reinforced", "insulated"]),
    ("leather", "кожаный доспех", "m", 2, 0, {}, "icon.item.armor_leather", ["soaked", "blackened", "insulated"]),
    ("brigandine", "бригантина", "f", 3, 0, {"dexterity": -1}, "icon.item.armor_breastplate", ["warded", "fireproof"]),
    ("chain", "кольчуга", "f", 3, -1, {}, "icon.item.armor_chainmail", ["warded", "reinforced", "fireproof"]),
    ("scale", "чешуйчатый доспех", "m", 4, -1, {"dexterity": -1}, "icon.item.armor_chainmail", ["fireproof", "insulated"]),
    ("plate", "латы", "p", 5, -2, {"dexterity": -1}, "icon.item.armor_breastplate", ["warded", "fireproof"]),
    ("robe", "мантия", "f", 0, 0, {"intellect": 1, "endurance": -1}, "icon.item.cloak", ["warded", "insulated"]),
]
SHIELDS = [
    ("buckler", "баклер", "m", 1, 0, {}, "icon.item.shield_round", ["warded", "mirrored"]),
    ("round", "круглый щит", "m", 2, 0, {"dexterity": -1}, "icon.item.shield_round", ["mirrored", "reinforced"]),
    ("heater", "геральдический щит", "m", 2, -1, {}, "icon.item.shield_heater", ["fireproof", "mirrored"]),
    ("tower", "башенный щит", "m", 3, -2, {"dexterity": -1}, "icon.item.shield_heater", ["light"]),
]
GEAR_PROPS = {
    "reinforced": (("укреплённый", "укреплённая", "укреплённое", "укреплённые"), "защита +1, движение −1"),
    "light": (("облегчённый", "облегчённая", "облегчённое", "облегчённые"), "защита −1, штраф движения меньше на 1"),
    "insulated": (("утеплённый", "утеплённая", "утеплённое", "утеплённые"), "защищает от замедления, восприятие −1"),
    "soaked": (("пропитанный", "пропитанная", "пропитанное", "пропитанные"), "защищает от яда, защита −1"),
    "blackened": (("воронёный", "воронёная", "воронёное", "воронёные"), "ловкость +1, защита −1"),
    "fireproof": (("огнеупорный", "огнеупорная", "огнеупорное", "огнеупорные"), "защищает от горения, движение −1"),
    "warded": (("заговорённый", "заговорённая", "заговорённое", "заговорённые"), "защищает от проклятия, удача −1"),
    "mirrored": (("зеркальный", "зеркальная", "зеркальное", "зеркальные"), "защищает от ослепления, защита −1"),
}


MAX_REINFORCED_BASE = 5   # plate (defense 5) + 1 exceeds the masterwork armor band (autobalance 4.4)


def _gear_variant(p, d, mv, sm):
    sm = dict(sm)
    resist = []
    if p == "reinforced":
        d, mv = d + 1, mv - 1
    elif p == "light":
        d, mv = d - 1, min(mv + 1, 0)
    elif p == "insulated":
        resist = ["slow"]
        sm["perception"] = sm.get("perception", 0) - 1
    elif p == "soaked":
        resist, d = ["poison"], d - 1
    elif p == "blackened":
        sm["dexterity"] = sm.get("dexterity", 0) + 1
        d -= 1
    elif p == "fireproof":
        resist, mv = ["burn"], mv - 1
    elif p == "warded":
        resist = ["curse"]
        sm["luck"] = sm.get("luck", 0) - 1
    elif p == "mirrored":
        resist, d = ["blind"], d - 1
    sm = {k: v for k, v in sm.items() if v}
    return d, max(mv, -3), sm, resist


SLOT_RU = {"armor": "Доспех", "shield": "Щит", "accessory": "Аксессуар"}


def _gear_desc(slot, d, mv, sm, resist, extra=""):
    parts = [f"{SLOT_RU[slot]}: защита {d:+d}"]
    if mv:
        parts.append(f"движение {mv:+d}")
    for k, v in sorted(sm.items()):
        parts.append(f"{STAT_RU[k]} {v:+d}")
    if resist:
        parts.append("иммунитет к: " + ", ".join(resist))
    s = ", ".join(parts) + ". Постоянное свойство при экипировке, не занимает слот усиления."
    if extra:
        s += " Вариант: " + extra + "."
    return s


# accessories: family, variant, name, stat_mods, defense, movement, resist, icon
ACCESSORIES = [
    ("ring", "strength", "Кольцо силы", {"strength": 1, "dexterity": -1}, 0, 0, [], "icon.item.ring"),
    ("ring", "dexterity", "Кольцо ловкости", {"dexterity": 1, "luck": -1}, 0, 0, [], "icon.item.ring"),
    ("ring", "intellect", "Кольцо разума", {"intellect": 1, "endurance": -1}, 0, 0, [], "icon.item.ring"),
    ("ring", "endurance", "Кольцо крепости", {"endurance": 1, "dexterity": -1}, 0, 0, [], "icon.item.ring"),
    ("ring", "perception", "Кольцо зоркости", {"perception": 1, "luck": -1}, 0, 0, [], "icon.item.ring"),
    ("ring", "luck", "Кольцо фортуны", {"luck": 1, "perception": -1}, 0, 0, [], "icon.item.ring"),
    ("amulet", "antivenom", "Амулет-противоядие", {"luck": -1}, 0, 0, ["poison"], "icon.item.necklace"),
    ("amulet", "blood", "Амулет запёкшейся крови", {"perception": -1}, 0, 0, ["bleed"], "icon.item.necklace"),
    ("amulet", "ember", "Амулет тлеющего угля", {"endurance": -1}, 0, 0, ["burn"], "icon.item.necklace"),
    ("amulet", "clarity", "Амулет ясного ума", {"strength": -1}, 0, 0, ["daze"], "icon.item.necklace"),
    ("amulet", "warding", "Оберег от сглаза", {"intellect": -1}, 0, 0, ["curse"], "icon.item.necklace"),
    ("amulet", "steadfast", "Амулет непоколебимости", {"dexterity": -1}, 0, 0, ["stun"], "icon.item.necklace"),
    ("amulet", "health", "Амулет здоровья", {"luck": -1}, 0, 0, ["sickness"], "icon.item.necklace"),
    ("cloak", "shadow", "Плащ теней", {"dexterity": 1}, -1, 0, [], "icon.item.cloak"),
    ("cloak", "wool", "Шерстяной плащ", {"dexterity": -1}, 0, 0, ["slow"], "icon.item.cloak"),
    ("cloak", "traveler", "Дорожный плащ", {"endurance": 1}, 0, -1, [], "icon.item.cloak"),
    ("boots", "swift", "Сапоги скорохода", {}, -1, 1, [], "icon.item.boots"),
    ("boots", "steady", "Подкованные сапоги", {"dexterity": -1}, 0, 0, ["root"], "icon.item.boots"),
    ("boots", "soft", "Мягкие сапоги", {"dexterity": 1, "endurance": -1}, 0, 0, [], "icon.item.boots"),
    ("gloves", "thief", "Перчатки взломщика", {"dexterity": 1, "strength": -1}, 0, 0, [], "icon.item.gauntlet"),
    ("gloves", "gauntlets", "Латные рукавицы", {"strength": 1, "dexterity": -1}, 1, 0, [], "icon.item.gauntlet"),
    ("belt", "giant", "Пояс силача", {"strength": 1, "intellect": -1}, 0, 0, [], None),
    ("belt", "pouches", "Пояс с подсумками", {"luck": 1, "dexterity": -1}, 0, 0, [], None),
    ("helm", "iron", "Железный шлем", {"perception": -1}, 1, 0, [], "icon.item.helmet"),
    ("helm", "circlet", "Обруч провидца", {"perception": 1, "strength": -1}, 0, 0, [], None),
    ("helm", "blinders", "Шлем с забралом", {"perception": -1}, 0, 0, ["blind"], "icon.item.helmet"),
]


def build_gear(reg: Registry) -> dict:
    out = {}
    for slot, table in (("armor", ARMOR), ("shield", SHIELDS)):
        for fam, noun, g, d, mv, sm, icon, props in table:
            out[(fam, "base")] = reg.add("gear", fam, "base", cap(noun), origin="builtin", media={"icon": icon},
                                         tags=[slot], description=_gear_desc(slot, d, mv, sm, []), slot=slot,
                                         defense=d, movement_mod=mv, stat_mods=sm, resist=[])
            for p in props:
                if p == "reinforced" and d >= MAX_REINFORCED_BASE:
                    raise CorpusError(f"gear {fam}: 'reinforced' would exceed the masterwork armor band (base defense {d})")
                forms, txt = GEAR_PROPS[p]
                d2, mv2, sm2, res = _gear_variant(p, d, mv, sm)
                out[(fam, p)] = reg.add("gear", fam, p, cap(f"{adj(forms, g)} {noun}"), media={"icon": icon},
                                        tags=[slot, p], description=_gear_desc(slot, d2, mv2, sm2, res, txt),
                                        slot=slot, defense=d2, movement_mod=mv2, stat_mods=sm2, resist=res)
    for fam, var, name, sm, d, mv, res, icon in ACCESSORIES:
        out[(fam, var)] = reg.add("gear", fam, var, name, media={"icon": icon} if icon else {},
                                  tags=["accessory"], description=_gear_desc("accessory", d, mv, sm, res),
                                  slot="accessory", defense=d, movement_mod=mv, stat_mods=sm, resist=res)
    return out


# ------------------------------------------------------------------ consumables

SAFE_HEAL_MAX = 7       # a risk-free consumable heals at most 7 HP (autobalance masterwork cap 7.15)
SAFE_CLEANSE_MAX = 4    # a risk-free cleanser removes at most 4 types (1.5 each)


def build_consumables(reg: Registry, E: dict) -> dict:
    C = {}

    def add(fam, var, name, desc, ops, *, target="self", rng=0, attack=None, risk=None, risk_check=None,
            icon="icon.item.potion_round", tags=()):
        body = {"target": target, "range": rng, "ops": ops}
        if attack:
            body["attack"] = attack
        if risk:
            body["risk"] = risk
            body["risk_check"] = risk_check
        C[(fam, var)] = reg.add("consumable", fam, var, name, description=desc, media={"icon": icon} if icon else {},
                                tags=list(tags), **body)

    heal = lambda n, t="self": {"op": "heal", "amount": n, "target": t}  # noqa: E731
    eff = lambda k, t="self": {"op": "apply_effect", "effect": E[k], "target": t}  # noqa: E731

    # healing (tiers) and risky healing
    for var, name, n in (("minor", "Малое зелье лечения", 3), ("std", "Зелье лечения", 5), ("major", "Большое зелье лечения", SAFE_HEAL_MAX)):
        add("healing_potion", var, name, f"Выпить: восстановить {n} ОЗ.", [heal(n)], icon="icon.item.potion_health", tags=["heal"])
    add("healing_potion", "murky", "Мутное зелье лечения",
        "Выпить: восстановить 8 ОЗ. Риск: проверка выносливости (обычная), при провале — недуг.",
        [heal(8)], risk=[eff(("sickness", "std"))], risk_check={"stat": "endurance", "difficulty": "normal"},
        icon="icon.item.potion_drink_me", tags=["heal", "risk"])
    add("healing_potion", "fizzing", "Шипучее зелье лечения",
        "Выпить: восстановить 10 ОЗ. Риск: проверка удачи (сложная), при провале — оглушение на ход.",
        [heal(10)], risk=[eff(("stun", "weak"))], risk_check={"stat": "luck", "difficulty": "hard"},
        icon="icon.item.flask_bubbling", tags=["heal", "risk"])
    # food & herbs
    add("food", "bread", "Хлеб путника", "Съесть: восстановить 1 ОЗ и снять усталость (слабость).",
        [heal(1), {"op": "remove_effect", "canonical": "weakness", "target": "self"}], icon="icon.item.bread", tags=["heal", "food"])
    add("food", "jerky", "Вяленое мясо", "Съесть: восстановить 2 ОЗ.", [heal(2)], icon="icon.item.meat", tags=["heal", "food"])
    add("food", "cheese", "Головка сыра", "Съесть: восстановить 2 ОЗ союзнику рядом (можно передать).",
        [heal(2, "ally")], target="ally", rng=1, icon="icon.item.cheese", tags=["heal", "food"])
    add("herb", "healing", "Целебная трава", "Приложить к ране союзника рядом: восстановить 3 ОЗ.",
        [heal(3, "ally")], target="ally", rng=1, icon=None, tags=["heal", "herb"])
    add("herb", "mushroom", "Сомнительный гриб",
        "Съесть: восстановить 4 ОЗ. Риск: проверка удачи (обычная), при провале — отравление.",
        [heal(4)], risk=[eff(("poison", "std"))], risk_check={"stat": "luck", "difficulty": "normal"}, icon=None,
        tags=["heal", "risk", "herb"])
    # cleansers
    for var, name, key, desc, t, r in (
        ("antidote", "Противоядие", "antidote", "Снимает отравление.", "self", 0),
        ("bandage", "Бинт", "bandage", "Перевязать себя или союзника рядом: снимает кровотечение.", "ally", 1),
        ("salve", "Мазь от ожогов", "douse", "Снимает горение.", "self", 0),
        ("salts", "Нюхательная соль", "clarity", "Снимает ослепление и помутнение.", "self", 0),
        ("holy_oil", "Освящённое масло", "ward", "Снимает проклятие и слабость.", "self", 0),
        ("tea", "Согревающий чай", "warmth", "Снимает замедление.", "self", 0),
        ("purgative", "Очищающий отвар", "purify", "Снимает яд, кровотечение, горение и недуг.", "self", 0),
    ):
        add("cleanser", var, name, desc, [eff(("cleanse", key), t)], target=t, rng=r, icon="icon.item.vial", tags=["cleanse"])
    # broad cleanse (> SAFE_CLEANSE_MAX types) always carries a real risk
    add("cleanser", "balm", "Горький бальзам",
        "Снимает отравление, кровотечение, горение, слабость и проклятие. Риск: проверка выносливости (обычная), "
        "при провале — тошнота. Редкость: только в сокровищах.",
        [eff(("cleanse", "deep"))], risk=[eff(("sickness", "weak"))], risk_check={"stat": "endurance", "difficulty": "normal"},
        icon="icon.item.vial", tags=["cleanse", "risk"])
    add("tonic", "regen_weak", "Укрепляющая настойка", "Регенерация: 1 ОЗ в начале хода, 3 х. Занимает слот усиления.",
        [eff(("regen", "weak"))], tags=["buff"])
    add("tonic", "regen", "Тролличья настойка",
        "Регенерация: 2 ОЗ в начале хода, 3 х. Риск: проверка выносливости (обычная), при провале — тошнота.",
        [eff(("regen", "std"))], risk=[eff(("sickness", "weak"))], risk_check={"stat": "endurance", "difficulty": "normal"},
        tags=["buff", "risk"])
    # buff elixirs: safe weak + risky standard
    BUFF_NAMES = {
        "might": ("Настойка силы", "Эликсир мощи", "weakness", "endurance"),
        "guarded": ("Отвар осторожности", "Эликсир стойкости", "slow", "endurance"),
        "haste": ("Отвар лёгкого шага", "Эликсир ускорения", "sickness", "endurance"),
        "focus": ("Чай ясности", "Эликсир сосредоточения", "daze", "intellect"),
        "keen": ("Капли зоркости", "Эликсир кошачьего глаза", "blind", "perception"),
        "fortune": ("Монетка на удачу", "Эликсир фортуны", "curse", "luck"),
        "nimble": ("Масло гибкости", "Эликсир проворства", "slow", "dexterity"),
        "vigor": ("Бодрящий отвар", "Эликсир бодрости", "sickness", "endurance"),
    }
    from .effects import BUFFS
    names_by_canon = {c: {t[0]: t[1] for t in tiers} for c, _f, tiers, _tpl in BUFFS}
    for canon, (safe, risky, risk_canon, risk_stat) in BUFF_NAMES.items():
        add("elixir", f"{canon}_weak", safe, f"Усиление «{names_by_canon[canon]['weak']}». Занимает слот усиления.",
            [eff((canon, "weak"))], tags=["buff"], icon="icon.item.potion_round" if canon != "fortune" else "icon.item.coins")
        add("elixir", f"{canon}_std", risky,
            f"Усиление «{names_by_canon[canon]['std']}». Риск: проверка ({STAT_RU[risk_stat]}, лёгкая), "
            f"при провале — слабое отрицательное состояние.",
            [eff((canon, "std"))], risk=[eff((risk_canon, "weak"))], risk_check={"stat": risk_stat, "difficulty": "easy"},
            tags=["buff", "risk"])
    add("elixir", "berserk", "Зелье берсерка",
        "Ярость берсерка (урон +3, 1 х). Риск: проверка выносливости (обычная), при провале — 1 урон себе.",
        [eff(("might", "strong"))], risk=[{"op": "damage", "amount": 1, "target": "self"}],
        risk_check={"stat": "endurance", "difficulty": "normal"}, icon="icon.item.flask_bubbling", tags=["buff", "risk"])
    add("elixir", "stoneskin", "Зелье каменной кожи",
        "Каменная кожа (защита +3, движение −1, 2 х). Риск: проверка выносливости (обычная), при провале — скованность.",
        [eff(("guarded", "strong"))], risk=[eff(("root", "weak"))], risk_check={"stat": "endurance", "difficulty": "normal"},
        icon="icon.item.flask_bubbling", tags=["buff", "risk"])
    # offensive: always an active attack with a check
    OFF = [
        ("fire_flask", "Огненная склянка", "dexterity", 4, 2, 0, [eff(("burn", "weak"), "enemy")], "area", "поджигает"),
        ("frost_flask", "Ледяная склянка", "dexterity", 4, 2, 0, [eff(("slow", "std"), "enemy")], "enemy", "замедляет"),
        ("acid_flask", "Склянка кислоты", "dexterity", 4, 2, 0, [eff(("exposed", "std"), "enemy")], "enemy", "разъедает защиту"),
        ("poison_dart", "Ядовитый дротик", "dexterity", 5, 1, 1, [eff(("poison", "std"), "enemy")], "enemy", "отравляет"),
        ("smoke_bomb", "Дымовая шашка", "dexterity", 4, 0, 1, [eff(("blind", "weak"), "enemy")], "area", "ослепляет"),
        ("thunderstone", "Громовой камень", "strength", 3, 1, -1, [eff(("stun", "weak"), "enemy")], "enemy", "может оглушить"),
        ("net", "Ловчая сеть", "dexterity", 3, 0, 0, [eff(("root", "std"), "enemy")], "enemy", "опутывает"),
        ("holy_water", "Склянка святой воды", "intellect", 4, 3, 1, [], "enemy", "бросок на интеллекте, без доп. эффекта"),
        ("pepper", "Перечный порошок", "dexterity", 2, 0, 2, [eff(("daze", "weak"), "enemy")], "enemy", "сбивает с толку"),
        ("blasting_pot", "Взрывной горшок", "strength", 3, 5, -1, [], "area", "мощный взрыв"),
    ]
    for var, name, stat, rng_, dmg, acc, on_hit, target, txt in OFF:
        risk = risk_check = None
        desc = (f"Бросок: проверка ({STAT_RU[stat]}{acc:+d}) против защиты цели, дальность {rng_}, урон {dmg}; {txt}.")
        if var == "blasting_pot":
            risk = [{"op": "damage", "amount": 2, "target": "self"}]
            risk_check = {"stat": "dexterity", "difficulty": "normal"}
            desc += " Риск: проверка ловкости (обычная), при провале — 2 урона себе."
        add("throwable", var, name, desc, [], target=target, rng=rng_, risk=risk, risk_check=risk_check,
            attack={"name": "Бросок", "stat": stat, "range": rng_, "damage": dmg, "accuracy": acc, "on_hit": on_hit},
            icon="icon.item.potion_poison" if "flask" in var or var == "poison_dart" else None, tags=["offensive"])
    # scrolls
    add("scroll", "healing", "Свиток исцеления", "Прочесть: союзник в 4 клетках восстанавливает 5 ОЗ.",
        [eff(("heal", "std"), "ally")], target="ally", rng=4, icon="icon.item.scroll", tags=["heal", "scroll"])
    add("scroll", "lightning", "Свиток молнии", "Прочесть: атака интеллектом, дальность 6, урон 4.", [],
        target="enemy", rng=6, attack={"name": "Молния со свитка", "stat": "intellect", "range": 6, "damage": 4,
                                        "accuracy": 0, "on_hit": []}, icon="icon.item.scroll", tags=["offensive", "scroll"])
    add("scroll", "warding", "Свиток защиты", "Прочесть: союзник в 3 клетках получает «Стойкость» (защита +2, 2 х). "
        "Риск: проверка интеллекта (лёгкая), при провале — рассеянность у читающего.",
        [eff(("guarded", "std"), "ally")], target="ally", rng=3, risk=[eff(("daze", "weak"))],
        risk_check={"stat": "intellect", "difficulty": "easy"}, icon="icon.item.scroll", tags=["buff", "scroll", "risk"])
    add("scroll", "release", "Свиток освобождения", "Прочесть: снимает обездвиживание, немоту и замедление с союзника в 3 клетках.",
        [eff(("cleanse", "release"), "ally")], target="ally", rng=3, icon="icon.item.scroll", tags=["cleanse", "scroll"])
    add("scroll", "blast", "Свиток огненного взрыва",
        "Прочесть: атака интеллектом по области, дальность 5, урон 3. Риск: проверка интеллекта (обычная), при провале — ожог себе.",
        [], target="area", rng=5, attack={"name": "Огненный взрыв со свитка", "stat": "intellect", "range": 5, "damage": 3,
                                          "accuracy": 0, "on_hit": [eff(("burn", "weak"), "enemy")]},
        risk=[eff(("burn", "weak"))], risk_check={"stat": "intellect", "difficulty": "normal"}, icon="icon.item.scroll",
        tags=["offensive", "scroll", "risk"])
    # rule check: risk-free consumables stay inside the masterwork band
    for key, cid in C.items():
        rec = reg.records[cid]
        if rec.get("risk"):
            continue
        for op in rec["ops"]:
            if op["op"] == "heal" and op["amount"] > SAFE_HEAL_MAX:
                raise CorpusError(f"{cid}: risk-free heal {op['amount']} > {SAFE_HEAL_MAX}")
            if op["op"] == "apply_effect" and len(reg.records[op["effect"]]["effect"].get("cleanses", [])) > SAFE_CLEANSE_MAX:
                raise CorpusError(f"{cid}: risk-free cleanse of more than {SAFE_CLEANSE_MAX} types")
    return C


# ------------------------------------------------------------------ tools
# tool group key -> (group name, description of the real use)
TOOL_GROUPS = {
    "lockpick": ("Инструменты: взлом замков", "бонус к проверке «вскрыть замок» (ловкость) у дверей, сундуков и люков"),
    "pry": ("Инструменты: выламывание", "бонус к проверке «выломать» (сила) у дверей, ящиков, саркофагов и завалов"),
    "climb": ("Инструменты: лазание", "обязательны для переправы через расщелины и спуска по обрыву"),
    "light": ("Инструменты: освещение", "бонус к проверке «обыскать» (восприятие) тайников и тёмных ниш"),
    "holy": ("Инструменты: святыни", "бонус к проверкам у проклятых печатей, алтарей и нечистых ловушек"),
    "trap": ("Инструменты: обезвреживание", "бонус к проверке «обезвредить» (ловкость) у ловушек"),
    "lore": ("Инструменты: чтение", "бонус к проверке «прочесть» (интеллект) у надписей, книг и карт"),
    "dig": ("Инструменты: копание", "бонус к проверке «обыскать» (сила) у могил, куч и мягкой земли"),
    "cut": ("Инструменты: рубка", "бонус к проверке «расчистить» (сила) у зарослей и паутины"),
}

# family, variant, name, group or None, bonus, consumed, status, reason, icon
TOOLS = [
    ("lockpick", "simple", "Простые отмычки", "lockpick", 1, False, "icon.item.lockpicks"),
    ("lockpick", "fine", "Тонкие отмычки", "lockpick", 2, True, "icon.item.lockpicks"),
    ("lockpick", "master", "Набор мастера-взломщика", "lockpick", 3, True, "icon.item.lockpicks"),
    ("lockpick", "wire", "Кусок проволоки", "lockpick", 1, True, None),
    ("lockpick", "hairpin", "Шпилька", "lockpick", 1, True, None),
    ("lockpick", "skeleton", "Отмычка-скелет", "lockpick", 2, False, "icon.item.key_skeleton"),
    ("pry", "crowbar", "Ломик", "pry", 1, False, None),
    ("pry", "heavy_crowbar", "Тяжёлый лом", "pry", 2, False, None),
    ("pry", "chisel", "Зубило", "pry", 1, True, None),
    ("pry", "wedge", "Железный клин", "pry", 2, True, None),
    ("pry", "ram", "Малый таран", "pry", 3, True, None),
    ("climb", "rope", "Верёвка", "climb", 1, False, "icon.item.rope"),
    ("climb", "silk_rope", "Шёлковая верёвка", "climb", 2, False, "icon.item.rope"),
    ("climb", "hook", "Кошка с верёвкой", "climb", 3, True, "icon.item.rope"),
    ("climb", "pitons", "Скальные крючья", "climb", 2, True, None),
    ("climb", "ladder", "Складная лестница", "climb", 1, False, None),
    ("light", "torch", "Факел", "light", 1, True, "icon.item.torch"),
    ("light", "lantern", "Фонарь", "light", 1, False, "icon.item.lantern"),
    ("light", "hooded_lantern", "Потайной фонарь", "light", 2, False, "icon.item.lantern"),
    ("light", "glowstone", "Светящийся камень", "light", 2, True, None),
    ("light", "candle", "Восковая свеча", "light", 1, True, None),
    ("holy", "symbol", "Священный символ", "holy", 1, False, None),
    ("holy", "relic", "Освящённая реликвия", "holy", 2, False, None),
    ("holy", "prayer_beads", "Чётки", "holy", 1, False, None),
    ("holy", "incense", "Ладан", "holy", 2, True, None),
    ("holy", "chalk", "Освящённый мел", "holy", 3, True, None),
    ("trap", "kit", "Набор сапёра", "trap", 2, False, None),
    ("trap", "pliers", "Щипцы", "trap", 1, False, None),
    ("trap", "probe", "Щуп", "trap", 1, False, None),
    ("trap", "wax", "Воск для механизмов", "trap", 2, True, None),
    ("lore", "magnifier", "Увеличительное стекло", "lore", 1, False, None),
    ("lore", "lexicon", "Словарь древних рун", "lore", 2, False, "icon.item.book"),
    ("lore", "decoder", "Шифровальная таблица", "lore", 3, True, "icon.item.scroll"),
    ("lore", "chart", "Звёздная карта", "lore", 1, False, "icon.item.treasure_map"),
    ("dig", "shovel", "Лопата", "dig", 1, False, None),
    ("dig", "pickaxe", "Кирка", "dig", 2, False, None),
    ("dig", "trowel", "Совок", "dig", 1, False, None),
    ("cut", "machete", "Тесак для зарослей", "cut", 1, False, None),
    ("cut", "sickle", "Серп", "cut", 1, False, None),
    ("cut", "saw", "Пила", "cut", 2, False, None),
    ("cut", "oil", "Горючее масло", "cut", 3, True, None),
]
# a tool can serve several groups (typed membership, OR semantics)
EXTRA_GROUPS = {"cut": [("light", "torch")], "pry": [("dig", "pickaxe")]}
# tools with no supported interaction yet: never invented, marked needs_mechanic
TOOLS_UNSUPPORTED = [
    ("craft", "smith_hammer", "Кузнечный молот", "нужен обработчик ремонта/крафта"),
    ("craft", "alchemy_kit", "Набор алхимика", "нужен обработчик алхимического крафта"),
    ("craft", "sewing_kit", "Швейный набор", "нужен обработчик ремонта снаряжения"),
    ("craft", "whetstone", "Точильный камень", "нужен обработчик временной заточки оружия"),
    ("survival", "fishing_rod", "Удочка", "нужен обработчик рыбалки/добычи пищи"),
    ("survival", "bedroll", "Спальный мешок", "нужен обработчик привала/отдыха"),
    ("survival", "cooking_pot", "Котелок", "нужен обработчик приготовления пищи"),
    ("survival", "spyglass", "Подзорная труба", "нужен обработчик дальности обзора/тумана"),
    ("social", "lute", "Лютня", "нужен обработчик выступления/социальных бонусов"),
    ("social", "dice_set", "Набор игральных костей", "нужен обработчик азартной игры"),
]


def build_tools(reg: Registry) -> dict:
    T = {}
    for fam, var, name, grp, bonus, consumed, icon in TOOLS:
        _gname, use = TOOL_GROUPS[grp]
        desc = f"Инструмент (+{bonus}): {use}." + (" Расходуется при использовании." if consumed else "")
        T[(fam, var)] = reg.add("tool", fam, var, name, description=desc, media={"icon": icon} if icon else {},
                                tags=[grp], bonus=bonus, consumed_on_use=consumed)
    for fam, var, name, why in TOOLS_UNSUPPORTED:
        T[(fam, var)] = reg.add("tool", fam, var, name, status="needs_mechanic", reason=why,
                                description=f"Нет поддерживаемого взаимодействия: {why}.", tags=[fam], bonus=1,
                                consumed_on_use=False)
    for grp, (gname, use) in TOOL_GROUPS.items():
        members = [T[(f, v)] for f, v, _n, g, *_ in TOOLS if g == grp or (f, v) in EXTRA_GROUPS.get(grp, ())]
        T[("group", grp)] = reg.add("group", "tool", grp, gname, origin="builtin", purpose="tool", members=members,
                                    description=f"Владение любым предметом группы даёт {use}.")
    return T


# ------------------------------------------------------------------ ordinary items
ITEMS = {
    "valuable": ("ценности", [
        ("coins", "Горсть монет", "медь и серебро", "icon.item.coins"), ("goblet", "Серебряный кубок", "серебро", None),
        ("pearl", "Речная жемчужина", "жемчуг", None), ("ruby", "Неогранённый рубин", "рубин", None),
        ("jade", "Нефритовая статуэтка", "нефрит", None), ("ring", "Золотой перстень", "золото", None),
        ("brooch", "Брошь с гравировкой", "бронза", None), ("crown", "Помятая корона", "позолота", None),
        ("idol", "Каменный идол", "камень", None), ("amber", "Кусок янтаря", "янтарь", None)]),
    "material": ("материалы", [
        ("iron_ingot", "Железный слиток", "железо", None), ("copper_wire", "Моток медной проволоки", "медь", None),
        ("leather", "Кусок выделанной кожи", "кожа", None), ("cloth", "Рулон сукна", "ткань", None),
        ("wax", "Брусок пчелиного воска", "воск", None), ("resin", "Комок смолы", "смола", None),
        ("feather", "Перо ворона", "перо", None), ("silver_dust", "Мешочек серебряной пыли", "серебро", None),
        ("crystal", "Друза горного хрусталя", "хрусталь", None)]),
    "household": ("быт", [
        ("mug", "Глиняная кружка", "глина", None), ("spoon", "Деревянная ложка", "дерево", None),
        ("comb", "Костяной гребень", "кость", None), ("pipe", "Курительная трубка", "дерево", None),
        ("blanket", "Шерстяное одеяло", "шерсть", None), ("bell", "Медный колокольчик", "медь", None),
        ("doll", "Тряпичная кукла", "ткань", None), ("cards", "Потрёпанная колода карт", "бумага", None),
        ("mirror", "Карманное зеркальце", "стекло", None)]),
    "trophy": ("трофеи", [
        ("wolf_pelt", "Волчья шкура", "мех", None), ("orc_tusk", "Клык орка", "кость", None),
        ("goblin_charm", "Гоблинский амулет", "кость и бусины", None), ("skull", "Пожелтевший череп", "кость", None),
        ("spider_silk", "Паучий шёлк", "шёлк", None), ("ectoplasm", "Склянка эктоплазмы", "эктоплазма", None),
        ("bandit_badge", "Разбойничья бляха", "латунь", None), ("cult_mask", "Маска культиста", "дерево", None),
        ("ember_core", "Тлеющее ядро", "огненный камень", None), ("bear_claw", "Медвежий коготь", "кость", None),
        ("slime_gel", "Комок слизи", "слизь", None)]),
    "document": ("документы", [
        ("letter", "Запечатанное письмо", "бумага", "icon.item.scroll"), ("map", "Старая карта округи", "пергамент", "icon.item.treasure_map"),
        ("diary", "Дневник путешественника", "бумага", "icon.item.book"), ("decree", "Указ старосты", "пергамент", "icon.item.scroll"),
        ("receipt", "Долговая расписка", "бумага", None), ("song", "Листок с балладой", "бумага", None),
        ("recipe", "Рецепт бабушкиного пирога", "бумага", None), ("bounty", "Объявление о награде", "бумага", None),
        ("prayer", "Молитвенник", "пергамент", "icon.item.book"), ("ledger", "Счётная книга", "бумага", "icon.item.book"),
        ("parcel", "Перевязанный свёрток", "ткань", "icon.item.backpack")]),
}


def build_items(reg: Registry) -> dict:
    I = {}
    for fam, (fam_ru, rows) in ITEMS.items():
        for var, name, material, icon in rows:
            I[(fam, var)] = reg.add("item", fam, var, name, description=f"Обычная вещь ({fam_ru}). Без игровых свойств; "
                                    f"используется в заданиях, наградах и наполнении.", media={"icon": icon} if icon else {},
                                    tags=[fam], material=material)
    return I
