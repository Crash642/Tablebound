"""Russian texts for machine issue codes (validator, publication, fill, autobalance, library validation).

Every issue keeps its stable ``code``, its ``params`` and the English ``message``; the API adds a Russian
``text`` from this table when the request asks for ``Accept-Language: ru`` (the UI may also translate by code
itself). A template may use ``{param}`` placeholders; a missing parameter never breaks the text (it is left
out), and an unknown code falls back to the English message.
"""

from __future__ import annotations

import string
from typing import Any

RU: dict[str, str] = {
    # --- campaign / map validation (app.game.validate, fill, publish)
    "analysis_limit": "Не удалось проверить полностью: вариантов слишком много или исход решится только за столом. Это не доказанный тупик — пройдите историю сами",
    "failure_not_checked": "Не удалось проверить полностью, что ждёт отряд, который провалит рискованную проверку. Это не доказанный тупик — пройдите историю сами с неудачными бросками",
    "analysis_skipped": "Анализ достижимости пропущен: сначала исправьте структурные ошибки",
    "area_in_wall": "Область целиком лежит в стенах",
    "candidate_rejected": "Кандидат для группы отклонён",
    "capacity_refused": "Не всё поместилось: превышена ёмкость сцены",
    "placement_refused": "Не всё поместилось: не осталось подходящей клетки",
    "capacity_exceeded": "Превышена ёмкость сцены",
    "class_missing": "Класс не найден в библиотеке",
    "contents_unresolved": "Содержимое контейнера не определено",
    "dependency_search": "Не найден путь к нужному предмету или условию",
    "duplicate_name": "Название уже занято",
    "duplicate_placement": "Два объекта сцены с одним идентификатором",
    "duplicate_scene": "Две сцены с одним идентификатором",
    "duplicate_transition": "Два перехода с одним идентификатором",
    "empty_pool": "Пул пуст: в нём нет подходящих вариантов",
    "event_kind": "В пуле событий находится не событие",
    "geometry_not_verified": "У карты нет сетки: проверены только связи, не геометрия",
    "give_item_empty": "Выдача предмета без предмета и группы",
    "hero_template_missing": "Шаблон героя не найден",
    "quest_item_refused_when_whole": "Задание просит применить вещь, которая только лечит или снимает состояния. Пока герои целы, игра "
                                     "откажет и вещь не потратит, поэтому задание будет ждать первой раны. Подойдёт вещь с другим "
                                     "действием, или в тексте задания надо сказать, что лечить нужно раненого.",
    "hero_kit_unwearable": "Готовый герой не сможет надеть вещь из своего списка: оружие не его класса или щит при двуручном "
                           "оружии. Вещь останется в сумке",
    "hero_points_illegal": "Готового героя не будет в лобби: его очки нарушают правила. Каждая характеристика от 0 до 4, "
                           "вместе не больше 10, штраф класса должен быть покрыт",
    "hero_class_not_allowed": "Готового героя не будет в лобби: кампания не разрешает его класс",
    "hidden_never_revealed": "Скрытый объект {ref} ничто в кампании не открывает: игроки никогда его не найдут и не используют",
    "key_missing": "Проход {ref} нечем открыть: подходящего ключа или предмета в кампании нет. Положите его на сцену или дайте в разговоре",
    "key_behind_own_door": "Проход {ref} не открыть: единственный ключ лежит за ним самим. Переложите ключ по эту сторону",
    "key_unreachable": "Проход {ref} не открыть: все его ключи лежат там, куда отряд не попадёт",
    "key_in_one_way_branch": "Проход {ref} не открыть: ключ можно взять только там, откуда к нему уже не вернуться",
    "door_never_opens": "Проход {ref} не открывается никогда: условие, при котором он открылся бы, не наступает",
    "key_hidden": "Ключ или нужный предмет для {ref} спрятан, и ничто в кампании его не открывает: дальше не пройти",
    "map_all_blocked": "Все клетки карты заблокированы",
    "map_missing": "Для сцены нет карты",
    "map_version_missing": "Нет нужной версии карты",
    "npc_state_target_missing": "Сюжет убирает или меняет персонажа, которого нет на сцене: {ref}",
    "no_entry_point": "На карте нет точки входа",
    "no_scenes": "В кампании нет ни одной сцены",
    "no_soft_lock": "Тупиков не найдено",
    "no_terminal_reachable": "Ни один финал недостижим",
    "no_terminal_scene": "Нет финальной сцены",
    "open_group_invalid": "Группа открытия указана неверно",
    "placement_in_wall": "Объект стоит в стене",
    "placement_on_wall": "Объект стоит на заблокированной клетке",
    "placement_outside_grid": "Объект за пределами сетки",
    "placement_without_cell": "У объекта не указана клетка",
    "point_in_wall": "Точка находится в стене",
    "point_without_cell": "У точки не указана клетка",
    "pool_candidates": "В пуле мало вариантов",
    "quest_missing": "Задание не найдено",
    "quest_never_activated": "Задание никогда не активируется",
    "dialogue_node_unreachable": "Часть разговора недостижима: её ответы нельзя выбрать",
    "dialogue_line_shuts_gain": "Новая первая реплика закрывает ответ, который что-то даёт: не взятое до неё пропадёт",
    "quest_reachable": "Задание выполнимо",
    "quest_scene_missing": "Сцена задания не найдена",
    "quest_slot_missing": "Нет места для цели задания",
    "quest_target_before_activation": "Цель задания расходуется раньше, чем задание активируется",
    "quest_unreachable": "Задание невыполнимо",
    "ref_missing": "Ссылка на отсутствующее определение {ref}",
    "region_in_wall": "Область лежит в стенах",
    "region_inaccessible": "Область недостижима от входов",
    "region_outside_grid": "Область выходит за пределы сетки",
    "reserve_failed": "Не удалось разместить обязательный предмет",
    "reserve_impossible": "Обязательный предмет разместить невозможно",
    "ruleset_unknown": "Неизвестный набор правил",
    "scene_missing": "Сцена не найдена",
    "setting_mismatch": "Сеттинг определения не совпадает с сеттингом кампании",
    "soft_lock": "Возможен тупик: прохождение может застрять",
    "start_point_missing": "Нет стартовой точки",
    "start_scene_missing": "Нет стартовой сцены",
    "state_unknown": "Неизвестное состояние объекта",
    "terminal_reachable": "Финал достижим",
    "text_missing": "Не найден текст повествования",
    "transition_point_missing": "У перехода нет точки",
    "transition_scene_missing": "Переход ведёт в несуществующую сцену",
    "trigger_area_missing": "Триггер ссылается на несуществующую область",
    "trigger_object_missing": "Триггер ссылается на несуществующий объект",
    "unsupported_definition": "Определение не поддерживается движком и не может войти в кампанию",
    # --- library validation (app.api.v2_extra)
    "schema_invalid": "Поле {field}: значение не подходит по схеме",
    "invalid_definition": "Поле {field}: значение не подходит по схеме",
    "id_exists": "Идентификатор {id} уже занят",
    "id_kind_conflict": "Идентификатор {id} занят определением другого типа",
    "new_version": "Сохранение создаст новую версию {id}",
    "name_taken": "Название «{name}» уже занято",
    "ref_not_supported": "Ссылка на определение {ref} со статусом «{status}»",
    "status_not_supported": "Статус «{status}»: определение не попадёт в запускаемый контент",
    # --- autobalance (app.game.autobalance)
    "too_strong": "Слишком сильно для допустимого диапазона",
    "too_weak": "Слишком слабо: почти бесполезно в игре",
    "too_extreme": "Событие слишком сильное (влияние {impact}, допустимо до {max}): редкость не оправдывает разрушительный эффект",
    "impact_out_of_range": "Влияние события больше {max}",
    "impact_mismatch": "Указанное влияние {declared} не совпадает с расчётным {computed}",
    "category_mismatch": "Операции не соответствуют категории события «{category}»",
    "effect_unknown": "Эффекта {ref} нет в библиотеке",
    "encounter_unknown": "Встречи {ref} нет в библиотеке",
    "fake_risk": "Риск проваливается лишь в {p_fail} случаев — это не настоящий противовес",
    "fake_counterweight": "Недостаток «{counterweight}» не действует в игре и не может быть компенсацией",
    "needs_counterweight": "Нужен реальный противовес или более высокий уровень",
    "risk_without_check": "Риску нужна проверка",
    "heal_too_large": "Один предмет лечит не больше {max} ОЗ",
    "melee_reach": "Оружие ближнего боя достаёт не дальше 2 клеток",
    "weapon_stat_unusual": "Необычная характеристика для оружия категории «{category}»: {stat}",
    "resist_without_effect": "Состояния «{canonical}» нет: иммунитет ничего не даёт",
    "potency_mismatch": "Сила {declared} не совпадает со шкалой ({expected})",
    "control_too_long": "Контроль длится {duration} ходов, максимум {max}",
    "polarity_mode_mismatch": "Полярность эффекта не соответствует его действию",
    "stun_exit_too_hard": "Слишком сложный выход из оглушения: возможна бесконечная цепочка",
    "duration_long": "Длительность {duration} ходов — слишком долго для состояния",
    "hero_checks_pointless": "Атака выше +8 или защита выше 14 делают проверки героев бессмысленными",
    "threat_mismatch": "Сохранённая угроза {declared} отличается от расчётной {computed}",
    "boss_not_bound": "Босс должен быть привязан к кампании",
    "enemy_no_attack": "У врага нет атаки",
    "unsupported_kind": "Автобаланс не поддерживает этот тип",
    "out_of_engine_range": "Значения вне допустимых пределов движка",
    "unknown_role": "Неизвестная роль",
    "unknown_tier": "Неизвестный уровень",
    "bad_request": "Недопустимый запрос",
    "publish_refused": "Публикация отклонена проверкой",
    "views_not_implemented": "Представление состояния пока недоступно",
    # --- party size, routes and endings (app.game.validate)
    "check_only_route": "Объект {ref} открывается только рискованной проверкой: при провале путь закрыт — добавьте ключ, условие или обход",
    "door_route": "Объект {ref} можно открыть",
    "encounter_too_big_for_scene": "Бой {ref} не помещается в сцену для самого большого отряда: движок его не начнёт",
    "spar_cannot_be_held": "Учебный бой в {ref} не состоится: нужен ровно один соперник при любом числе героев и настоящее учебное оружие",
    "ending_needs_check": "Любой путь к финалу зависит от рискованной проверки: если она закончится не так, как нужно, отряд застрянет навсегда. Добавьте ключ, обходной путь или отдельный финал для тех, кто не справился",
    "ending_needs_party_stats": "Для любого финала нужен герой с характеристикой выше, чем бывает у разрешённого отряда",
    "exit_too_narrow": "У выхода {ref} мало свободных клеток: самый большой отряд не соберётся для перехода",
    "op_target_unsupported": "{ref}: действие направлено на «область» или «предмет», а движок такие цели не умеет — ничего не произойдёт",
    "give_item_not_portable": "{ref} выдаёт предмет обстановки, который герой не может унести",
    "trap_without_effect": "Ловушка {ref} сработает, но ничего не сделает: действия нет. Откройте её карточку и добавьте действие в «Срабатывание ловушки», например урон",
    "door_never_blocks": "Дверь {ref} никого не останавливает, даже закрытая: сквозь неё пройдут. Откройте её карточку и отметьте, в каком состоянии она непроходима",
    "enemy_ability_never_used": "Враг {ref} никогда не применит свою способность: в «Поведении» на его карточке у таких действий вес 0. Поставьте вес больше нуля",
    "no_class": "Нет ни одного доступного класса: героя создать нельзя",
    "optional_quest_gates_way": "Переход {ref} открывает необязательное задание: отряд, отказавшийся от него, застрянет",
    "placement_kind": "Объект {ref} такого типа нельзя разместить на сцене",
    "quest_needs_check": "Обязательное задание {ref} зависит от рискованной проверки: если она закончится не так, как нужно, отряд застрянет и ни до одного финала уже не дойдёт. Дайте второй способ выполнить задание или откройте путь к финалу тем, кто не справился",
    "quest_failure_has_ending": "Обязательное задание {ref} можно провалить навсегда: оно зависит от рискованной проверки. Финал и тогда достижим. Если так задумано, ничего не меняйте, если нет — дайте второй способ его выполнить",
    "quest_count_too_high": "Задание {ref} не закончить: число в цели больше, чем игра может засчитать. Одно и то же место, предмет или ответ засчитывается один раз, повторные посещения не считаются. Откройте задание и уменьшите число в цели (для одного места — 1)",
    "key_giver_gone": "Путь {ref} не открыть: нужный предмет даёт только персонаж, который уходит или умолкает, едва отряд войдёт, и больше не возвращается. Дайте с ним поговорить, верните его позже или положите ещё один ключ",
    "npc_gone_on_entry": "С персонажем {ref} никто не поговорит: он уходит или умолкает, едва отряд войдёт, и больше не возвращается. Всё, что он даёт в разговоре, пропадёт. Дайте с ним поговорить до ухода или верните его позже",
    "quest_needs_party_stats": "Обязательному заданию нужен герой с характеристикой выше, чем бывает у разрешённого отряда",
    "story_area_too_small": "Сюжетная точка {ref} ждёт весь отряд в слишком маленькой области: большой отряд её не увидит",
    "terminal_without_outcome": "У финальной сцены не выбран исход: победа, поражение или нейтральный",
    "transition_never_usable": "Переход {ref}: его условие никогда не выполняется там, где отряд может им воспользоваться",
    "ending_never_reached": "До этого финала отряд не дойдёт, что бы он ни делал: к сцене не ведёт переход, или условие перехода никогда не выполняется",
    "scene_never_reached": "В эту сцену отряд не попадёт: к ней не ведёт переход, или условие перехода никогда не выполняется",
    "remove_item_never_obtainable": "{ref} забирает у героя предмет, который в кампании нигде не выдаётся: этот ответ или действие никогда не будут доступны",
    "remove_item_without_item": "{ref} забирает у героя предмет, но когда этот выбор доступен, предмета ни у кого нет: им нельзя воспользоваться",
    "ending_choices_not_exclusive": "Финальный флаг {ref} ставят выборы, которые не исключают друг друга: после одной развязки остальные остаются открытыми и в одном прохождении сработают два финала",
    "transition_auto_as_consent": "Переход {ref}: автоматический переход не поддерживается — отряд уходит, когда все согласны",
    # --- audit F08: enemies nobody can ever fight (app.game.validate._out_of_reach_enemies)
    "enemy_out_of_reach": "Враг {ref} отрезан стенами: ни один герой не дотянется до него, и он не дотянется до героев — бой не состоится. Откройте проход, дайте дальнюю атаку или переставьте врага",
    "enemy_out_of_reach_required": "Враг {ref} — цель обязательного задания, но сразиться с ним невозможно: задание не выполнить",
    "container_never_opens": "{ref} не открыть: герои нигде не получат подходящий ключ или инструмент и другого способа нет. Всё, что лежит внутри, для них потеряно",
}


