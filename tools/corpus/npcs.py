"""NPCs: ordinary people (no combat body), guards (body), companions (needs a follow handler), story NPCs."""

from __future__ import annotations

from .core import Registry

GUARD_BODY = {"stats": {"strength": 2, "dexterity": 2, "intellect": 1, "endurance": 2, "perception": 2, "luck": 0}, "hp": 10,
              "attacks": [{"name": "Удар алебардой", "stat": "strength", "range": 1, "damage": 3, "accuracy": 0, "on_hit": []}],
              "abilities": []}
MERC_BODY = {"stats": {"strength": 3, "dexterity": 2, "intellect": 0, "endurance": 3, "perception": 1, "luck": 1}, "hp": 12,
             "attacks": [{"name": "Удар мечом", "stat": "strength", "range": 1, "damage": 3, "accuracy": 0, "on_hit": []}], "abilities": []}
DOG_BODY = {"stats": {"strength": 1, "dexterity": 3, "intellect": 0, "endurance": 2, "perception": 4, "luck": 0}, "hp": 8,
            "attacks": [{"name": "Укус", "stat": "dexterity", "range": 1, "damage": 2, "accuracy": 1, "on_hit": []}], "abilities": []}

ROLE_RU = {"villager": "житель", "guard": "стража", "traveler": "путник", "quest_giver": "даёт задания", "sage": "мудрец",
           "companion": "спутник", "story": "сюжетный персонаж"}

