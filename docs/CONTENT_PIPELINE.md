# Контентный конвейер (технический срез ветки `night/2026-12-16`)

Статус: **технический срез без интерфейса, ждёт приёмки.** Не входит в R1. Экраны библиотеки, редактора, наборов и генератора не делались; всё доступно через HTTP API ведущего (только этот компьютер, не LAN) и dev-CLI.

## Слои

| Слой | Модуль | Что делает |
|---|---|---|
| Пакеты (A1) | `app/library/manifest.py`, `importer.py`, `decode.py`, `registry.py` | Manifest v1, безопасный импорт из папки, индекс, поиск по контексту, закрепление версий (`ContentLock`) |
| Дефиниции | `app/content/entities.py` | Предметы (heal / stat_bonus / key) и персонажи (hero / npc / enemy) в manifest пакета |
| Возможности | `app/content/capabilities.py` | Каталог `g1.v1` / `m1.v1`, выведенный из кода движка; честный статус семейств |
| Шаблоны | `app/content/templates.py` | `goto@1`, `check_two_outcomes@1`, `key_gate@1`, `talk@1`, `find@1`, `ending@1` → обычные узлы G1 |
| Компилятор | `app/content/compose.py` | Документ `tb.scenario@1` → сценарий G1 + lock; один путь для автора, генератора и модели |
| Анализ | `app/content/analysis.py` | Граф, ограниченный поиск состояний (soft lock, недостижимые узлы), контрольное прохождение на движке |
| Хранилище | `app/content/authoring.py` | Наборы свободного стола и черновики сценариев; опубликованные версии неизменяемы |
| Генератор | `app/content/generator.py` | Seeded `gen.v1` поверх шаблонов и библиотеки; blind-режим |
| Модель | `app/content/ai.py`, `ai_bench.py` | Opt-in черновик от локальной модели через loopback; та же проверка |

Схема БД v5: `packs`, `library_assets`, `pack_imports` (v4); `table_sets`, `table_set_versions`, `scenario_drafts`, `scenario_versions` (v5). Только новые таблицы; старые снимки читаются без изменений.

## Контекст и исключения

Контекст — путь вида `fantasy.kingdom.village`. Ресурс подходит, если один путь — префикс другого; `core` подходит везде. Чужой ресурс можно взять только явной записью этого ref в `allow` конкретного набора или сценария. Общего «разрешить всё» нет.

## API (ведущий, только главный адрес; LAN → 401/403)

- Библиотека: `GET /api/library/packs`, `GET /api/library/search?category=&context=&tags_any=`, `GET /api/library/assets/{ref}`, `GET /api/library/blob/{sha256}`, `DELETE /api/library/packs/{id}/{version}` (409 `in_use`, пока версия закреплена), `GET /api/library/capabilities/{g1.v1|m1.v1}`, `GET /api/library/templates`.
- Наборы: `POST /api/tablesets {doc}`, `PUT /api/tablesets/{id}`, `POST /api/tablesets/{id}/publish`, `POST /api/tablesets/{id}/start {name, version}`, `GET /api/tablesets`.
- Сценарии: `POST /api/authoring/scenarios {doc}`, `PUT …/{id}`, `GET …/{id}`, `POST …/{id}/publish`, `POST …/{id}/reveal {confirm:true}`, `GET /api/authoring/scenarios`.
- Генератор: `POST /api/generator/preview {request, seeds}`, `POST /api/generator/draft {doc: request}`, `POST /api/generator/blind {doc: request}`.
- Модель: `POST /api/ai/draft {doc: request}`. Выключено, пока не заданы `TABLEBOUND_AI_URL` (только `http://127.0.0.1|localhost|[::1]`) и `TABLEBOUND_AI_MODEL`.

Опубликованный сценарий получает id `u_<черновик>_v<n>` и запускается существующим путём: `POST /api/campaigns {"template":"adventure","scenario":"u_…_v1"}`. Дальше играют через обычный `/play`.

## Dev-CLI (никогда не трогает рабочую папку данных без явного `--data`)

```
cd backend
.venv/Scripts/python -m app.library.cli --data <временная папка> make-fixtures <папка пакетов>
.venv/Scripts/python -m app.library.cli --data <временная папка> import <папка пакета>
.venv/Scripts/python -m app.library.cli --data <временная папка> search --category map --context fantasy.kingdom.village
```

## Границы (честно)

- Импорт только из распакованной папки; zip не принимается (`not_a_directory`). Звук отклоняется (`unsupported_media`).
- Декодер изображений запускается отдельным процессом `python -I -c …`. В собранном PyInstaller-приложении для этого нужна отдельная точка входа: **не сделано**.
- Анализ повторяет правила движка G1: эффекты `on_enter` при первом посещении, расход предметов, поражение и восстановление у места отдыха с сохранением потраченных однократных действий. HP считаются точно, пока поиск укладывается в 60 000 состояний. Если не укладывается, считается, что любой урон может привести к поражению (`hp_model: defeat_overapprox`): это может дать ложную тревогу, но не пропуск. Не моделируются очерёдность ходов и позиции на карте. Общий лимит — 200 000 состояний; при превышении анализ не даёт вердикта и публикация отклоняется (`analysis_incomplete`). «Black Tower» проверяется полностью: 69 856 состояний, около 4 с.
- Контрольное прохождение доказывает один путь, а не баланс и не проходимость любого пути.
- Blind защищает клиентские поверхности (REST/WS/снимки конфликтов/fog/ошибки) и случайный просмотр. Локальный владелец ПК может прочитать БД и файлы — это доверенный хост, а не противник.
- Генератор и модель работают только с правилами G1 (ровно два героя). NPC и враги — метаданные без поведения; боя, способностей и состояний нет.
