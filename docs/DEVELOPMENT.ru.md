# Разработка Tablebound

[Главная](../README.ru.md) · [Руководство пользователя](USER_GUIDE.ru.md) · [Архитектура](ARCHITECTURE.md) · [Тесты](TESTING.md)

Техническая инструкция для работы с исходным кодом.

## Стек

| Слой | Компоненты |
| --- | --- |
| Backend | Python 3.12+ (стенд — 3.14), FastAPI, SQLAlchemy, Pydantic, SQLite, Pillow, segno |
| Frontend | React 19, TypeScript, Vite, Canvas 2D + WebGL2 |
| Desktop | pywebview (системный WebView2), PyInstaller onedir, Inno Setup 7 |
| Проверки | pytest, Vitest, TypeScript, oxlint, Playwright (Chromium и WebKit) |

## Подготовка и запуск (Windows, PowerShell)

```powershell
git clone https://github.com/Crash642/Tablebound.git
cd Tablebound
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # backend\.venv из backend\requirements.lock + сборка frontend
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
```

`setup.ps1` повторно ставит зависимости только при изменении `requirements.lock` и пересобирает интерфейс только при изменении исходников. `start.bat` делает то же для пользователя. Зависимости меняйте вместе с lock-файлами и [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

Горячая перезагрузка: backend запущен через `run.ps1`, во втором терминале:

```powershell
cd frontend
npm run dev    # http://127.0.0.1:5173/, /api и /ws проксируются на 127.0.0.1:8000
```

## Переменные окружения

| Переменная | Назначение |
| --- | --- |
| `TABLETOP_DATA_DIR` | Папка данных. По умолчанию `data\` (из исходников) или `%LOCALAPPDATA%\Tablebound` (установленная программа) |
| `TABLETOP_LAN_HOST` | Адрес LAN-слушателя, по умолчанию `0.0.0.0`. Слушатель запускается только по кнопке в интерфейсе |
| `TABLETOP_LAN_PORT` | Порт LAN-слушателя, по умолчанию `8001` |

| `TABLETOP_AUDIO_DIR` | Папка со звуком «Седьмой ложки» (`active.json` и `packs\`). Если переменная не задана, `run.ps1` берёт `data\sound`, а готовая программа — собственную папку `_internal\sound` |

Для экспериментов используйте отдельную папку данных, например `$env:TABLETOP_DATA_DIR = "$PWD\.tmp-dev-data"`. Не коммитьте данные, базы, `.env`, виртуальные окружения, модели, архивы и отчёты тестов.

## Проверки

```powershell
cd backend;  .venv\Scripts\python -m pytest -q;  cd ..
cd frontend; npx tsc -b; npx vitest run; npx oxlint; npm run build;  cd ..
cd e2e;      npm ci; npx playwright install chromium webkit
npx playwright test -c playwright.config.ts        # проектор и калибровка
npx playwright test -c playwright.v2.config.ts     # мастерская и правила v2
npx playwright test -c playwright.play.config.ts   # прохождения через интерфейс, эмуляция телефонов
npx playwright test -c playwright.lan.config.ts    # телефон по настоящему HTTP LAN-адресу этого компьютера
npx playwright test -c playwright.play.config.ts --browser=webkit   # те же сценарии в движке Safari
```

Каждая конфигурация e2e поднимает свой сервер на своём порту с временной папкой `e2e/.tmp-data/<вид>-<запуск>`. Папки прошлых запусков удаляются при следующем старте. Снимки экрана сценариев сохраняются в `test-results/evidence/` (папка не в git). Что покрывает каждый набор, описано в [TESTING.md](TESTING.md).

## Инструменты

| Команда (из корня) | Что делает |
| --- | --- |
| `backend\.venv\Scripts\python -m tools.corpus.generate [--check]` | Детерминированно генерирует поставляемый корпус `backend/content/library/core`, библиотеку фикстур `backend/tests/fixtures/library/core` (legacy-шаблоны и записи, исключённые из поставки правилами `tools/corpus/shipping.py`) и тестовый набор `backend/tests/fixtures/library/testsets/scifi`; `--check` сравнивает с файлами в git |
| `backend\.venv\Scripts\python -X utf8 tools\balance\campaigns.py [--seeds N] [--companion <шаблон>[,<шаблон>]] [--out f.json] [--table f.json]` | Seeded-прогоны прежних «Ведьм» и «Царства теней» автоигроком для каждого готового героя (соло, с одним или двумя спутниками); `--table` печатает таблицу сохранённого прогона; источник таблиц кампаний в [BALANCE.md](BALANCE.md) |
| `backend\.venv\Scripts\python -X utf8 -m tools.balance.story --out f.json [--strategy story] [--workers 4]` | Таблица «Ведьмы. Седьмая ложка»: каждый герой один, все пары, 12 троек. Отдельный бот, который возвращается к собеседникам, когда история сдвинулась; `--table f.json` печатает сохранённый прогон |
| `backend\.venv\Scripts\python -X utf8 tools\balance\heroes.py [--all] [--seeds N] [--baseline]` | Числа готовых героев и seeded-прогоны тестовой «Чёрной башни» (фикстура) на настоящем движке |
| `backend\.venv\Scripts\python tools\perf\p01_writes.py --out <папка> [--commands N]` | Записи в БД на команду, задержки, рост БД/WAL |
| `backend\.venv\Scripts\python tools\perf\p02_lifecycle.py --out <папка>` | Цикл «сохранить и завершить → перезапуск → продолжить», выход без сохранения, сбой записи, аварийное завершение |
| `backend\.venv\Scripts\python tools\perf\p04_ws.py --out <папка>` | Трафик WebSocket по ролям, задержка, переподключение, проверка утечки секретов |

Скрипты `tools/perf` работают только на временной папке данных.

Встроенные кампании лежат в `backend/content/campaigns/<id>/` и при первом запуске ставятся в новое хранилище. Если новая сборка исправила встроенный контент, `app.store.content_upgrade` обновит его в существующем хранилище. Перед этим делается резервная копия; правки владельца и опубликованные версии сохраняются.

## Локальная модель для производства контента

`tools/llm` — конвейер генерации контента локальной моделью через llama.cpp (`llama-server` на `127.0.0.1`, без внешних API). В приложение он не входит; модели и среда выполнения лежат вне репозитория в `%LOCALAPPDATA%\TableboundLab` (`TABLEBOUND_LAB`), очередь и результаты — в `TableboundLab\work` (`TABLEBOUND_LLM_WORK`). Список моделей, их файлы и лицензии описаны в `tools/llm/models.json`; основная модель — `gemma4-26b-a4b` (выбрана сравнением восьми моделей на задачах T01–T07), другую можно задать `TABLEBOUND_LLM_MODEL` или `--model`. Сервер считается готовым, только когда отвечает именем ожидаемого файла модели; брошенный свой сервер на том же порту останавливается перед запуском.

| Команда (из корня, `backend\.venv\Scripts\python -X utf8 -m tools.llm …`) | Что делает |
| --- | --- |
| `models` / `serve start\|stop\|status [--model M]` | Список моделей; запуск и остановка сервера модели |
| `submit <job.json>` / `work [--detach] [--keep] [--group G]` | Поставить задачу; обработать очередь (в фоне с `--detach`) |
| `status [--json]` / `show <id>` / `cancel <id>` / `retry <id>` / `stop [--now]` | Состояние очереди и задачи; отмена задачи; повтор; остановка обработчика после текущей задачи (`--now` — сразу, прерванная задача вернётся в очередь) |
| `bench run --models a,b` / `bench report` / `bench long --model M` / `bench long-report` | Тестовый набор T01–T07 на каждой модели (таблица, лист иконок и карт в `test-results/llm`); длительный прогон реальной нагрузки и его отчёт |
| `adapt run --source <текст> --campaign <id> --prefix <p.> [--model M]` / `adapt status --campaign <id>` | Поэтапная адаптация текста в кампанию с проверкой, импортом и автопрохождением |
| `adapt canon --source <текст> --campaign <id>` | Только чтение источника и факты канона (этапы a/b) — основа для ручного плана |
| `adapt full --source <текст> --plan <plan.json> --campaign <id> --prefix <p.>` | Полная кампания по готовому плану (`tools/llm/plans/*.json`): канон, план проверяется кодом, затем объекты, враги, сюжет, тексты точек, карты, картинки, значки, сборка, импорт и автопрохождение |
| `mapart submit` / `mapart compose [--campaign …] [--sheet f.png]` | Фоны карт: модель рисует наборы плиток (SVG → PNG, проверка заливки, прозрачности и контраста), код раскладывает их по маске каждой карты и проверяет совпадение (≥ 97 %); PNG и `media/asset_manifest.json` кампании |
| `voice [--campaign …] [--force] [--dry]` | Озвучка точек повествования: Silero TTS v5 (голос aidar) в отдельном окружении TTS, ударения имён, OGG в медиапакет кампании, привязка к sha256 текста (`media/voice_index.json`); модель не входит в репозиторий |

Задача — JSON в `work/queue`: вид (`defs`, `json`, `prose`, `svg_icon`, `map`, `svg_map`, `assemble`, `import_play`), параметры, зависимости и число попыток. Каждый ответ модели проверяется схемой (ограниченная генерация по JSON Schema с перечнями существующих id), проверками каталога, автобалансом и языковыми проверками; при ошибках модель получает список ошибок и правит только их. Принятый результат (`work/out/<id>/result.json`) повторно не генерируется: обработчик после сбоя, остановки или перезапуска продолжает с первой незавершённой задачи. Источник истины для кампании — реестр `work/campaigns/<id>/registry.json` (факты, персонажи, места, принятые id). Сгенерированный контент живёт только в `work/campaigns/<id>` и попадает в игру через импорт пакета после полной проверки движком.

## Звук «Седьмой ложки»

Полный звук кампании — отдельный пакет. В Git он не хранится, потому что занимает около 315 МБ. Без него игра из исходников запускается, но «Седьмая ложка» идёт почти без озвучки.

| Поле | Значение |
| --- | --- |
| Пакет | `a22-73dbabc5` |
| Описание | `packs\a22-73dbabc5\pack.json`, схема `tablebound.sound_pack/1` |
| SHA-256 описания | `eb9c79dff8bfacf7eb4e3cb5ca5cf08e1503bc8487b19aa8e5a9ba3df4a9cd51` (записан в `active.json`) |
| Состав | 1331 общая реплика (1020 разных записей), 236 звуков событий, 18 звуков места, 27 музыкальных дорожек |
| Формат | WAV PCM16, моно, 24 кГц. Имя файла — его SHA-256 |

**Где взять.** Пакет входит в готовую программу, это папка `Tablebound\_internal\sound`. Скопируйте её целиком в `data\sound` рядом с исходниками или укажите путь в `TABLETOP_AUDIO_DIR`. Отдельной загрузки пакета нет.

**Проверка.** Карточка приключения показывает «1331 из 1331». Пакет привязан к тексту истории. Если изменить реплики кампании, игра отложит пакет и напишет причину в журнал. Условия использования записей — в [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Сборка установщика Windows

Нужны Node.js, Inno Setup 7 и отдельное окружение `desktop\.venv`:

```powershell
py -3.14 -m venv desktop\.venv
desktop\.venv\Scripts\python -m pip install -r backend\requirements.lock -r desktop\requirements.txt
powershell -ExecutionPolicy Bypass -File desktop\build.ps1 -Sound data\sound    # без установщика: -SkipInstaller
powershell -ExecutionPolicy Bypass -File desktop\build.ps1 -NoSound              # сборка без полного звука
```

Сборка требует явного выбора: `-Sound <папка с active.json>` или `-NoSound`. Без него она останавливается, чтобы готовая программа не осталась без голосов незаметно.

Каждая сборка получает новый каталог `desktop\build\stage-<дата-время>\`. Параметр `-Stage` задаёт другой, ещё не существующий каталог. Внутри него находятся следующие файлы.

1. Vite собирает клиент в `frontend-dist\`.
2. PyInstaller создаёт `dist\Tablebound\Tablebound.exe`. Переносите всю папку `Tablebound`. Рядом с программой `desktop\start_here.py` кладёт первую страницу игрока `НАЧНИ_ЗДЕСЬ.html`, её текст лежит в `desktop\start_here.html`. Тексты лицензий собираются в `_internal\licenses`.
3. Самотест открывает главное окно и окно проектора с отдельными данными, проверяет WebGL2, каталог и полноту озвучки, затем пишет `selftest-data\selftest.json`. Второй проход делает то же на папке, которую оставила прежняя версия программы (`selftest-earlier\`). Проверка комплекта сопоставляет клиент и отслеживаемые файлы контента с поставкой и записывает `manifest.json`.
4. Inno Setup создаёт `installer\Tablebound-Setup-0.4.0.exe`, если не указан `-SkipInstaller`.

Версия Windows-приложения берётся из `frontend/package.json`. При выпуске сверяйте её с корневой записью `frontend/package-lock.json`, версией FastAPI в `backend/app/main.py` и `AppVersion` в `desktop/installer.iss`. Номера публикаций кампаний независимы от версии приложения.

Установка идёт для пользователя, без прав администратора, в `%LOCALAPPDATA%\Programs\Tablebound`. Данные хранятся в `%LOCALAPPDATA%\Tablebound` и при удалении программы остаются.

Самотест можно запустить и вручную: `Tablebound.exe --selftest [--screen N] [--no-gpu]` (`--no-gpu` включает программный рендер WebView2). Установщик не подписан: SmartScreen предупредит при первом запуске.

## Структура

```text
backend/app/game/     единственный движок правил: каталог, карты, кампании, партия, бой, события, проверка, публикация
backend/app/store/    хранилище формата 2 (tablebound2.db): библиотека, карты, кампании, партии, сохранения, медиа
backend/app/play/     лобби, места, сопряжение телефонов, WebSocket партии, тестовый запуск
backend/app/api/      REST /api/v2/* (мастерская, партии, медиа)
backend/app/services/ настройки, загрузка изображений, LAN-слушатель и брандмауэр, защита Host/Origin, сеанс проектора
backend/content/      встроенные кампании и корпус контента
frontend/src/         app (меню, старт), game (поле, лобби, телефон, ведущий), workshop, settings, calibration, renderer, display
e2e/                  четыре набора Playwright
desktop/              лаунчер, спецификация PyInstaller, установщик
tools/                генератор корпуса, баланс героев, замеры производительности, конвейер локальной модели (llm)
shared/fixtures/      общие эталоны геометрии для TypeScript и Python
docs/                 руководства, архитектура, тесты, баланс, ADR
```

## Иллюстрация меню и карточки кампании (контракт 0.3.2)

Светлая страница главного меню и карточка кампании в каталоге показывают только явно назначенную художественную
иллюстрацию. Выбор сделан в одном месте — `backend/app/store/media.py::menu_picture`:

1. `illustration` текущей сцены сохранения, если партия в эту сцену уже вошла;
2. иначе `cover` кампании;
3. иначе ничего — клиент показывает нейтральную рамку (`frontend/src/app/menu/menu-cover-north.webp`).

Идентификатор засчитывается, только если в медиахранилище есть ассет с `kind: "illustration"`. Фон карты (`kind: "map"`),
миникарта, сетка, маска, туман и снимок поля не подходят никогда; имя кампании не анализируется.

Чтобы встроенная кампания получила обложку:

- положите файл (PNG/WebP/JPEG) в `backend/content/campaigns/<id>/media/`;
- добавьте запись в `backend/content/campaigns/<id>/media/asset_manifest.json` с `"kind": "illustration"`,
  `sha256`, `bytes` и распространяемой лицензией (`original`, CC0, CC-BY…);
- укажите `"cover": "<asset id>"` в `campaign.json` (по желанию `"illustration"` у сцен для превью сохранения в этой сцене).

Контрактный тест: `backend/tests/store/test_menu_save_image.py`. Рамка на странице имеет фиксированное место,
кадрирование — `object-fit: cover`, рекомендуемое соотношение сторон ≈ 1,6:1 (книга) и 16:10 (карточка), от 1200 px по ширине.

## Правила изменений

- Одна реализация на задачу: без параллельных версий, запасных путей и слоёв совместимости. Устаревший код переписывается или удаляется, тесты проверяют текущее согласованное поведение.
- Пользовательский сценарий изменился — обновите руководство на русском и английском.
- Тексты интерфейса — только через `frontend/src/i18n/{ru,en}.json`. Тест не пропускает кириллицу в `.tsx`.
- Аппаратные проверки (проектор, телефон в Wi‑Fi, слабый ПК) не отмечаются пройденными без проверки на реальном оборудовании.
