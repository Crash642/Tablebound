"""Encounters: ready compositions of enemies (+ context encounter groups)."""

from __future__ import annotations

from .characters import threat
from .core import Registry

# family(subtype), variant, name, [(enemy family, variant, count)], contexts
ENCOUNTERS = [
    ("skeleton", "patrol", "Дозор скелетов", [("skeleton", "warrior", 3)], ["dungeon", "crypt"]),
    ("skeleton", "volley", "Костяные стрелки", [("skeleton", "archer", 2), ("skeleton", "warrior", 1)], ["crypt", "ruins"]),
    ("skeleton", "phalanx", "Костяная фаланга", [("skeleton", "spearman", 2), ("skeleton", "brute", 1)], ["dungeon", "ruins"]),
    ("skeleton", "honor_guard", "Почётная стража склепа", [("skeleton", "knight", 1), ("skeleton", "warrior", 2)], ["crypt"]),
    ("skeleton", "ritual", "Пляска костей", [("skeleton", "bonecaster", 1), ("skeleton", "warrior", 2), ("skeleton", "crawler", 2)], ["crypt", "dungeon"]),
    ("goblin", "ambush", "Засада гоблинов", [("goblin", "raider", 2), ("goblin", "archer", 1)], ["forest", "road"]),
    ("goblin", "pack", "Гоблинская ватага", [("goblin", "grunt", 4)], ["dungeon", "forest"]),
    ("goblin", "warband", "Гоблинский отряд с шаманом", [("goblin", "guard", 1), ("goblin", "grunt", 2), ("goblin", "shaman", 1)], ["dungeon"]),
    ("goblin", "camp", "Лагерь гоблинского вожака", [("goblin", "boss", 1), ("goblin", "grunt", 2), ("goblin", "healer", 1)], ["forest", "dungeon"]),
    ("goblin", "trappers", "Гоблины-ловчие", [("goblin", "trapper", 2), ("goblin", "archer", 1)], ["forest"]),
    ("orc", "patrol", "Орочий разъезд", [("orc", "grunt", 2)], ["road", "ruins"]),
    ("orc", "warband", "Орочья банда", [("orc", "brute", 1), ("orc", "grunt", 2)], ["road", "ruins"]),
    ("orc", "raid", "Налёт орков", [("orc", "raider", 2), ("orc", "thrower", 1)], ["road", "village"]),
    ("orc", "war_party", "Боевой отряд орочьего вождя", [("orc", "chief", 1), ("orc", "drummer", 1), ("orc", "grunt", 2)], ["ruins"]),
    ("orc", "shamans", "Шаман и его телохранитель", [("orc", "shaman", 1), ("orc", "brute", 1)], ["ruins", "forest"]),
    ("undead", "horde", "Толпа мертвецов", [("undead", "zombie", 4)], ["crypt", "village"]),
    ("undead", "crypt", "Голодные гули", [("undead", "ghoul", 2), ("undead", "zombie", 2)], ["crypt"]),
    ("undead", "haunting", "Призрачное наваждение", [("undead", "ghost", 2)], ["ruins", "crypt"]),
    ("undead", "funeral", "Мёртвая процессия", [("undead", "mourner", 1), ("undead", "bloated", 1), ("undead", "zombie", 2)], ["crypt"]),
    ("undead", "barrow", "Курган умертвия", [("undead", "wight", 1), ("undead", "ghoul", 2)], ["crypt"]),
    ("beast", "wolfpack", "Волчья стая", [("beast", "wolf", 3)], ["forest", "road"]),
    ("beast", "hunt", "Охота вожака стаи", [("beast", "alpha", 1), ("beast", "wolf", 2)], ["forest"]),
    ("beast", "lair", "Берлога медведя", [("beast", "bear", 1)], ["forest"]),
    ("beast", "nest", "Паучье гнездо", [("beast", "spider", 2), ("beast", "spitter", 1)], ["dungeon", "forest"]),
    ("beast", "rats", "Крысиное нашествие", [("beast", "rat", 5)], ["dungeon", "village"]),
    ("beast", "boars", "Разъярённые вепри", [("beast", "boar", 2)], ["forest"]),
    ("bandit", "patrol", "Разбойничий дозор", [("bandit", "thug", 2), ("bandit", "crossbow", 1)], ["road", "village"]),
    ("bandit", "ambush", "Засада на тракте", [("bandit", "cutthroat", 2), ("bandit", "crossbow", 2)], ["road"]),
    ("bandit", "camp", "Стан атамана", [("bandit", "captain", 1), ("bandit", "thug", 2), ("bandit", "medic", 1)], ["forest"]),
    ("bandit", "toll", "Незаконная застава", [("bandit", "bruiser", 1), ("bandit", "thug", 2)], ["road"]),
    ("bandit", "firestarters", "Поджигатели", [("bandit", "arsonist", 2), ("bandit", "thug", 1)], ["village"]),
    ("cultist", "circle", "Тайный круг", [("cultist", "acolyte", 3), ("cultist", "invoker", 1)], ["ruins", "dungeon"]),
    ("cultist", "fanatics", "Фанатики", [("cultist", "zealot", 3)], ["village", "ruins"]),
    ("cultist", "rite", "Чёрная месса", [("cultist", "dark_priest", 1), ("cultist", "priest", 1), ("cultist", "acolyte", 2)], ["crypt"]),
    ("cultist", "procession", "Шествие культистов", [("cultist", "priest", 1), ("cultist", "zealot", 2)], ["village"]),
    ("mage", "duel", "Вызов огненного мага", [("mage", "pyromancer", 1)], ["ruins"]),
    ("mage", "conclave", "Конклав отступников", [("mage", "pyromancer", 1), ("mage", "frost", 1), ("mage", "warder", 1)], ["ruins"]),
    ("mage", "apprentices", "Сбежавшие ученики", [("mage", "apprentice", 3)], ["ruins", "village"]),
    ("mage", "renegade", "Логово чародея", [("mage", "renegade", 1), ("mage", "apprentice", 2)], ["ruins", "dungeon"]),
    ("elemental", "sparks", "Рой искр", [("elemental", "wisp", 4)], ["dungeon"]),
    ("elemental", "guardian", "Каменный страж", [("elemental", "stone", 1)], ["dungeon", "ruins"]),
    ("elemental", "storm", "Буря в подземелье", [("elemental", "air", 2), ("elemental", "wisp", 2)], ["dungeon"]),
    ("elemental", "inferno", "Огненное пекло", [("elemental", "fire", 1), ("elemental", "wisp", 2)], ["dungeon"]),
    ("elemental", "glacier", "Ледяная пещера", [("elemental", "frost", 1), ("elemental", "air", 1)], ["dungeon"]),
    ("mimic", "vault", "Сокровищница мимиков", [("mimic", "chest", 1), ("mimic", "small", 2)], ["dungeon"]),
    ("mimic", "small_ones", "Выводок мимиков", [("mimic", "small", 3)], ["dungeon", "ruins"]),
    ("slime", "pool", "Лужа слизней", [("slime", "ooze", 3)], ["dungeon"]),
    ("slime", "acid", "Кислотный разлив", [("slime", "acid", 1), ("slime", "ooze", 2)], ["dungeon"]),
    ("mixed", "wolfriders", "Гоблины с волками", [("goblin", "raider", 2), ("beast", "wolf", 2)], ["forest", "road"]),
    ("mixed", "orc_goblins", "Орк и гоблинская мелочь", [("orc", "brute", 1), ("goblin", "grunt", 3)], ["dungeon", "road"]),
    ("mixed", "cult_dead", "Культист и поднятые мертвецы", [("cultist", "invoker", 1), ("undead", "zombie", 3)], ["crypt", "village"]),
    ("mixed", "bandit_dogs", "Разбойники с волкодавами", [("bandit", "thug", 2), ("beast", "wolf", 2)], ["road"]),
    ("mixed", "mage_sparks", "Маг и огненные искры", [("mage", "pyromancer", 1), ("elemental", "wisp", 3)], ["ruins"]),
    ("mixed", "necro_bones", "Тёмный жрец и скелеты", [("cultist", "dark_priest", 1), ("skeleton", "warrior", 3)], ["crypt"]),
    ("boss", "black_tower", "Тронный зал Чёрной башни", [("boss", "black_tower_master", 1), ("cultist", "acolyte", 2), ("skeleton", "warrior", 2)], []),
    ("boss", "lich", "Пробуждение Короля-лича", [("boss", "lich_king", 1), ("undead", "ghoul", 2)], []),
    ("boss", "spider", "Логово Матери пауков", [("boss", "spider_mother", 1), ("beast", "spider", 2)], []),
    ("boss", "warlord", "Ставка военачальника", [("boss", "warlord", 1), ("orc", "brute", 1), ("orc", "grunt", 2)], []),
    ("boss", "raven", "Гнездо Седого Ворона", [("boss", "grey_raven", 1), ("bandit", "cutthroat", 2)], []),
    ("boss", "magma", "Сердце вулкана", [("boss", "magma_lord", 1), ("elemental", "wisp", 2)], []),
]
CONTEXT_RU = {"dungeon": "подземелье", "forest": "лес", "road": "тракт", "village": "деревня", "crypt": "склеп", "ruins": "руины"}


