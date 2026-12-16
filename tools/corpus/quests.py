"""Quests and secret motives covering every objective type (+ quest_target groups)."""

from __future__ import annotations

from .core import Registry

REAL_WORLD = [
    ("toast", "Тост за отряд", "Произнесите вслух короткий тост за свою партию (одна-две фразы). Можно отказаться без штрафа."),
    ("riddle", "Загадка у костра", "Загадайте остальным игрокам любую загадку. Если её отгадают за минуту — испытание выполнено. Можно отказаться без штрафа."),
    ("song", "Песня таверны", "Напойте или продекламируйте пару строк любой песни или стихотворения. Можно заменить пересказом своими словами."),
    ("compliment", "Комплимент сопернику", "Придумайте вежливый и добрый комплимент последнему противнику своего героя. Можно отказаться без штрафа."),
    ("tale", "Байка странника", "Расскажите за полминуты короткую выдуманную историю из прошлого своего героя. Можно отказаться без штрафа."),
    ("tongue", "Скороговорка", "Произнесите любую скороговорку без запинки, до трёх попыток. Можно выбрать другую по желанию."),
    ("mime", "Пантомима", "Без слов, сидя за столом, покажите действие своего героя; остальные угадывают. Можно отказаться без штрафа."),
    ("rhyme", "Рифма мастера", "Придумайте рифму к слову «дракон» и прочтите строчку с ней. Можно отказаться без штрафа."),
]


