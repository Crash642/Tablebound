# Приёмка

Легенда:
- **авто** — покрыто автотестом (указан файл);
- **ручн.** — проверено вручную в браузере;
- **част.** — покрыто не полностью (что именно не покрыто, указано);
- **HW** — нужна проверка на физическом оборудовании (проектор, телефон, целевой ПК).

Виртуальная калибровка в браузере **не заменяет** физическую проверку линейкой: флаг «Проверено линейкой» ставит человек, и он сбрасывается при любом изменении геометрии.

Пути тестов: `be/` = `backend/tests/`, `fe/` = `frontend/tests/`, `e2e/` = `e2e/tests/`.

## Статус после M1 (2026-12-15)

| AC | Сценарий | Статус | Чем подтверждено |
|---|---|---|---|
| AC-01 | Кампания, импорт карты | авто | `be/test_features.py::test_asset_upload_dedupe_and_scene`, `be/test_api.py::test_campaigns_create_and_activate`, `e2e/m1.spec.ts` «map upload through the UI» |
| AC-02 | GM и проектор: нет секретов | авто | `be/test_privacy.py` (DTO, WS, история, файлы), `e2e/m1.spec.ts` walkthrough и `sync.spec.ts` — WS-кадры display |
| AC-03 | Pan/поворот карты; zoom GM не меняет поле | авто | `fe/calibration.test.ts` «physical scale under pan / zoom / rotation» |
| AC-04 | 5 клеток = 127 мм ±5 мм | авто (математика) + **HW pending** | `fe/calibration.test.ts`, `fe/geometry.test.ts`; на столе — чек-лист ниже |
| AC-05 | Неверные 4 точки | авто | `be/test_geometry.py`, `fe/calibration.test.ts` «invalid profiles», `e2e/sync.spec.ts` |
| AC-06 | Ресайз окна, несовпадение выхода | авто + ручн. | `fe/calibration.test.ts` (dpr, 7 соотношений сторон, серия ресайзов); экран «не совпадает с профилем» на вкладке «Проектор» |
| AC-07 | Туман кистью, undo | авто (част.) | `e2e/m1.spec.ts` «fog brush … undo», `be/test_features.py::test_fog_*`. Что маска не сдвигается при масштабе и повороте, следует из устройства (маска в map space, тот же transform), но отдельного пиксельного теста с поворотом нет |
| AC-08 | Скрытый маркер | авто | `be/test_privacy.py::test_public_dto_hides_hidden_tokens_regions_and_story`, `e2e/m1.spec.ts` walkthrough (маркер появляется на проводе только после открытия) |
| AC-09 | Смена сцены без публикации | авто | `be/test_api.py::test_unpublished_scene_never_public`, `be/test_privacy.py::test_unpublished_scene_assets_not_in_public_dto` |
| AC-10 | Blackout, reload, reconnect | авто | `e2e/sync.spec.ts`, `e2e/m1.spec.ts` (reload после события-обрушения) |
| AC-11 | Перезапуск | авто | `be/test_api.py::test_state_survives_restart` — весь снимок, туман, маркеры, сетка, профиль, этап |
| AC-12 | Повтор command ID, конфликт ревизии | авто | `be/test_reliability.py` (конкурентные повторы, другой payload, конфликт), `be/test_api.py` |
| AC-13 | Битый или большой файл | авто | `be/test_features.py::test_asset_upload_rejections`, `test_asset_too_large`, `test_asset_oversized_dimensions`; `e2e/m1.spec.ts` (ошибка в интерфейсе) |
| AC-14 | Без интернета | авто (част.) | e2e перехватывает все запросы к не-loopback адресам — их ноль (GM, display, телефон). Запуск при физически отключённой сети не проверялся |
| AC-15 | FPS/latency, длительная сессия | част. + **HW pending** | `e2e/perf.spec.ts` (ориентировочно, headless): команда → display p50 ≈ 3 мс, p95 ≈ 4 мс; главный поток не блокируется во время кубиков (rAF 61/с). Длительная сессия и замеры на целевом ПК с проектором не выполнялись |
| AC-16 | Телефон по QR, событие | авто (эмуляция) + **HW pending**; **блокируется дефектом А-01** ([план](IMPLEMENTATION_PLAN.md)) | `e2e/m1.spec.ts` «phone remote» — реальный LAN-слушатель на 127.0.0.1, мобильный viewport, без внешних запросов. Настоящий телефон в Wi‑Fi не проверялся |
| AC-17 | Переход этапа | авто | `be/test_reliability.py::test_story_stage_entry_runs_once_and_stale_tap_rejected`, `e2e/m1.spec.ts` |
| AC-18 | Повтор с телефона, обрыв | авто (част.) | повторы и reconnect — `be/test_reliability.py`; устаревшее нажатие — `wrong_stage`. Обрыв Wi‑Fi на реальном телефоне — HW |
| AC-19 | Неверный токен, запрещённое событие, неверный этап | авто | `be/test_privacy.py` (токены, отзыв, скрытые события, роли), `be/test_reliability.py` |
| AC-20 | Событие при blackout | авто | `be/test_reliability.py::test_event_during_blackout_then_explicit_lift`, `test_event_can_never_lift_blackout` |
| AC-21 | Перезапуск после события | авто | `be/test_api.py::test_state_survives_restart` |
| AC-22 | 2d6+3 публично | авто | `be/test_reliability.py::test_public_2d6_plus_3`; на столе те же значения — `e2e/m1.spec.ts` (dice), ручн. — скриншот броска 2d20+3 (грани 20 и 16, итог 39) лишь показывает, что стол выводит серверные значения; сам сценарий 2d6+3 подтверждён только автотестом |
| AC-23 | Тайный бросок, ручной ввод | авто | `be/test_privacy.py::test_secret_roll_never_reaches_display`, `be/test_features.py::test_manual_physical_dice`, `e2e/m1.spec.ts` |
| AC-24 | Повтор броска, reload, blackout | авто | `be/test_reliability.py` (одна запись, нет второй анимации), `be/test_privacy.py::test_public_roll_not_shown_during_blackout`, `e2e/m1.spec.ts` (после reload нет `dice`) |
| AC-25 | Все кубики, модификаторы, ошибки | авто | `be/test_features.py::test_every_die_*`, `test_invalid_rolls_rejected`, `fe/m1.test.ts` (раскладка, грани) |
| AC-26 | Превью, /display, мобильный viewport | авто (част.) + ручн. | один `ProjectionCanvas`; превью 5 разрешений; мобильный — пульт телефона. Пиксельного сравнения превью и /display нет |