# var, name, role, dialogue keys, body
NPCS = [
    ("gate_guard", "Стражник у ворот", "guard", [("guard", "gate")], GUARD_BODY),
    ("night_watch", "Ночной дозорный", "guard", [("guard", "patrol")], GUARD_BODY),
    ("halberdier", "Стражник с алебардой", "guard", [("guard", "curfew")], GUARD_BODY),
    ("jailer", "Тюремщик Хорь", "guard", [("guard", "prisoner")], GUARD_BODY),
    ("sergeant", "Сержант Ольга Крепь", "guard", [("guard", "wanted"), ("guard", "veteran")], GUARD_BODY),
    ("drunk", "Подвыпивший стражник Митяй", "guard", [("guard", "drunk")], GUARD_BODY),
    ("lookout", "Часовой на башне", "guard", [("guard", "tower")], GUARD_BODY),
    ("toll", "Сборщик пошлины у моста", "guard", [("guard", "toll")], GUARD_BODY),
    ("armorer", "Оружейник гарнизона", "guard", [("guard", "armory")], GUARD_BODY),
    ("recruiter", "Вербовщик Тарас", "guard", [("guard", "recruit")], GUARD_BODY),
    ("young_guard", "Молодой стражник Ян", "guard", [("guard", "lost_post")], GUARD_BODY),
    ("veteran", "Старый ветеран Грач", "guard", [("guard", "veteran")], GUARD_BODY),
    ("wanderer", "Усталый путник", "traveler", [("traveler", "rumors")], None),
    ("pilgrim", "Паломница Вера", "traveler", [("traveler", "pilgrim")], None),
    ("merchant", "Ограбленный купец Савва", "traveler", [("traveler", "merchant")], None),
    ("minstrel", "Менестрель Рябина", "traveler", [("traveler", "minstrel")], None),
    ("refugee", "Беженка Марфа", "traveler", [("traveler", "refugee")], None),
    ("hunter", "Охотник Ждан", "traveler", [("traveler", "hunter")], None),
    ("scholar", "Учёный Тихомир", "traveler", [("traveler", "scholar")], None),
    ("courier", "Гонец Быстрослав", "traveler", [("traveler", "courier")], None),
    ("storyteller", "Сказочник Пересвет", "traveler", [("traveler", "peddler")], None),
    ("soldier", "Старый солдат Кузьма", "traveler", [("traveler", "soldier")], None),
    ("monk", "Монах Илларион", "traveler", [("traveler", "monk")], None),
    ("gambler", "Шулер Лис", "traveler", [("traveler", "gambler")], None),
    ("boy", "Мальчик Тим", "traveler", [("traveler", "lost_child")], None),
    ("elder", "Староста Гордей", "quest_giver", [("villager", "elder")], None),
    ("smith", "Кузнец Ратибор", "quest_giver", [("villager", "smith")], None),
    ("innkeeper", "Трактирщица Злата", "villager", [("villager", "innkeeper")], None),
    ("farmer", "Фермер Прохор", "villager", [("villager", "farmer")], None),
    ("herbalist", "Травница Агафья", "quest_giver", [("villager", "herbalist")], None),
    ("miller", "Мельник Фома", "quest_giver", [("villager", "miller")], None),
    ("girl", "Девочка Ласка", "villager", [("villager", "child")], None),
    ("widow", "Вдова Ульяна", "quest_giver", [("villager", "widow")], None),
    ("fisherman", "Рыбак Ерёма", "villager", [("villager", "fisherman")], None),
    ("beekeeper", "Пасечник Мирон", "villager", [("villager", "beekeeper")], None),
    ("gravedigger", "Могильщик Ефим", "quest_giver", [("villager", "gravedigger")], None),
    ("shepherd", "Пастух Остап", "quest_giver", [("villager", "shepherd")], None),
    ("mason", "Каменщик Савелий", "villager", [("villager", "mason")], None),
    ("barn_watch", "Сторож амбара Тит", "villager", [("villager", "night_watch")], None),
    ("astronomer", "Звездочёт Аристарх", "sage", [("sage", "stars")], None),
    ("old_man", "Загадочный старец", "sage", [("sage", "riddle")], None),
    ("runesmith", "Рунознатец Велимир", "sage", [("sage", "runes")], None),
    ("healer", "Знахарь Лука", "sage", [("sage", "herbs")], None),
    ("chronicler", "Летописец Нестор", "sage", [("sage", "history")], None),
    ("bestiarist", "Бестиарист Ингвар", "sage", [("sage", "monsters")], None),
    ("hermit", "Алхимик-отшельник Корней", "sage", [("sage", "alchemy")], None),
    ("seer", "Провидица Дарина", "sage", [("sage", "prophecy")], None),
    ("dreamer", "Толковательница снов Аглая", "sage", [("sage", "dreams")], None),
    ("cartographer", "Картограф Северин", "sage", [("sage", "maps")], None),
    ("mercenary", "Наёмница Верея", "companion", [("traveler", "soldier")], MERC_BODY),
    ("dog", "Пёс Верный", "companion", [], DOG_BODY),
    ("squire", "Оруженосец Петя", "companion", [("traveler", "rumors")], None),
    ("mother", "Мать пропавшей Евдокия", "story", [("story", "mother")], None),
    ("knight", "Пленный рыцарь Всеволод", "story", [("story", "captive_knight")], None),
    ("defector", "Беглый культист Шёпот", "story", [("story", "defector")], None),
    ("herald", "Глашатай Хозяина башни", "story", [("story", "tower_parley")], None),
    ("lich_shade", "Тень Короля-лича", "story", [("story", "lich_bargain")], None),
    ("raven_envoy", "Посланник Седого Ворона", "story", [("story", "raven_offer")], None),
]


def build(reg: Registry, D: dict) -> dict:
    out = {}
    for var, name, role, dkeys, body in NPCS:
        status, reason = "supported", ""
        bound = role == "story"
        if role == "companion":
            status, reason = "needs_mechanic", "спутник: нужен обработчик следования/управления спутником в бою"
        extra = {"body": body} if body else {}
        dl = [D[k] for k in dkeys]
        desc = f"NPC ({ROLE_RU[role]})." + (" Есть боевые характеристики." if body else " Без боевых характеристик.")
        if dl:
            desc += " Разговоры: " + ", ".join(reg.records[d]["name"] for d in dl) + "."
        if bound:
            desc += " Привязан к сюжету конкретной кампании."
        out[var] = reg.add("npc", role, var, name, status=status, reason=reason, role=role, dialogues=dl, campaign_bound=bound,
                           sets=["story"] if bound else [], description=desc, tags=[role], **extra)
    return out
