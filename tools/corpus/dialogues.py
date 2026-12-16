"""Dialogues: universal pools (guards, travelers, villagers, sages) + campaign-bound story dialogues.

Each dialogue: greeting -> ask (information + flag) / risky option with a check (success ops,
fail ops) / optional condition-gated option (flag or item group) / leave."""

from __future__ import annotations

from .core import Registry

ROLE_RU = {"guard": "Стражник", "traveler": "Путник", "villager": "Селянин", "sage": "Мудрец", "story": "Сюжет"}
STAT_RU = {"strength": "сила", "dexterity": "ловкость", "intellect": "интеллект", "endurance": "выносливость", "perception": "восприятие",
           "luck": "удача"}
DIFF_RU = {"trivial": "пустяковая", "easy": "лёгкая", "normal": "обычная", "hard": "сложная", "very_hard": "очень сложная", "heroic": "героическая"}


def build(reg: Registry, E: dict, RG: dict, FG: dict, TG: dict, OG: dict, IT: dict, CN: dict) -> dict:
    D = {}
    flag = lambda f: {"op": "set_flag", "flag": f}  # noqa: E731
    quest = lambda q: {"op": "start_quest", "quest": q}  # noqa: E731
    give = lambda g, n=1: {"op": "give_item", "group": g, **({"count": n} if n > 1 else {})}  # noqa: E731
    item = lambda i: {"op": "give_item", "item": i}  # noqa: E731
    buff = lambda c, t="weak", tg="self": {"op": "apply_effect", "effect": E[(c, t)], "target": tg}  # noqa: E731
    heal = lambda n, tg="self": {"op": "heal", "amount": n, "target": tg}  # noqa: E731
    dmg = lambda n: {"op": "damage", "amount": n, "target": "self"}  # noqa: E731

    # role, var, topic (name suffix), speaker, greeting, ask, info, info_ops, check, cond, universal
    # check = (stat, diff, option text, success ops, fail ops)   cond = (condition, option text, ops)
    ROWS = [
        ("guard", "gate", "у ворот", "Стражник у ворот", "Стой! Кто такие и по какому делу?", "Спросить, что слышно в округе",
         "Говорят, на тракте опять шалят разбойники. Без нужды за ворота не суйтесь.", [flag("rumor.bandits")],
         ("intellect", "normal", "Убедить пропустить без досмотра", [flag("gate.passed")], [flag("guard.suspicious")]),
         ({"has_item": "item.document.decree"}, "Показать указ старосты", [flag("gate.passed")]), True),
        ("guard", "patrol", "ночной дозор", "Дозорный", "Тише. Ночью тут всякое шастает.", "Расспросить о маршрутах патрулей",
         "Мы обходим северную стену в полночь. Южная — без присмотра, сам понимаешь.", [flag("intel.patrols")],
         ("luck", "normal", "Выпросить фонарь на ночь", [item("tool.light.lantern")], [flag("guard.annoyed")]),
         ({"flag": "clue.tracks"}, "Рассказать о странных следах", [flag("guard.warned"), give(RG["small"])]), True),
        ("guard", "curfew", "комендантский час", "Стражник с алебардой", "Комендантский час! По домам!", "Спросить, чего опасаются",
         "Мертвецы встают на старом кладбище. Пока не разберутся — никого не выпускаем.", [flag("rumor.undead")],
         ("intellect", "hard", "Сослаться на важное поручение", [flag("curfew.allowed")], [flag("guard.suspicious")]),
         None, True),
        ("guard", "prisoner", "о пленнике", "Тюремный стражник", "Тут не на что глазеть.", "Спросить, кого стерегут",
         "Сидит один разбойник, болтает про тайник атамана. Мы ему не верим.", [flag("rumor.cache")],
         ("luck", "hard", "Уговорить пустить к пленнику", [flag("prisoner.talked"), quest("quest.defeat.captain")], [flag("guard.suspicious")]),
         ({"has_item_in_group": OG["cell"]}, "Показать ключ от темницы", [flag("prisoner.freed")]), True),
        ("guard", "wanted", "розыск", "Сержант стражи", "Видели этого человека? За него назначена награда.", "Рассмотреть объявление",
         "Атаман по кличке Седой Ворон. Живым или мёртвым.", [item("item.document.bounty")], None,
         ({"flag": "story.showdown"}, "Доложить о стычке с предводителем", [give(RG["medium"])]), True),
        ("guard", "drunk", "подвыпивший стражник", "Подвыпивший стражник", "Эй, друг... ик... угостишь?", "Послушать его байки",
         "В подвале казармы есть потайная дверь. Только т-с-с!", [flag("rumor.secret_door")],
         ("endurance", "normal", "Выпить с ним на равных", [flag("drunk.friend"), give(FG["kitchen"])], [buff("sickness", "weak")]), None, True),
        ("guard", "tower", "дозорная башня", "Часовой на башне", "Сверху всё видно, путник.", "Спросить, что видно с башни",
         "На востоке дым над лесом — то ли костры, то ли гоблины.", [flag("intel.smoke")],
         ("perception", "normal", "Помочь разглядеть, что там", [flag("intel.goblin_camp"), quest("quest.defeat.goblin")], []), None, True),
        ("guard", "toll", "мостовая пошлина", "Сборщик пошлины", "Проход по мосту — по монете с ноги.", "Спросить, на что идут сборы",
         "На ремонт моста, разумеется. Ну и мне на пиво.", [],
         ("luck", "normal", "Сторговаться о бесплатном проходе", [flag("toll.free")], [flag("toll.angry")]),
         ({"has_item": "item.valuable.coins"}, "Заплатить горстью монет", [flag("toll.paid")]), True),
        ("guard", "armory", "оружейная", "Оружейник гарнизона", "Оружие казённое. Чего надо?", "Спросить о снаряжении",
         "Старые клинки списаны. Справишься со мной на руках — отдам один.", [],
         ("strength", "hard", "Побороться на руках", [give(FG["weapons"])], [dmg(1)]), None, True),
        ("guard", "recruit", "вербовщик", "Вербовщик", "Крепкие руки нужны гарнизону!", "Спросить об условиях службы",
         "Кормёжка, крыша и честь. А ещё — ночные дежурства.", [],
         ("strength", "normal", "Показать удаль", [buff("might", "weak")], [buff("weakness", "weak")]), None, True),
        ("guard", "lost_post", "заблудившийся патруль", "Молодой стражник", "Вы не видели мой отряд? Мы разошлись в лесу.", "Расспросить, где он их потерял",
         "У старой мельницы. Там выли волки.", [flag("rumor.wolves")],
         ("intellect", "easy", "Объяснить дорогу назад", [give(RG["small"])], []), None, True),
        ("guard", "veteran", "ветеран гарнизона", "Старый ветеран", "В мои годы гоблины были крупнее.", "Попросить совета",
         "Против скелетов бери дробящее. Против гулей — не давай себя схватить.", [flag("advice.undead")],
         ("intellect", "normal", "Попросить показать приём", [buff("guarded", "weak")], []), None, True),
        ("traveler", "rumors", "слухи с дороги", "Усталый путник", "Ох, дорога длинная... Присяду.", "Расспросить о новостях",
         "В руинах на холме видели огни. И кто-то копал в старом склепе.", [flag("rumor.ruins")],
         ("luck", "easy", "Попросить поделиться припасами", [give(FG["supplies"])], []),
         ({"flag": "rumor.cache"}, "Спросить о тайнике из слухов", [flag("cache.location")]), True),
        ("traveler", "pilgrim", "паломник", "Паломник", "Мир вам. Иду к святилищу света.", "Спросить о святилище",
         "Алтарь света даёт защиту тем, кто молится с чистым сердцем.", [flag("lore.altar")],
         ("intellect", "normal", "Попросить благословения", [buff("fortune", "weak")], []),
         ({"has_item_in_group": TG["holy"]}, "Показать священный символ", [heal(3)]), True),
        ("traveler", "merchant", "ограбленный купец", "Ограбленный купец", "Разбойники забрали всё! Всё!", "Расспросить о нападении",
         "Их было трое, один с арбалетом. Ушли на север, к лесу.", [flag("rumor.bandits")], None,
         ({"has_item": "item.document.ledger"}, "Вернуть счётную книгу", [give(RG["medium"]), flag("merchant.grateful")]), True),
        ("traveler", "minstrel", "менестрель", "Менестрель", "Песню за историю, друзья?", "Попросить спеть",
         "Он поёт о башне, где хозяин не спит веками.", [flag("lore.tower_song")],
         ("luck", "normal", "Подпеть в такт", [buff("might", "weak")], [buff("daze", "weak")]), None, True),
        ("traveler", "refugee", "беженка", "Беженка", "Наша деревня сожжена. Орки...", "Спросить, куда ушли орки",
         "К старой крепости в руинах. Их вождь носит рогатый шлем.", [flag("rumor.orcs")],
         ("intellect", "easy", "Утешить и дать совет", [flag("refugee.helped")], []),
         ({"has_item_in_group": FG["supplies"]}, "Поделиться припасами", [flag("refugee.fed"), give(RG["small"])]), True),
        ("traveler", "hunter", "охотник", "Охотник", "Тише, спугнёте дичь.", "Спросить о звере в лесу",
         "Медведь-шатун у ручья. Обходите малинник.", [flag("rumor.bear")],
         ("perception", "normal", "Помочь выследить зверя", [give(FG["trophies"])], []), None, True),
        ("traveler", "scholar", "странствующий учёный", "Странствующий учёный", "А, коллеги-исследователи?", "Спросить о его изысканиях",
         "Руны на обелисках — это календарь. Я почти уверен.", [flag("lore.runes")],
         ("intellect", "hard", "Поспорить о толковании рун", [item("tool.lore.lexicon")], [buff("daze", "weak")]), None, True),
        ("traveler", "courier", "гонец", "Гонец", "Некогда, некогда!", "Спросить, куда спешит",
         "Везу письмо в гарнизон: на юге видели нежить.", [flag("rumor.undead")],
         ("dexterity", "normal", "Подсмотреть адрес на письме", [flag("intel.courier")], [flag("courier.offended")]), None, True),
        ("traveler", "peddler", "бродячий сказочник", "Бродячий сказочник", "Хотите сказку? Даром!", "Послушать сказку",
         "Сказка о мимике, что прикинулся сундуком у самой двери сокровищницы.", [flag("lore.mimic")], None,
         ({"flag": "lore.tower_song"}, "Пересказать песню о башне", [give(RG["small"])]), True),
        ("traveler", "soldier", "старый солдат", "Старый солдат", "Отвоевал своё. Теперь иду домой.", "Расспросить о войне",
         "Орки бьют в барабан перед атакой. Убей барабанщика — и они дрогнут.", [flag("advice.orcs")],
         ("strength", "normal", "Помочь нести тяжёлый мешок", [give(RG["small"])], [buff("weakness", "weak")]), None, True),
        ("traveler", "monk", "странствующий монах", "Странствующий монах", "Тишина — лучший учитель.", "Спросить о медитации",
         "Ровное дыхание снимает оцепенение. Попробуй.", [],
         ("endurance", "normal", "Помедитировать вместе", [buff("cleanse", "release")], []), None, True),
        ("traveler", "gambler", "игрок", "Шулер", "Сыграем по маленькой?", "Спросить о правилах",
         "Кости честные. Почти.", [],
         ("luck", "hard", "Сыграть партию", [item("item.valuable.coins"), item("item.household.cards")], [buff("curse", "weak")]), None, True),
        ("traveler", "lost_child", "потерявшийся мальчик", "Мальчик", "Я потерялся... Мама у мельницы.", "Спросить, как его зовут",
         "Его зовут Тим, и он видел в лесу светящиеся глаза.", [flag("rumor.wolves")],
         ("intellect", "easy", "Успокоить и показать дорогу", [flag("child.helped"), give(RG["small"])], []), None, True),
        ("villager", "elder", "совет старосты", "Деревенский староста", "Добро пожаловать. Беда у нас.", "Спросить, что случилось",
         "Гоблины крадут скот, а на кладбище неспокойно. Нам нужны смельчаки.", [flag("village.troubles")],
         ("intellect", "normal", "Обсудить плату за помощь", [quest("quest.defeat.goblin"), give(RG["small"])], [quest("quest.defeat.goblin")]),
         ({"flag": "gate.passed"}, "Сказать, что стража вас пропустила", [item("item.document.decree")]), True),
        ("villager", "smith", "кузнец", "Кузнец", "Осторожно, горячо!", "Спросить о работе",
         "Без тлеющего ядра огненного духа хорошую сталь не закалишь.", [quest("quest.collect.ember")],
         ("strength", "normal", "Помочь у наковальни", [give(FG["tools"])], [dmg(1)]), None, True),
        ("villager", "innkeeper", "трактирщица", "Трактирщица", "Садитесь, похлёбка горячая!", "Спросить о постояльцах",
         "Наверху живёт учёный, всё бормочет про обелиски.", [flag("rumor.scholar")],
         ("luck", "easy", "Попросить добавки", [heal(2)], []),
         ({"has_item": "item.document.recipe"}, "Отдать рецепт пирога", [give(FG["kitchen"], 2)]), True),
        ("villager", "farmer", "фермер", "Фермер", "Опять урожай потоптали...", "Спросить, кто потоптал",
         "Вепри из леса. Злые, как черти.", [flag("rumor.boars")],
         ("strength", "easy", "Помочь починить изгородь", [give(FG["kitchen"])], []), None, True),
        ("villager", "herbalist", "травница", "Травница", "Ищете травы или совет?", "Спросить о целебных травах",
         "Целебная трава растёт у ручья, а грибы под елями — не все съедобны!", [flag("lore.herbs")],
         ("intellect", "normal", "Помочь разобрать сбор", [give(FG["herbs"])], [buff("sickness", "weak")]),
         ({"has_item_in_group": "group.target.herbs"}, "Принести ей травы", [give(RG["medium"])]), True),
        ("villager", "miller", "мельник", "Мельник", "Мука нынче дорогая.", "Спросить о новостях",
         "Жду письма от брата из города. Гонцы что-то не едут.", [quest("quest.deliver.letter")], None,
         ({"has_item": "item.document.letter"}, "Отдать письмо", [give(RG["small"]), flag("miller.letter")]), True),
        ("villager", "child", "любопытная девочка", "Любопытная девочка", "А вы правда герои?", "Спросить, что она знает",
         "В колодце кто-то шепчется по ночам!", [flag("rumor.well")],
         ("luck", "trivial", "Показать фокус", [item("item.household.doll")], []), None, True),
        ("villager", "widow", "вдова", "Вдова", "Мой муж ушёл в склеп и не вернулся.", "Расспросить о муже",
         "Он искал фамильный перстень. Взял с собой фонарь и лопату.", [flag("rumor.crypt")], None,
         ({"has_item": "item.valuable.ring"}, "Вернуть золотой перстень", [give(RG["medium"]), flag("widow.ring")]), True),
        ("villager", "fisherman", "рыбак", "Рыбак", "Не клюёт сегодня.", "Спросить об озере",
         "В озерце у руин вода как зеркало. Говорят, видения показывает.", [flag("lore.pool_rumor")],
         ("perception", "normal", "Помочь распутать сеть", [item("consumable.throwable.net")], []), None, True),
        ("villager", "beekeeper", "пасечник", "Пасечник", "Пчёлы нынче злые, не подходите.", "Спросить о диких ульях",
         "Дикий улей в лесу — воск хороший, но пчёлы кусаются больно.", [],
         ("dexterity", "normal", "Помочь собрать рой", [item("item.material.wax")], [dmg(1)]), None, True),
        ("villager", "gravedigger", "могильщик", "Могильщик", "Работы много, людей мало.", "Спросить о кладбище",
         "Свежие могилы разрыты изнутри. Изнутри, понимаете?", [flag("rumor.undead"), quest("quest.defeat.undead")],
         ("endurance", "normal", "Помочь засыпать могилу", [item("tool.dig.shovel")], [buff("sickness", "weak")]), None, True),
        ("villager", "shepherd", "пастух", "Пастух", "Волки опять унесли ягнёнка.", "Спросить, откуда приходят волки",
         "Из-за старой мельницы. Вожак у них — огромный, седой.", [flag("rumor.wolves"), quest("quest.defeat.alpha")], None,
         ({"has_item": "item.trophy.wolf_pelt"}, "Показать волчью шкуру", [give(RG["small"])]), True),
        ("villager", "mason", "каменщик", "Каменщик", "Стена сама себя не сложит.", "Спросить о старых постройках",
         "В руинах есть ход за плитой с рунами. Мы туда не лезем.", [flag("rumor.secret_door")],
         ("strength", "normal", "Помочь с тяжёлым камнем", [item("tool.pry.crowbar")], [dmg(1)]), None, True),
        ("villager", "night_watch", "сторож амбара", "Сторож амбара", "Кто идёт?! А, свои.", "Спросить, что он охраняет",
         "Крысы размером с собаку повадились в погреб.", [flag("rumor.rats")],
         ("perception", "easy", "Помочь найти крысиную нору", [give(RG["small"])], []), None, True),
        ("sage", "stars", "о звёздах", "Звездочёт", "Звёзды говорят, если слушать.", "Спросить, что говорят звёзды",
         "Скоро затмение. В такие ночи печати слабеют.", [flag("lore.eclipse")],
         ("intellect", "normal", "Помочь с расчётами", [item("tool.lore.chart")], [buff("daze", "weak")]),
         ({"flag": "lore.obelisk"}, "Рассказать о знаках обелиска", [buff("focus", "std")]), True),
        ("sage", "riddle", "загадка", "Загадочный старец", "Отгадай загадку — получишь подсказку.", "Попросить загадку",
         "«Не живое, а дышит; не ходит, а растёт». Ответ — огонь.", [flag("riddle.heard")],
         ("intellect", "hard", "Дать ответ", [flag("riddle.solved"), give(RG["medium"])], [buff("daze", "weak")]), None, True),
        ("sage", "runes", "руны", "Рунознатец", "Руны — язык древних. Хочешь учиться?", "Спросить о рунных дверях",
         "Рунную дверь открывает рунный ключ — или терпеливый ум.", [flag("lore.rune_doors")],
         ("intellect", "normal", "Попросить урок", [buff("focus", "weak")], []),
         ({"has_item_in_group": OG["rune"]}, "Показать рунный ключ", [flag("lore.rune_key"), give(RG["small"])]), True),
        ("sage", "herbs", "травничество", "Старый знахарь", "Корень от хвори, лист от раны.", "Спросить о ядах",
         "От любого яда — очищающий отвар. Но лучше не пить из луж.", [flag("lore.poisons")],
         ("intellect", "easy", "Попросить снадобье", [item("consumable.cleanser.antidote")], []), None, True),
        ("sage", "history", "история края", "Летописец", "Всё уже было, юноша.", "Спросить о Чёрной башне",
         "Её хозяин заключил договор с тьмой. Башня стоит, пока бьётся её сердце.", [flag("lore.tower")],
         ("intellect", "normal", "Попросить показать летопись", [item("item.document.diary")], []), None, True),
        ("sage", "monsters", "о чудовищах", "Бестиарист", "Знаешь врага — наполовину победил.", "Спросить о мимиках",
         "Мимик замирает, пока к нему не прикоснутся. Ткни сундук палкой.", [flag("lore.mimic")],
         ("perception", "normal", "Описать увиденное чудовище", [give(RG["small"])], []),
         ({"flag": "clue.warning"}, "Спросить о предостерегающей надписи", [buff("keen", "weak")]), True),
        ("sage", "alchemy", "алхимия", "Алхимик-отшельник", "Не трогай колбы!", "Спросить о взрывных смесях",
         "Взрывной горшок бьёт сильно, но руки береги.", [flag("lore.alchemy")],
         ("intellect", "hard", "Помочь с опытом", [give(FG["alchemist"], 2)], [dmg(2)]), None, True),
        ("sage", "prophecy", "пророчество", "Провидица", "Я ждала тебя.", "Спросить о будущем",
         "Тот, кто зажжёт алтарь, увидит путь сквозь тьму.", [quest("quest.interact.altar_light")],
         ("luck", "normal", "Попросить взглянуть глубже", [flag("story.vision"), buff("keen", "std")], [buff("curse", "weak")]), None, True),
        ("sage", "dreams", "толкование снов", "Толковательница снов", "Расскажи свой сон.", "Рассказать о сне",
         "Тебе снилась вода? Значит, ищи ответ у зеркального озерца.", [flag("lore.pool_hint")], None,
         ({"flag": "lore.pool"}, "Рассказать о видении в озерце", [give(RG["medium"])]), True),
        ("sage", "maps", "картограф", "Картограф", "Каждая тропа — линия на карте.", "Спросить о дорогах",
         "Через ущелье есть короткий путь — но без верёвки не перебраться.", [flag("lore.shortcut")],
         ("intellect", "normal", "Помочь дорисовать карту", [item("item.document.map")], []), None, True),
        # campaign-bound story dialogues (never in universal pools)
        ("story", "tower_parley", "переговоры с Хозяином башни", "Хозяин Чёрной башни", "Вы пришли за моим сердцем? Смело.",
         "Спросить, чего он хочет", "Свободы от договора. Но цена — ваша верность.", [flag("story.parley")],
         ("intellect", "very_hard", "Найти лазейку в договоре", [flag("story.pact_loophole")], [flag("story.master_angered")]), None, False),
        ("story", "mother", "мать пропавшей дочери", "Мать пропавшей", "Вы нашли её? Хоть что-нибудь?", "Спросить о дочери",
         "Она носила медальон с портретом отца.", [quest("quest.deliver.medallion")], None,
         ({"has_item": "world_object.story.medallion"}, "Отдать медальон", [flag("story.medallion_returned"), give(RG["large"])]), False),
        ("story", "captive_knight", "пленный рыцарь", "Пленный рыцарь", "Освободите меня, и я покажу путь!", "Спросить о пути",
         "За тронным залом есть потайная лестница.", [flag("story.secret_stair")],
         ("luck", "normal", "Довериться рыцарю", [flag("story.knight_ally")], [flag("story.knight_lied")]), None, False),
        ("story", "defector", "беглый культист", "Беглый культист", "Не убивайте! Я ушёл от них!", "Расспросить о культе",
         "Их тёмный жрец проводит обряд в склепе в ночь затмения.", [flag("story.cult_rite_known")],
         ("perception", "normal", "Проверить, не лжёт ли он", [flag("story.defector_honest")], [flag("story.defector_fled")]), None, False),
        ("story", "lich_bargain", "сделка с Королём-личом", "Король-лич", "Смертные... Предлагаю сделку.", "Выслушать предложение",
         "Принесите мне печать хранителя, и я отпущу деревню.", [flag("story.lich_offer")],
         ("intellect", "very_hard", "Обмануть лича", [flag("story.lich_tricked")], [buff("curse", "strong")]), None, False),
        ("story", "raven_offer", "предложение Седого Ворона", "Седой Ворон", "Присоединяйтесь ко мне — или уходите.", "Спросить о его планах",
         "Казна наместника. И вы мне поможете.", [flag("story.raven_plan")],
         ("luck", "hard", "Сделать вид, что согласны", [flag("story.raven_trusts")], [quest("quest.defeat.captain")]), None, False),
    ]
    for role, var, topic, speaker, greet, ask, info, info_ops, check, cond, universal in ROWS:
        start_opts = [{"id": "ask", "text": ask, "next": "info"}]
        if check:
            stat, diff, text, ok, fail = check
            start_opts.append({"id": "try", "text": f"{text} ({STAT_RU[stat]}, {DIFF_RU[diff]})", "check": {"stat": stat, "difficulty": diff},
                               "ops": ok, "fail_ops": fail, "next": None})
        if cond:
            c, text, ops = cond
            start_opts.append({"id": "special", "text": text, "condition": c, "ops": ops, "next": None})
        start_opts.append({"id": "leave", "text": "Попрощаться", "next": None})
        nodes = [{"id": "start", "speaker": speaker, "text": greet, "options": start_opts},
                 {"id": "info", "speaker": speaker, "text": info,
                  "options": [{"id": "thanks", "text": "Поблагодарить и попрощаться", "ops": info_ops, "next": None},
                              {"id": "back", "text": "Спросить о другом", "next": "start"}]}]
        parts = ["Разговор: расспросить" + (" (сведения/флаг)" if info_ops else "")]
        if check:
            parts.append(f"рискованный вариант — проверка: {STAT_RU[check[0]]}, {DIFF_RU[check[1]]}")
        if cond:
            parts.append("особый вариант доступен при условии")
        name = f"{ROLE_RU[role]}: {topic}" if role != "story" else f"Сюжетный разговор: {topic}"
        D[(role, var)] = reg.add("dialogue", role, var, name, universal=universal, start="start", nodes=nodes,
                                 description="; ".join(parts) + ".", sets=["story"] if not universal else [])
    pools = {}
    for role, ru in (("guard", "стража"), ("traveler", "путники"), ("villager", "селяне"), ("sage", "мудрецы")):
        pools[role] = reg.add("group", "dialogues", role, f"Диалоги: {ru}", origin="builtin", purpose="dialogue_pool",
                              members=sorted(v for k, v in D.items() if k[0] == role),
                              description="Универсальный пул разговоров для NPC этой роли.")
    D["_groups"] = pools
    return D
