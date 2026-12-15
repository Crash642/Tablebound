# Разработка Tablebound

[Главная](../README.ru.md) · [Руководство пользователя](USER_GUIDE.ru.md) · [English README](../README.md)

Это техническая инструкция для работы с исходным кодом, не инструкция установки для получателя подарка.

## Стек и устройство

| Слой | Компоненты |
| --- | --- |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic, SQLite, Pillow |
| Frontend | React, TypeScript, Vite, Canvas 2D + WebGL2 |
| Синхронизация | REST-команды, ревизии и WebSocket-снимки по ролям |
| Проверки | pytest, Vitest, TypeScript, Playwright |

Модель координат: пиксели карты → мм стола → пиксели проектора. Backend владеет состоянием, историей, кубиками и разрешёнными действиями; renderer выводит полученную сцену. Устройство калибровки и решений задокументировано в [ARCHITECTURE.md](ARCHITECTURE.md) и [ADR](ADR/).

## Подготовка и запуск (Windows, PowerShell)

Проверьте установку `git`, Python 3.12+ и Node.js/npm по зафиксированным зависимостям. Исходный стенд разработки — Python 3.14 в Windows 11, Node.js 25. Для воспроизводимости используйте lockfiles проекта; не обновляйте их только ради обхода ошибок сборки.

```powershell
git clone https://github.com/Crash642/Tablebound.git
cd Tablebound
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
```

Открывайте http://127.0.0.1:8000/. Скрипт setup создаёт виртуальное окружение и собирает интерфейс; повторный запуск использует готовые зависимости. `ExecutionPolicy Bypass` применяется к процессу, а не меняет политику всей системы.

Для горячей перезагрузки оставьте backend запущенным и откройте второе окно терминала:

```powershell
cd frontend
npm run dev
```

Интерфейс разработки: http://127.0.0.1:5173/gm. Vite проксирует API/WS и демо-ресурсы к backend.

## Изолированные данные

| Переменная | Назначение |
| --- | --- |
| `TABLETOP_DATA_DIR` | Каталог данных; по умолчанию `data/` |
| `TABLETOP_LAN_HOST` | Адрес LAN-слушателя, по умолчанию 0.0.0.0 |
| `TABLETOP_LAN_PORT` | Порт LAN-пульта, по умолчанию 8001 |

Перед тестовым запуском используйте отдельную папку, например:

```powershell
$env:TABLETOP_DATA_DIR = "$PWD\.tmp-dev-data"
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
```

Не используйте личную кампанию для destructive-тестов. LAN отключён по умолчанию, включается из UI; для обычного тестирования его не нужно открывать наружу. Не коммитьте data, токены, .env, виртуальные окружения, архивы, модели и пользовательские карты.

## Тестирование

Из корня репозитория:

```powershell
# Backend
cd backend
.venv\Scripts\python -m pytest -q
cd ..

# Frontend
cd frontend
npx tsc -b
npx vitest run
npx oxlint
npm run build
cd ..

# E2E — требуется собранный frontend
cd e2e
npm ci
npx playwright install chromium
npx playwright test
cd ..
```

Тестовый Playwright-сервер использует отдельный порт и временную БД согласно `e2e/playwright.config.ts`. При изменении конфигурации не запускайте тесты на пользовательской базе. Скрипты запуска сейчас ориентированы на Windows; полноценный CI на других системах потребует совместимых путей и проверки.

Обновляйте [TESTING.md](TESTING.md) только фактическими результатами, а [ACCEPTANCE.md](ACCEPTANCE.md) — подтверждённым статусом критериев. Проверяйте права на уровне REST и WS, конкурентные команды, повторные запросы и смену кампании. Тест mobile viewport на localhost не заменяет настоящий HTTP LAN-адрес. Виртуальная калибровка не подтверждает масштаб на реальном столе. Не отмечайте аппаратные сценарии pass без физической проверки.

## Структура

```text
backend/   доменные модели, команды, хранилище, realtime, pytest
frontend/  редактор GM, display, remote, renderer, calibration
shared/    общие геометрические фикстуры
e2e/       сценарии Playwright
assets/    оригинальные демо-карты и оформление
scripts/   запуск, сборка, генератор демо-карт
docs/      архитектура, приёмка, план, ADR, руководства
```

Демо-карты можно пересоздать из корня: `backend\.venv\Scripts\python scripts\make_demo_map.py`. Перед изменением ресурсов проверьте права на их распространение, сохраняя атрибуцию и [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Контроль версий и вклад

- Работайте в тематических ветках и делайте небольшие PR с описанием цели и проверками.
- Внесите необходимые изменения в документацию на русском и английском, если меняется пользовательский сценарий.
- Не помечайте неготовые возможности как доступные или проверенные.
- Не добавляйте AI, полноценный сетевой режим игроков или универсальный редактор сценариев до соответствующих этапов.
- Оригинальный кооперативный режим для двоих (G1) — следующий приоритет после стабилизации M1.

Полезные материалы: [архитектура](ARCHITECTURE.md), [ADR](ADR/), [план](IMPLEMENTATION_PLAN.md), [тестирование](TESTING.md), [приёмка](ACCEPTANCE.md), [обзор аналогов](REFERENCE_ANALYSIS.md).