def build(reg: Registry, E: dict, EN: dict, IT: dict, CN: dict, WO: dict, DL: dict, EV: dict, RG: dict, FG: dict) -> dict:
    Q = {}

    def give(size):
        return [{"op": "give_item", "group": RG[size]}]

    def q(typ, var, name, objective, rewards, desc, *, activation="trigger", secret=False, optional=True, status="supported", reason=""):
        objective = {"type": typ, **objective}
        Q[(typ, var)] = reg.add("quest", typ, var, name, objective=objective, rewards=rewards, activation=activation, secret=secret,
                                optional=optional, description=desc, status=status, reason=reason, tags=["secret"] if secret else [])
        return Q[(typ, var)]

    # quest_target groups
    QT = {}
    for st, ru in (("goblin", "гоблины"), ("skeleton", "скелеты"), ("orc", "орки"), ("undead", "нежить"), ("beast", "звери"),
                   ("bandit", "разбойники"), ("cultist", "культисты"), ("mage", "маги-отступники"), ("elemental", "элементали"),
                   ("slime", "слизни")):
        members = sorted(v for k, v in EN.items() if k[0] == st and isinstance(k, tuple))
        QT[st] = reg.add("group", "target", st, f"Цели: {ru}", origin="builtin", purpose="quest_target", members=members,
                         description="Победа над любым членом группы засчитывается в задание.")
    for key, ru, members in (
        ("valuables", "ценности", [v for k, v in IT.items() if k[0] == "valuable"]),
        ("materials", "материалы", [v for k, v in IT.items() if k[0] == "material"]),
        ("documents", "документы", [v for k, v in IT.items() if k[0] == "document"]),
        ("household", "домашние вещи", [v for k, v in IT.items() if k[0] == "household"]),
        ("herbs", "травы", [CN[("herb", "healing")], CN[("herb", "mushroom")], CN[("cleanser", "tea")]]),
    ):
        QT[key] = reg.add("group", "target", key, f"Цели: {ru}", origin="builtin", purpose="quest_target", members=sorted(members),
                          description="Любой предмет группы засчитывается в задание на сбор.")

    nm = lambda rid: reg.records[rid]["name"]  # noqa: E731

    # collect: concrete trophies
    for var, item, n, name, size in (
        ("pelts", ("trophy", "wolf_pelt"), 3, "Шкуры для скорняка", "medium"),
        ("tusks", ("trophy", "orc_tusk"), 2, "Клыки орков для знахаря", "medium"),
        ("charms", ("trophy", "goblin_charm"), 3, "Гоблинские обереги", "small"),
        ("ectoplasm", ("trophy", "ectoplasm"), 2, "Эктоплазма для алхимика", "medium"),
        ("silk", ("trophy", "spider_silk"), 2, "Паучий шёлк для ткачихи", "small"),
        ("mask", ("trophy", "cult_mask"), 1, "Улика против культа", "medium"),
        ("ember", ("trophy", "ember_core"), 1, "Тлеющее ядро для кузнеца", "medium"),
        ("claw", ("trophy", "bear_claw"), 1, "Медвежий коготь на счастье", "small"),
        ("gel", ("trophy", "slime_gel"), 2, "Слизь для опытов", "small"),
        ("badges", ("trophy", "bandit_badge"), 2, "Разбойничьи бляхи для стражи", "medium"),
    ):
        q("collect", var, name, {"target": IT[item], "count": n}, give(size),
          f"Собрать: {nm(IT[item])} ×{n}. Награда — из группы «{nm(RG[size])}».")
    for var, grp, n, name, size in (
        ("ransom", "valuables", 3, "Выкуп за пленника", "large"),
        ("materials", "materials", 3, "Материалы для мастера", "medium"),
        ("papers", "documents", 2, "Бумаги для архивариуса", "small"),
        ("lost_things", "household", 2, "Потерянные вещи деревни", "small"),
        ("herbs", "herbs", 3, "Травы для лекаря", "medium"),
    ):
        q("collect", var, name, {"group": QT[grp], "count": n}, give(size), f"Собрать любые предметы группы «{nm(QT[grp])}» ×{n}.")

    # deliver
    for var, ref, name, size in (
        ("letter", IT[("document", "letter")], "Письмо для мельника", "small"),
        ("parcel", IT[("document", "parcel")], "Посылка в соседнюю деревню", "small"),
        ("recipe", IT[("document", "recipe")], "Рецепт для трактирщицы", "small"),
        ("decree", IT[("document", "decree")], "Указ старосты на заставу", "medium"),
        ("ledger", IT[("document", "ledger")], "Счётная книга купца", "medium"),
        ("bounty", IT[("document", "bounty")], "Объявление для стражи", "small"),
        ("medallion", WO[("story", "medallion")], "Вернуть медальон матери", "large"),
        ("ballad", IT[("document", "song")], "Баллада для барда", "small"),
        ("map", IT[("document", "map")], "Карта для следопыта", "medium"),
        ("receipt", IT[("document", "receipt")], "Расписка для ростовщика", "small"),
    ):
        q("deliver", var, name, {"target": ref}, give(size), f"Доставить: {nm(ref)} адресату задания.")

    # use_item
    for var, ref, name, size in (
        ("antidote", CN[("cleanser", "antidote")], "Испытать противоядие", "small"),
        ("fire_flask", CN[("throwable", "fire_flask")], "Проверить огненную склянку", "small"),
        ("lightning", CN[("scroll", "lightning")], "Прочесть свиток молнии", "medium"),
        ("holy_water", CN[("throwable", "holy_water")], "Окропить святой водой", "small"),
        ("bandage", CN[("cleanser", "bandage")], "Перевязать раненого", "small"),
        ("mushroom", CN[("herb", "mushroom")], "Отведать сомнительный гриб", "medium"),
        ("might", CN[("elixir", "might_std")], "Испытание эликсира мощи", "medium"),
        ("tea", CN[("cleanser", "tea")], "Согреться в стужу", "small"),
    ):
        q("use_item", var, name, {"target": ref}, give(size), f"Использовать: {nm(ref)}.")

    # defeat
    for st, n, name, size in (
        ("goblin", 4, "Гоблинская напасть", "medium"), ("skeleton", 4, "Упокоить кости", "medium"), ("orc", 3, "Орки у границы", "medium"),
        ("undead", 4, "Ночь мертвецов", "large"), ("beast", 3, "Опасные звери", "small"), ("bandit", 3, "Очистить тракт", "medium"),
        ("cultist", 3, "Разогнать культ", "medium"), ("mage", 2, "Отступники вне закона", "large"), ("elemental", 2, "Унять стихию", "medium"),
        ("slime", 3, "Слизь в погребе", "small"),
    ):
        q("defeat", st, name, {"group": QT[st], "count": n}, give(size), f"Победить врагов группы «{nm(QT[st])}» ×{n}.")
    for var, ref, name in (
        ("captain", EN[("bandit", "captain")], "Голова атамана"), ("alpha", EN[("beast", "alpha")], "Конец вожака стаи"),
        ("knight", EN[("skeleton", "knight")], "Павший рыцарь"), ("pyromancer", EN[("mage", "pyromancer")], "Укротить огненного мага"),
        ("wight", EN[("undead", "wight")], "Упокоить умертвие"),
    ):
        q("defeat", var, name, {"target": ref, "count": 1}, give("large"), f"Победить: {nm(ref)}.")

    # visit (area binding belongs to the campaign map regions)
    for var, area, name in (("shrine", "shrine", "Паломничество к святилищу"), ("mill", "old_mill", "Старая мельница"),
                            ("tower", "watchtower", "Дозорная башня"), ("cave", "cave", "Тёмная пещера"),
                            ("ruins", "ruins_center", "Сердце руин"), ("bridge", "bridge", "Каменный мост")):
        q("visit", var, name, {"area": area}, give("small"), f"Добраться до области «{area}» на карте.",
          status="research_candidate",
          reason=f"цель «visit» требует области карты с id «{area}»; универсальная привязка области к шаблону ещё не определена")

    # interact
    for var, ref, name, size in (
        ("altar_light", WO[("story", "altar_light")], "Зажечь алтарь света", "medium"),
        ("statue", WO[("story", "statue")], "Прочесть надпись на статуе", "small"),
        ("obelisk", WO[("story", "obelisk")], "Тайна обелиска предков", "large"),
        ("lever", WO[("mechanism", "lever_red")], "Красный рычаг", "small"),
        ("winch", WO[("mechanism", "winch")], "Опустить подъёмный мост", "small"),
        ("well", WO[("env", "well")], "Чистая вода колодца", "small"),
        ("fountain", WO[("env", "fountain")], "Умыться у фонтана", "small"),
        ("campfire", WO[("env", "campfire")], "Привал у костра", "small"),
        ("tome", WO[("story", "tome")], "Прочесть древний фолиант", "medium"),
        ("crystal", WO[("story", "crystal")], "Разбудить кристалл", "medium"),
        ("memorial", WO[("story", "memorial")], "Почтить павших", "small"),
        ("grave", WO[("story", "hero_grave")], "Потревожить могилу героя", "medium"),
    ):
        q("interact", var, name, {"target": ref}, give(size), f"Взаимодействовать: {nm(ref)}.")

    # dialogue
    for var, did, name in (
        ("gate", DL[("guard", "gate")], "Пройти через ворота"), ("rumors", DL[("traveler", "rumors")], "Выслушать путника"),
        ("elder", DL[("villager", "elder")], "Совет старосты"), ("sage", DL[("sage", "stars")], "Беседа о звёздах"),
        ("smith", DL[("villager", "smith")], "Разговор с кузнецом"), ("patrol", DL[("guard", "patrol")], "Сведения ночного дозора"),
        ("pilgrim", DL[("traveler", "pilgrim")], "Исповедь паломника"), ("riddle", DL[("sage", "riddle")], "Загадка мудреца"),
    ):
        q("dialogue", var, name, {"target": did}, give("small"), f"Завершить разговор: {nm(did)}.")

    # event
    for var, eid, name in (
        ("spring", EV[("positive", "spring_forest")], "Найти целебный родник"), ("omen", EV[("story", "omen")], "Дождаться знамения"),
        ("tracks", EV[("neutral", "tracks_forest")], "Найти странные следы"), ("herald", EV[("story", "herald")], "Встретить вестника"),
        ("stranger", EV[("neutral", "stranger_road")], "Таинственный незнакомец"), ("relic", EV[("story", "relic")], "В ожидании реликвии"),
    ):
        q("event", var, name, {"target": eid}, give("small"), f"Задание выполняется, когда происходит событие «{nm(eid)}».")

    # flag
    for var, flag, name in (
        ("bridge", "mech.bridge", "Мост через ров"), ("drain", "mech.drain", "Осушить зал"), ("tome", "lore.tome", "Знание фолианта"),
        ("crystal", "story.crystal_woke", "Голос кристалла"), ("tracks", "clue.tracks", "По следу"),
        ("cache", "rumor.cache", "Слух о тайнике"), ("obelisk", "lore.obelisk", "Знание предков"), ("plate", "mech.plate", "Тайная плита"),
    ):
        q("flag", var, name, {"flag": flag}, give("small"), f"Выполняется, когда установлен флаг {flag}.")

    # quest chains
    for var, prev, name in (
        ("trust", ("defeat", "bandit"), "Доверие деревни"), ("crypt_path", ("interact", "altar_light"), "Путь в склеп"),
        ("hunter", ("defeat", "beast"), "Признание охотников"), ("scholar", ("interact", "tome"), "Ученик архивариуса"),
        ("goblin_peace", ("defeat", "goblin"), "Мир на границе"), ("smith_friend", ("collect", "ember"), "Дружба кузнеца"),
    ):
        q("quest", var, name, {"target": Q[prev]}, give("medium"), f"Выполнить задание «{nm(Q[prev])}».")

    # real-world challenges: safe and voluntary, judged by other players
    for var, name, instr in REAL_WORLD:
        q("real_world", var, name, {"instruction": instr}, give("small") + [{"op": "apply_effect", "effect": E[("fortune", "weak")], "target": "self"}],
          f"Испытание за столом: {instr} Оценивают другие участники (или мастер); при успехе — малая награда и «Попутный ветер».")

    # secret motives
    for typ, var, name, obj, rewards, desc in (
        ("collect", "greed", "Тайная жадность", {"group": QT["valuables"], "count": 4}, give("large"), "Личная цель: собрать 4 ценности."),
        ("defeat", "revenge", "Личная месть", {"target": EN[("bandit", "captain")]}, give("medium"), "Личная цель: одолеть атамана разбойников."),
        ("deliver", "old_debt", "Старый долг", {"target": IT[("document", "receipt")]}, give("small"), "Личная цель: вернуть долговую расписку."),
        ("flag", "forbidden", "Запретное знание", {"flag": "lore.obelisk"}, give("medium"), "Личная цель: разгадать обелиск предков."),
        ("interact", "rite", "Тайный обряд", {"target": WO[("story", "shrine_luck")]}, give("small"), "Личная цель: совершить подношение в святилище удачи."),
        ("collect", "relic_hunt", "Охота за янтарём", {"target": IT[("valuable", "amber")]}, give("medium"), "Личная цель: найти кусок янтаря."),
        ("collect", "clan_trophy", "Трофей для клана", {"target": IT[("trophy", "orc_tusk")], "count": 3}, give("medium"), "Личная цель: 3 клыка орков."),
        ("quest", "patron", "Скрытый покровитель", {"target": Q[("interact", "obelisk")]}, give("large"), "Личная цель: выполнить «Тайна обелиска предков»."),
        ("use_item", "exam", "Тайный экзамен", {"target": CN[("scroll", "lightning")]}, give("medium"), "Личная цель: применить свиток молнии."),
        ("dialogue", "spy", "Глаза и уши", {"target": DL[("guard", "patrol")]}, give("small"), "Личная цель: выведать у дозорного о патрулях."),
        ("defeat", "purge", "Очищение огнём", {"group": QT["undead"], "count": 3}, give("medium"), "Личная цель: упокоить троих мертвецов."),
        ("event", "prophecy", "Исполнить пророчество", {"target": EV[("story", "omen")]}, give("medium"), "Личная цель: дождаться знамения."),
    ):
        q(typ, f"secret_{var}", name, obj, rewards, desc + " Видна только этому герою.", secret=True, activation="initial")
    Q["_groups"] = QT
    return Q
