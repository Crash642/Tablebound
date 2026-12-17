# candidate-2-research (исследовательский, НЕ утверждён, НЕ подключён)

Файл `ruleset_candidate_2_research.json` — полный валидный `Ruleset`, лежит вне `backend/app/game/data`, поэтому приложение его не загружает. Сгенерирован `tools/balance/engine_sim/make_candidate2.py` из исследовательского варианта
`floor0+int+meleeprop+ctrlzero+tmplweap+cap1+move5+gearcap1` (см. `engine_sim/variants.py`).

Изменения относительно candidate-1:

| часть | где выражено | что | зачем (исследование 17.12) | риск |
|---|---|---|---|---|
| floor0 | ruleset `stats.effective_min = 0` | нулевая граница эффективных статов | обязательное исправление D13 (в движке уже реализовано интегратором как P2 + floor) | отрицательные stat_mods эффектов при 0 перестают действовать |
| int | ruleset `derived.spell_damage_bonus = floor(INT/2)`, 0..4 | бонус урона магических атак (Q22) | маг/целитель получают масштабирование | 16 из 17 вражеских кастеров тоже +2 урона |
| move5 | ruleset `derived.movement = 5 + 0.25·DEX`, 3..7 | ровнее движение | убирает «2 клетки», быстрее контакт | хрупкие быстрее попадают под фокус (соло Маг −16 п.п. на движке) |
| gearcap1 | НЕ ruleset — правка `effects.movement` | суммарный штраф снаряжения к движению не хуже −1 | Страж/Паладин/Целитель не медленнее врагов | ослабляет противовес тяжёлой брони |
| meleeprop | НЕ ruleset — правка `combat._attack_cont` | STR-бонус по категории melee оружия, а не range==1 | копья | — |
| ctrlzero | НЕ ruleset — правка `combat._attack_cont` | атака с damage 0 и on_hit — чистый контроль | дефект E1 | — |
| tmplweap | НЕ ruleset — генератор шаблонов | оружие на основной стат класса (Целитель → жезл) | дефект E3 | — |
| cap1 | НЕ ruleset — генератор/автор встреч | врагов ≤ размер группы + 1 при подготовке встречи | action economy | однообразие составов |

Запуск сравнения: `tools/balance/engine_sim/m2_paired.py --variants base,int+meleeprop+ctrlzero+tmplweap+cap1+move5+gearcap1 ...` (на движке с D13; на `fa59c8c` добавить `floor0`). В демонстрационной сборке по умолчанию — candidate-1 (этот файл не используется).