def difficulty(total: float) -> str:
    for limit, label in ((4, "trivial"), (9, "easy"), (15, "normal"), (23, "hard"), (33, "very_hard")):
        if total < limit:
            return label
    return "heroic"


def build(reg: Registry, EN: dict, RG: dict) -> dict:
    out = {}
    for fam, var, name, members, ctx in ENCOUNTERS:
        mem = [{"ref": EN[(f, v)], "count": c} for f, v, c in members]
        total = sum(threat(reg.records[m["ref"]]) * m["count"] for m in mem)
        diff = difficulty(total)
        n = sum(m["count"] for m in mem)
        reward = RG["small"] if diff in ("trivial", "easy") else RG["medium"] if diff in ("normal", "hard") else RG["large"]
        comp = ", ".join(f"{reg.records[m['ref']]['name']} ×{m['count']}" for m in mem)
        out[(fam, var)] = reg.add(
            "encounter", fam, var, name, members=mem, difficulty=diff, min_cells=9 + 4 * n, reward_group=reward,
            tags=ctx, sets=["story"] if fam == "boss" else [],
            description=f"Состав: {comp}. Оценка сложности: {diff} (угроза {total:.1f}). Нужно не менее {9 + 4 * n} свободных клеток."
                        + (" Сюжетная встреча с боссом." if fam == "boss" else ""))
    groups = {}
    for ctx, ru in CONTEXT_RU.items():
        members = [out[(f, v)] for f, v, _n, _m, c in ENCOUNTERS if ctx in c]
        groups[ctx] = reg.add("group", "encounter", ctx, f"Встречи: {ru}", origin="builtin", purpose="encounter", members=members,
                              description=f"Допустимые встречи для контекста «{ru}» (случайный выбор при подготовке).")
    out["_groups"] = groups
    return out
