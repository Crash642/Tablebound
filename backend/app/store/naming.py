"""Russian name suggestions: type / role / property -> a meaningful unique name.

«Скелет-лучник», then «Скелет-лучник северный», «Скелет-лучник древний», then place qualifiers
«Скелет-лучник из Пограничья» and combinations. Never numeric suffixes; when every meaningful variant
is taken the caller gets None and asks the author for a name. Names never create mechanics.
"""

from __future__ import annotations

from typing import Callable

SUBTYPE = {
    "skeleton": "Скелет", "goblin": "Гоблин", "orc": "Орк", "undead": "Мертвец", "beast": "Зверь",
    "bandit": "Разбойник", "mage": "Маг", "cultist": "Культист", "spider": "Паук", "wolf": "Волк",
    "rat": "Крыса", "zombie": "Зомби", "ghost": "Призрак", "troll": "Тролль", "demon": "Демон",
    "slime": "Слизень", "construct": "Голем", "elemental": "Элементаль", "dragon": "Дракон", "humanoid": "Воин",
}
ROLE = {
    "minion": "прислужник", "brute": "громила", "skirmisher": "налётчик", "archer": "лучник",
    "caster": "колдун", "support": "знахарь", "elite": "ветеран", "boss": "вожак",
    "villager": "житель", "guard": "страж", "traveler": "странник", "quest_giver": "проситель",
    "sage": "мудрец", "companion": "спутник", "story": "свидетель",
}
KIND = {
    "class": "Класс", "hero_template": "Герой", "npc": "Житель", "enemy": "Противник", "weapon": "Оружие",
    "gear": "Снаряжение", "consumable": "Зелье", "tool": "Инструмент", "item": "Вещь",
    "world_object": "Объект", "effect": "Эффект", "ability": "Приём", "event": "Событие",
    "encounter": "Встреча", "quest": "Задание", "dialogue": "Разговор", "group": "Группа",
}
SUBKIND = {  # weapon category / gear slot / world object subtype
    "melee": "Клинок", "ranged": "Лук", "magic": "Посох",
    "armor": "Доспех", "shield": "Щит", "accessory": "Амулет",
    "container": "Сундук", "door": "Дверь", "obstacle": "Завал", "mechanism": "Механизм", "trap": "Ловушка",
    "transition": "Проход", "story_object": "Реликвия", "environment": "Камень", "key": "Ключ",
}
PROPERTY = {  # masculine adjective forms, agreed with the head noun below
    "poison": "отравленный", "fire": "огненный", "ice": "ледяной", "holy": "святой", "dark": "тёмный",
    "heavy": "тяжёлый", "light": "лёгкий", "old": "старый", "rusty": "ржавый", "sharp": "острый",
    "silver": "серебряный", "iron": "железный", "wooden": "деревянный", "healing": "целебный",
    "magic": "волшебный", "cursed": "проклятый", "hidden": "скрытый", "locked": "запертый",
}
QUALIFIERS = ("северный", "южный", "древний", "болотный", "горный", "лесной", "пещерный", "пограничный",
              "степной", "ночной", "дикий", "морской", "речной", "туманный", "пепельный", "костяной",
              "каменный", "медный", "кровавый", "седой")
PLACES = ("из Пограничья", "с Болот", "из Чащи", "из Руин", "с Перевала", "из Катакомб", "с Пустошей",
          "из Долины", "с Холмов", "из Крепости", "у Брода", "из Предгорий")

_ADJ_ENDINGS = ("ый", "ий", "ой", "ая", "яя", "ое", "ее")


def _gender(noun: str) -> str:
    w = noun.split("-")[0].lower()
    if w.endswith(("а", "я")):
        return "f"
    if w.endswith(("о", "е", "ё")):
        return "n"
    if w.endswith("ь"):
        return "f" if w in {"дверь", "сталь", "ткань", "соль", "цепь", "печать"} else "m"
    return "m"


def agree(adj: str, noun_phrase: str) -> str:
    """Put a masculine adjective into the gender of the phrase's head noun (first non-adjective word)."""
    head = next((w for w in noun_phrase.split() if not w.lower().endswith(_ADJ_ENDINGS)), noun_phrase.split()[0])
    g = _gender(head)
    if g == "m":
        return adj
    soft = adj.endswith("ний")
    stem = adj[:-2]
    if g == "f":
        return stem + ("яя" if soft else "ая")
    return stem + ("ее" if soft else "ое")


def base_name(kind: str, subtype: str | None = None, role: str | None = None, prop: str | None = None) -> str:
    if kind in ("enemy", "npc") and (subtype or role):
        head = SUBTYPE.get(subtype or "", "") if kind == "enemy" else ""
        r = ROLE.get(role or "", "")
        if head and r:
            name = f"{head}-{r}"
        elif head:
            name = head
        elif r:
            name = r.capitalize()
        else:
            name = KIND[kind]
    else:
        name = SUBKIND.get(subtype or "", KIND.get(kind, "Объект"))
    if prop and prop in PROPERTY:
        name = f"{agree(PROPERTY[prop], name).capitalize()} {name[0].lower() + name[1:]}"
    return name


def variants(base: str):
    """Ordered meaningful variants of a base name (the base itself first)."""
    yield base
    for q in QUALIFIERS:
        yield f"{base} {agree(q, base)}"
    for p in PLACES:
        yield f"{base} {p}"
    for q in QUALIFIERS:
        for p in PLACES:
            yield f"{base} {agree(q, base)} {p}"


def suggest(base: str, taken: Callable[[str], bool], max_len: int = 80) -> str | None:
    for v in variants(base.strip()):
        if len(v) <= max_len and not taken(v):
            return v
    return None
