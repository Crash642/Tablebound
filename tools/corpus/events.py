"""Events: four categories x templates x contexts (+ event_pool groups).

`impact` is computed from the ops only (never from text) with the candidate cost table
below; autobalance may later replace the table, the test recomputes it."""

from __future__ import annotations


from .core import Registry

CTX = {  # context -> (locative, tier)
    "dungeon": ("в подземелье", 3), "crypt": ("в склепе", 3), "ruins": ("в руинах", 2), "forest": ("в лесу", 2),
    "road": ("на тракте", 1), "village": ("в деревне", 1),
}
TARGET_MULT = {"party": 2.0, "area": 2.0}
SPAWN_COST = {"trivial": 0.5, "easy": 1.0, "normal": 2.0, "hard": 3.0, "very_hard": 4.5, "heroic": 6.0}
RANK = ["trivial", "easy", "normal", "hard", "very_hard", "heroic"]


def impact(ops: list[dict], records: dict) -> float:
    """Research candidate-1 formula (model-only): I = sum |hp|/4 * rf + potency * duration/2 * rf + spawn threat,
    positive and negative parts added in absolute value; rf = 1 (one), 2 (party/area)."""
    total = 0.0
    for op in ops:
        m = TARGET_MULT.get(op.get("target", ""), 1.0)
        k = op["op"]
        if k in ("damage", "heal"):
            total += op["amount"] / 4 * m
        elif k == "apply_effect":
            e = records[op["effect"]]["effect"]
            if e["mode"] == "instant":
                total += max(e.get("damage", 0), e.get("heal", 0)) / 4 * m + 0.25 * len(e.get("cleanses", [])) * m
            else:
                total += e["potency"] * e["duration_turns"] / 2 * m
        elif k == "remove_effect":
            total += 0.5 * m
        elif k in ("give_item", "remove_item"):
            total += 0.5 * op.get("count", 1)
        elif k == "spawn_encounter":
            total += SPAWN_COST[records[op["encounter"]]["difficulty"]]
        elif k == "set_flag":
            total += 0.1
        elif k == "start_quest":
            total += 0.3
        elif k == "end_turn":
            total += 1.0
        elif k == "reveal_area":
            total += 0.3
    return round(min(10.0, max(0.0, total)), 2)


# negative-event saves (per affected hero, system-digital; success skips harmful ops). Spawns and pure interrupts have none.
SAVES = {
    "rockfall": ("perception", "normal"), "gas": ("endurance", "normal"), "draft": ("endurance", "easy"),
    "bad_omen": ("luck", "normal"), "tripwire": ("perception", "easy"), "swarm": ("luck", "easy"), "fatigue": ("endurance", "normal"),
    "miasma": ("endurance", "normal"), "collapse": ("luck", "hard"), "storm": ("luck", "normal"), "wail": ("luck", "normal"),
    "thorns": ("perception", "easy"), "quicksand": ("luck", "normal"), "flare": ("luck", "normal"), "darkness": ("perception", "normal"),
    "false_alarm": ("perception", "normal"), "spores_forest": ("endurance", "easy"),
}
SAVE_RU = {"perception": "восприятие", "endurance": "выносливость", "luck": "удача", "dexterity": "ловкость"}
DIFF_RU = {"easy": "лёгкая", "normal": "обычная", "hard": "сложная"}

HARMFUL_OPS = {"damage", "spawn_encounter", "end_turn", "remove_item"}


def harmful(op: dict, records: dict) -> bool:
    if op["op"] in HARMFUL_OPS:
        return True
    if op["op"] == "apply_effect":
        return records[op["effect"]]["effect"]["polarity"] == "debuff"
    return False


def beneficial(op: dict, records: dict) -> bool:
    if op["op"] in ("heal", "give_item", "remove_effect"):
        return True
    if op["op"] == "apply_effect":
        return records[op["effect"]]["effect"]["polarity"] == "buff"
    return False