## Команды проверки

```bash
cd backend && .venv/Scripts/python -m pytest -q        # unit + integration
cd frontend && npx tsc -b && npx vitest run            # типы + unit
cd frontend && npm run build                           # нужна для e2e
cd e2e && npx playwright test                          # e2e (свой порт и временная база)
```

Фактические результаты M1 — в [TESTING.md](TESTING.md).

## Чек-лист физической проверки (для пользователя, HW)

1. Подключить проектор как расширенный рабочий стол, открыть `/display` на нём, двойной клик — полный экран.
2. Наклеить на стол малярный скотч по углам прямоугольника и измерить ширину и высоту рулеткой в мм.
3. На вкладке «Проектор» ввести размеры поля; кнопкой «Взять разрешение экрана» подставить разрешение проектора.
4. Включить «Показать калибровочную решётку» и перетащить 4 цветных угла в превью так, чтобы уголки на столе совпали с метками. Порядок: 1 ЛВ красный, 2 ПВ зелёный, 3 ПН синий, 4 ЛН жёлтый.
5. Измерить линейкой отрезок «100 мм» и полосу «5 × 25,4 мм = 127 мм» в центре и у каждого края. Допуск ±5 мм.
6. Записать результат: размеры, модель проектора, высоту, отклонения по точкам.
7. Сдвинуть или повернуть карту с GM, изменить масштаб превью и убедиться, что клетка на столе не меняется.
8. Включить blackout, обновить вкладку `/display` (F5) и убедиться, что экран остаётся чёрным до явного снятия.
9. Если всё совпало, поставьте галочку «Проверено линейкой на реальном столе» и сохраните профиль под понятным именем.
10. Телефон: включить доступ по сети на вкладке «Телефон», отсканировать QR телефоном в той же сети Wi‑Fi, затемнить стол с телефона, отключить телефон кнопкой «Отключить».