class _Safe(dict):
    def __missing__(self, key: str) -> str:
        return ""


def _fmt(v: Any, chance: bool = False) -> str:
    if isinstance(v, float):
        return f"{v:.0%}" if chance and 0 < v < 1 else f"{v:g}"
    if isinstance(v, (list, tuple)):
        return ", ".join(map(str, v))
    return str(v)


def text(code: str, params: dict[str, Any] | None = None, lang: str = "ru", fallback: str = "") -> str:
    """Localised text of an issue code; the English fallback when the language or code is unknown."""
    if lang != "ru" or code not in RU:
        return fallback or code
    p = {k: _fmt(v, chance=k.startswith("p_")) for k, v in (params or {}).items()}      # p_fail and the like: probabilities
    out = string.Formatter().vformat(RU[code], (), _Safe(p))
    return " ".join(out.replace("«»", "").split())


def wants_ru(accept_language: str | None) -> bool:
    """True when Accept-Language prefers Russian (first listed language)."""
    if not accept_language:
        return False
    first = accept_language.split(",")[0].strip().lower()
    return first.startswith("ru")


def localize(issue: dict[str, Any], lang: str) -> dict[str, Any]:
    """Issue dict -> the same dict with `params` (always) and a localised `text` (ru only)."""
    out = dict(issue)
    params = dict(out.get("params") or {})
    for k in ("scene", "ref"):
        if out.get(k) is not None and k not in params:
            params[k] = out[k]
    out["params"] = params
    if lang == "ru" and not out.get("text"):     # an issue may already carry its own Russian text (fill refusal)
        out["text"] = text(out.get("code", ""), params, "ru", out.get("message", ""))
    return out