def build(reg: Registry, E: dict, ENC: dict, FG: dict, RG: dict, IT: dict, CN: dict, WO: dict, KEYS: dict, TG: dict) -> dict:
    EV = {}
    R = reg.records

    def enc_for(ctx: str, pick: str, families=None) -> str:
        cands = [v for k, v in ENC.items() if isinstance(k, tuple) and k[0] != "boss" and ctx in R[v]["tags"]
                 and (families is None or k[0] in families)]
        cands.sort(key=lambda r: (RANK.index(R[r]["difficulty"]), r))
        return cands[0] if pick == "easy" else cands[len(cands) // 2] if pick == "mid" else cands[-1]

    eff = lambda key, t="party": {"op": "apply_effect", "effect": E[key], "target": t}  # noqa: E731
    flag = lambda f: {"op": "set_flag", "flag": f}  # noqa: E731
    tierk = lambda t: ("weak", "weak", "std", "strong")[t]  # noqa: E731

    def ev(cat, var, name, ops, desc, ctxs, *, scope="local", repeatable=False, status="supported", reason="", tpl=None):
        extra = {}
        sv = SAVES.get(tpl or var) if cat == "negative" else None
        if sv:
            extra["save"] = {"stat": sv[0], "difficulty": sv[1]}
            desc += f" Спасбросок каждого задетого героя: {SAVE_RU[sv[0]]} ({DIFF_RU[sv[1]]}) — успех избавляет его от вреда."
        EV[(cat, var)] = reg.add("event", cat, var, name, archetype=f"{cat}.{tpl or var}", category=cat, scope=scope, ops=ops, repeatable=repeatable,
                                 contexts=ctxs, impact=impact(ops, R), description=desc, tags=[cat] + ctxs, status=status,
                                 reason=reason, **extra)

    def each(cat, tpl, base, ctxs, fn, desc_fn, **kw):
        for c in ctxs:
            loc, t = CTX[c]
            ops = fn(c, t)
            ev(cat, f"{tpl}_{c}", f"{base} {loc}", ops, desc_fn(c, t), [c], tpl=tpl, **kw)

    # ------------------------------------------------------------ positive
    P = "positive"
    each(P, "spring", "Целебный родник", ["forest", "ruins", "dungeon", "village"],
         lambda c, t: [{"op": "heal", "amount": t + 1, "target": "party"}], lambda c, t: f"Вся партия восстанавливает {t + 1} ОЗ.", repeatable=True)
    each(P, "cache", "Забытый тайник", list(CTX), lambda c, t: [{"op": "give_item", "group": FG["supplies"], "count": t}],
         lambda c, t: f"Находка: припасы ×{t}.")
    each(P, "treasure", "Клад", ["dungeon", "crypt", "ruins"],
         lambda c, t: [{"op": "give_item", "group": FG["treasure"], "count": 1 if t < 3 else 2}],
         lambda c, t: f"Находка: сокровища ×{1 if t < 3 else 2}.")
    each(P, "second_wind", "Попутный ветер", ["road", "forest", "village"], lambda c, t: [eff(("haste", "weak"))],
         lambda c, t: "Партия получает «Лёгкий шаг» (движение +1, 3 х).", repeatable=True)
    each(P, "blessing", "Тихое благословение", ["village", "crypt", "ruins"], lambda c, t: [eff(("fortune", "weak"))],
         lambda c, t: "Партия получает «Попутный ветер» (удача +1, 3 х).")
    each(P, "inspiration", "Боевой задор", ["road", "dungeon", "ruins"], lambda c, t: [eff(("might", "weak"))],
         lambda c, t: "Партия получает «Прилив сил» (урон +1, 3 х).")
    each(P, "starlight", "Ясные звёзды", ["forest", "road", "ruins"], lambda c, t: [eff(("keen", "weak"))],
         lambda c, t: "Партия получает «Острый глаз» (восприятие +1, 3 х).")
    each(P, "fresh_air", "Свежий воздух", ["dungeon", "crypt", "forest"], lambda c, t: [eff(("cleanse", "purify"))],
         lambda c, t: "С партии снимаются яд, кровотечение, горение и недуг.", repeatable=True)
    each(P, "hearth", "Тёплый очаг", ["village", "road"], lambda c, t: [eff(("regen", "weak"))],
         lambda c, t: "Партия получает «Тёплое восстановление» (1 ОЗ в начале хода, 3 х).")
    each(P, "camp", "Брошенный лагерь", ["forest", "road", "dungeon"],
         lambda c, t: [{"op": "give_item", "group": FG["alchemist"]}, {"op": "heal", "amount": 1, "target": "party"}],
         lambda c, t: "Находка: снадобье с полки алхимика; партия восстанавливает 1 ОЗ.")
    each(P, "tinker", "Щедрый лудильщик", ["road", "village"], lambda c, t: [{"op": "give_item", "group": FG["tools"]}],
         lambda c, t: "Подарок: инструмент из группы инструментов.")
    each(P, "good_omen", "Добрый знак", ["crypt", "dungeon", "village"], lambda c, t: [eff(("guarded", "weak"))],
         lambda c, t: "Партия получает «Осторожность» (защита +1, 3 х).")
    key_for = {"dungeon": "iron", "crypt": "bone", "village": "rusty"}
    each(P, "lost_key", "Обронённый ключ", ["dungeon", "crypt", "village"], lambda c, t: [{"op": "give_item", "item": KEYS[key_for[c]]}],
         lambda c, t: f"Находка: {R[KEYS[key_for[c]]]['name']}.")
    each(P, "herbs", "Заросли целебных трав", ["forest", "village", "ruins"], lambda c, t: [{"op": "give_item", "group": FG["herbs"], "count": 2}],
         lambda c, t: "Находка: травы ×2.")
    each(P, "scroll", "Уцелевший свиток", ["ruins", "crypt", "dungeon"], lambda c, t: [{"op": "give_item", "group": FG["library"]}],
         lambda c, t: "Находка: что-то с книжных полок (документ, свиток или инструмент чтения).")
    each(P, "meal", "Сытный обед", ["village", "road"],
         lambda c, t: [{"op": "heal", "amount": 2, "target": "party"}, {"op": "remove_effect", "canonical": "weakness", "target": "party"}],
         lambda c, t: "Партия восстанавливает 2 ОЗ, слабость снимается.")
    ev(P, "healer_road", "Странствующий лекарь на тракте",
       [{"op": "heal", "amount": 3, "target": "party"}, eff(("cleanse", "bandage"))], "Партия восстанавливает 3 ОЗ, кровотечение снимается.", ["road"])

    # ------------------------------------------------------------ negative
    N = "negative"
    each(N, "rockfall", "Камнепад", ["dungeon", "ruins", "crypt"], lambda c, t: [{"op": "damage", "amount": t + 1, "target": "any_character"}],
         lambda c, t: f"Один герой получает {t + 1} урона.", repeatable=True)
    each(N, "gas", "Ядовитые испарения", ["dungeon", "crypt", "ruins"], lambda c, t: [eff(("poison", tierk(t)))],
         lambda c, t: f"Партия получает «{R[E[('poison', tierk(t))]]['name']}».")
    each(N, "ambush", "Внезапное нападение", list(CTX), lambda c, t: [{"op": "spawn_encounter", "encounter": enc_for(c, "easy")}],
         lambda c, t: f"Появляется встреча «{R[enc_for(c, 'easy')]['name']}».")
    each(N, "draft", "Ледяной сквозняк", ["dungeon", "crypt", "forest"], lambda c, t: [eff(("slow", "weak" if t < 3 else "std"))],
         lambda c, t: "Партия замедлена.", repeatable=True)
    each(N, "bad_omen", "Дурное предзнаменование", ["crypt", "ruins", "village"], lambda c, t: [eff(("curse", "weak" if t < 3 else "std"))],
         lambda c, t: "Партия проклята (удача снижена).")
    each(N, "tripwire", "Натянутая бечёвка", ["dungeon", "forest", "ruins"],
         lambda c, t: [{"op": "damage", "amount": 1, "target": "any_character"}, {"op": "end_turn"}],
         lambda c, t: "Герой падает: 1 урона, текущий ход заканчивается.")
    each(N, "swarm", "Рой мошкары", ["forest", "village", "road"], lambda c, t: [eff(("blind", "weak"))],
         lambda c, t: "Партия получает «Пыль в глазах» (восприятие −2, 1 х).", repeatable=True)
    each(N, "fatigue", "Изнурительный переход", ["road", "forest", "dungeon"], lambda c, t: [eff(("weakness", "weak"))],
         lambda c, t: "Партия получает «Усталость» (урон −1).")
    each(N, "miasma", "Гнилостные миазмы", ["crypt", "village", "dungeon"], lambda c, t: [eff(("sickness", "weak" if t < 3 else "std"))],
         lambda c, t: "Партия получает недуг.")
    each(N, "collapse", "Обрушение", ["dungeon", "ruins"],
         lambda c, t: [{"op": "damage", "amount": t, "target": "any_character"}, eff(("root", "weak"), "any_character")],
         lambda c, t: f"Один герой получает {t} урона и придавлен (обездвижен 1 х).")
    each(N, "beasts", "Голодные звери", ["forest", "road", "village"], lambda c, t: [{"op": "spawn_encounter", "encounter": enc_for(c, "hard", ["beast"])}],
         lambda c, t: f"Появляется встреча «{R[enc_for(c, 'hard', ['beast'])]['name']}».")
    each(N, "storm", "Гроза", ["road", "forest"], lambda c, t: [eff(("daze", "weak"))], lambda c, t: "Партия получает «Рассеянность».", repeatable=True)
    each(N, "wail", "Потусторонний вой", ["crypt", "ruins"], lambda c, t: [eff(("weakness", "std"))], lambda c, t: "Партия получает «Слабость» (урон −2).")
    each(N, "thorns", "Колючий подлесок", ["forest", "road"], lambda c, t: [eff(("bleed", "weak"), "any_character")],
         lambda c, t: "Один герой получает «Царапину» (кровотечение).", repeatable=True)
    each(N, "quicksand", "Зыбкая почва", ["forest", "ruins"], lambda c, t: [eff(("root", "std"), "any_character")],
         lambda c, t: "Один герой увяз: обездвижен 2 х.")
    each(N, "flare", "Вспышка пламени", ["dungeon", "village"], lambda c, t: [eff(("burn", "weak" if t < 3 else "std"), "any_character")],
         lambda c, t: "Один герой загорается.")
    each(N, "darkness", "Внезапная тьма", ["dungeon", "crypt"], lambda c, t: [eff(("blind", "std")), {"op": "end_turn"}],
         lambda c, t: "Партия ослеплена, текущий ход заканчивается.")
    each(N, "false_alarm", "Ложная тревога", ["village", "road"], lambda c, t: [eff(("exposed", "weak"))],
         lambda c, t: "Партия получает «Открытая стойка» (защита −1).")
    ev(N, "spores_forest", "Ядовитые споры в лесу", [eff(("poison", "weak"), "party")], "Все в области получают «Лёгкое отравление».", ["forest"])

    # ------------------------------------------------------------ neutral (always do something: flag, quest, trade-off)
    U = "neutral"
    each(U, "tracks", "Странные следы", ["forest", "road", "dungeon", "village"], lambda c, t: [flag("clue.tracks")],
         lambda c, t: "Партия замечает следы: флаг clue.tracks (открывает варианты в заданиях и разговорах).")
    stranger_q = {"road": "quest.defeat.bandit", "village": "quest.collect.herbs", "forest": "quest.collect.pelts"}
    each(U, "stranger", "Таинственный незнакомец", ["road", "village", "forest"], lambda c, t: [{"op": "start_quest", "quest": stranger_q[c]}],
         lambda c, t: "Незнакомец предлагает необязательное задание.")
    each(U, "shrine", "Старое капище", ["crypt", "ruins", "forest"],
         lambda c, t: [{"op": "heal", "amount": 3, "target": "any_character"}, eff(("curse", "weak"), "any_character")],
         lambda c, t: "Обмен: герой восстанавливает 3 ОЗ, но получает «Дурной знак».")
    each(U, "berries", "Кислые ягоды", ["forest", "road"],
         lambda c, t: [{"op": "heal", "amount": 2, "target": "any_character"}, eff(("sickness", "weak"), "any_character")],
         lambda c, t: "Обмен: герой восстанавливает 2 ОЗ, но получает «Тошноту».")
    each(U, "fog", "Густой туман", ["forest", "road", "village"], lambda c, t: [eff(("blind", "weak")), eff(("guarded", "weak"), "any_character"), flag("weather.fog")],
         lambda c, t: "Обмен: партия хуже видит (ослепление), но один герой укрывается в тумане (осторожность, защита +1); флаг weather.fog.")
    each(U, "rest", "Короткий привал", ["road", "village", "forest"],
         lambda c, t: [{"op": "heal", "amount": 2, "target": "party"}, {"op": "end_turn"}],
         lambda c, t: "Обмен: партия восстанавливает 2 ОЗ, текущий ход заканчивается.")
    each(U, "letter", "Обронённое письмо", ["road", "village", "ruins"],
         lambda c, t: [{"op": "give_item", "item": IT[("document", "letter")]}, flag("rumor.cache")],
         lambda c, t: "Находка: Запечатанное письмо; флаг rumor.cache (слух о тайнике).")
    each(U, "passage", "Проблеск тайного хода", ["dungeon", "crypt", "ruins"], lambda c, t: [{"op": "reveal_area", "area": "secret"}],
         lambda c, t: "Открывается область карты «secret».", status="research_candidate",
         reason="reveal_area требует области «secret» на карте сцены; сопоставление контекста и областей ещё не реализовано")
    each(U, "adrenaline", "Всплеск адреналина", ["dungeon", "road", "ruins"],
         lambda c, t: [eff(("might", "weak"), "any_character"), eff(("exposed", "weak"), "any_character")],
         lambda c, t: "Обмен: герой получает «Прилив сил», но и «Открытую стойку».")
    each(U, "rain", "Проливной дождь", ["forest", "road", "village"], lambda c, t: [eff(("cleanse", "douse")), eff(("slow", "weak"))],
         lambda c, t: "Обмен: огонь на партии гаснет, но все промокли (скованность).", repeatable=True)
    each(U, "dice", "Игра в кости с незнакомцем", ["village", "road"],
         lambda c, t: [{"op": "give_item", "item": IT[("valuable", "coins")]}, eff(("curse", "weak"), "any_character")],
         lambda c, t: "Обмен: выигрыш — Горсть монет, но удача отвернулась («Дурной знак»).")
    each(U, "heavy_find", "Тяжёлая находка", ["dungeon", "ruins"],
         lambda c, t: [{"op": "give_item", "item": IT[("material", "iron_ingot")]}, eff(("slow", "weak"), "any_character")],
         lambda c, t: "Обмен: Железный слиток, но нести тяжело (скованность).")
    ev(U, "rumor_village", "Базарные сплетни в деревне", [flag("rumor.cache")], "Флаг rumor.cache: слух о тайнике.", ["village"])
    each(U, "cold_night", "Холодная ночёвка", ["forest", "road"],
         lambda c, t: [{"op": "heal", "amount": 1, "target": "party"}, eff(("slow", "weak"))],
         lambda c, t: "Обмен: партия восстанавливает 1 ОЗ, но скована холодом.")
    each(U, "pool", "Зеркальное озерцо", ["forest", "ruins"], lambda c, t: [flag("lore.pool"), eff(("daze", "weak"), "any_character")],
         lambda c, t: "Видение в воде: флаг lore.pool, но герой рассеян.")
    each(U, "map_scrap", "Обрывок карты", ["ruins", "dungeon"],
         lambda c, t: [{"op": "give_item", "item": IT[("document", "map")]}, flag("rumor.cache")],
         lambda c, t: "Находка: Старая карта округи; флаг rumor.cache.")
    each(U, "bones", "Кости павших", ["crypt", "dungeon"],
         lambda c, t: [{"op": "give_item", "group": FG["trophies"]}, eff(("curse", "weak"), "any_character")],
         lambda c, t: "Обмен: трофей из костей, но потревоживший получает «Дурной знак».")
    each(U, "warning", "Предостерегающая надпись", ["dungeon", "crypt", "ruins"], lambda c, t: [flag("clue.warning")],
         lambda c, t: "Флаг clue.warning: открывает осторожные варианты в разговорах.")
    each(U, "peddler", "Бродячий торговец", ["road", "village"], lambda c, t: [{"op": "give_item", "group": RG["small"]}, {"op": "end_turn"}],
         lambda c, t: "Обмен: малая награда, но разговор занимает ход.")
    each(U, "draft_fire", "Порыв ветра", ["dungeon", "crypt"], lambda c, t: [eff(("cleanse", "douse")), eff(("slow", "weak"))],
         lambda c, t: "Обмен: огонь на партии гаснет, но ветер сковывает движения.")

    # ------------------------------------------------------------ story
    S = "story"
    ev(S, "omen", "Знамение", [flag("story.omen"), eff(("fortune", "weak"))], "Флаг story.omen; партия получает «Попутный ветер».", [], scope="any")
    ev(S, "herald", "Вестник с дурными вестями", [flag("story.herald"), {"op": "start_quest", "quest": "quest.quest.trust"}],
       "Флаг story.herald; начинается задание «Доверие деревни».", [], scope="any")
    ev(S, "relic", "Обретение реликвии", [{"op": "give_item", "item": KEYS["warden_seal"]}, flag("story.relic")],
       "Партия получает Печать хранителя склепа; флаг story.relic.", [], scope="any")
    each(S, "prophecy", "Пророчество", ["ruins", "crypt", "village"],
         lambda c, t: [flag("story.prophecy"), {"op": "start_quest", "quest": "quest.interact.obelisk"}],
         lambda c, t: "Флаг story.prophecy; начинается задание «Тайна обелиска предков».")
    help_q = {"village": "quest.defeat.goblin", "road": "quest.defeat.bandit", "forest": "quest.defeat.beast", "dungeon": "quest.defeat.skeleton"}
    each(S, "help", "Крик о помощи", ["village", "road", "forest", "dungeon"],
         lambda c, t: [flag("story.help_" + c), {"op": "start_quest", "quest": help_q[c]}],
         lambda c, t: "Флаг сюжета и начинается задание на защиту.")
    each(S, "showdown", "Предводитель врагов", list(CTX), lambda c, t: [flag("story.showdown"), {"op": "spawn_encounter", "encounter": enc_for(c, "hard")}],
         lambda c, t: f"Флаг story.showdown; появляется встреча «{R[enc_for(c, 'hard')]['name']}».")
    each(S, "ally", "Неожиданный союзник", ["road", "forest", "village"],
         lambda c, t: [{"op": "heal", "amount": 3, "target": "party"}, flag("story.ally")],
         lambda c, t: "Союзник перевязывает раны: партия +3 ОЗ; флаг story.ally.")
    each(S, "betrayal", "Предательство проводника", ["road", "forest", "dungeon"],
         lambda c, t: [flag("story.betrayal"), {"op": "spawn_encounter", "encounter": enc_for(c, "mid")}],
         lambda c, t: f"Флаг story.betrayal; появляется встреча «{R[enc_for(c, 'mid')]['name']}».")
    each(S, "vision", "Видение прошлого", ["crypt", "ruins"], lambda c, t: [flag("story.vision"), eff(("keen", "std"))],
         lambda c, t: "Флаг story.vision; партия получает «Зоркость».")
    each(S, "treasure_map", "Карта сокровищ", ["dungeon", "ruins"],
         lambda c, t: [{"op": "give_item", "item": IT[("document", "map")]}, {"op": "start_quest", "quest": "quest.collect.ransom"}],
         lambda c, t: "Находка: Старая карта округи; начинается задание «Выкуп за пленника».")
    each(S, "knight", "Последние слова рыцаря", ["dungeon", "crypt", "road"],
         lambda c, t: [{"op": "give_item", "item": KEYS["iron"]}, flag("story.knight")],
         lambda c, t: "Умирающий рыцарь отдаёт Железный ключ; флаг story.knight.")
    each(S, "seal", "Печать слабеет", ["crypt", "ruins"],
         lambda c, t: [flag("story.seal"), {"op": "spawn_encounter", "encounter": enc_for(c, "mid", ["undead", "cultist", "skeleton"])}],
         lambda c, t: f"Флаг story.seal; появляется встреча «{R[enc_for(c, 'mid', ['undead', 'cultist', 'skeleton'])]['name']}».")
    each(S, "lost_child", "Пропавшая дочь", ["village", "forest"],
         lambda c, t: [flag("story.lost_child"), {"op": "start_quest", "quest": "quest.deliver.medallion"}],
         lambda c, t: "Флаг story.lost_child; начинается задание «Вернуть медальон матери».")
    each(S, "messenger", "Гонец с письмом", ["road", "village"],
         lambda c, t: [{"op": "give_item", "item": IT[("document", "letter")]}, {"op": "start_quest", "quest": "quest.deliver.letter"}],
         lambda c, t: "Партия получает письмо; начинается задание «Письмо для мельника».")
    each(S, "cursed_ground", "Осквернённая земля", ["crypt", "village", "ruins"],
         lambda c, t: [flag("story.cursed_ground"), {"op": "start_quest", "quest": "quest.defeat.undead"}],
         lambda c, t: "Флаг story.cursed_ground; начинается задание «Ночь мертвецов».")
    each(S, "bounty", "Награда за голову", ["village", "road"],
         lambda c, t: [{"op": "give_item", "item": IT[("document", "bounty")]}, {"op": "start_quest", "quest": "quest.defeat.captain"}],
         lambda c, t: "Объявление о награде; начинается задание «Голова атамана».")
    each(S, "ancient_door", "Зов древней двери", ["ruins", "dungeon"],
         lambda c, t: [flag("story.ancient_door"), {"op": "give_item", "item": KEYS["rune"]}],
         lambda c, t: "Флаг story.ancient_door; партия находит Рунный ключ.")
    each(S, "eclipse", "Затмение", ["ruins", "crypt"],
         lambda c, t: [flag("story.eclipse"), eff(("curse", "weak")), {"op": "start_quest", "quest": "quest.quest.crypt_path"}],
         lambda c, t: "Флаг story.eclipse; партия получает «Дурной знак»; начинается задание «Путь в склеп».")
    each(S, "alarm_bell", "Набат", ["village", "road"], lambda c, t: [flag("story.alarm"), {"op": "start_quest", "quest": "quest.defeat.orc"}],
         lambda c, t: "Флаг story.alarm; начинается задание «Орки у границы».")
    each(S, "old_friend", "Старый друг", ["village", "road"], lambda c, t: [{"op": "give_item", "group": RG["medium"]}, flag("story.old_friend")],
         lambda c, t: "Подарок старого друга (средняя награда); флаг story.old_friend.")
    each(S, "last_stand", "Последний рубеж", ["village", "ruins"],
         lambda c, t: [flag("story.last_stand"), eff(("guarded", "std")), {"op": "spawn_encounter", "encounter": enc_for(c, "mid")}],
         lambda c, t: f"Партия получает «Стойкость»; появляется встреча «{R[enc_for(c, 'mid')]['name']}».")

    # ------------------------------------------------------------ pools
    pools = {}
    for cat, ru in (("positive", "положительные"), ("negative", "отрицательные"), ("neutral", "нейтральные"), ("story", "сюжетные")):
        pools[cat] = reg.add("group", "events", cat, f"События: {ru} (все)", origin="builtin", purpose="event_pool",
                             query={"kinds": ["event"], "tags_all": [cat], "setting": "fantasy"},
                             description="Запрос к каталогу: только поддержанные события категории в сеттинге fantasy.")
        for c, (loc, _t) in CTX.items():
            members = sorted(v for k, v in EV.items() if k[0] == cat and c in R[v]["contexts"])
            if members:
                pools[(cat, c)] = reg.add("group", "events", f"{cat}_{c}", f"События: {ru} {loc}", origin="builtin",
                                          purpose="event_pool", members=members,
                                          description=f"Пул событий для сцены ({loc}); порядок перемешивается при подготовке.")
    EV["_groups"] = pools
    return EV
