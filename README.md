# Tabletop Engine

Local-first приложение для настольных игр с проекцией на стол: калиброванный физический масштаб, чистый вывод на проектор, управление ведущим с ноутбука. Требования — [TABLETOP_ENGINE_SPEC.md](TABLETOP_ENGINE_SPEC.md); архитектура — [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); план — [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md); приёмка — [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md).

Статус: **M0** — прототип одного монитора и математика калибровки. Fog, токены, кубики, события и телефонный пульт появятся в M1.

## Требования

- Windows 10/11 (Linux/macOS не проверялись)
- Python 3.14 (проверено на 3.14.0), Node.js 25 (проверено на 25.2.1)
- Интернет нужен только для установки зависимостей; приложение работает офлайн

## Установка

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.lock
cd frontend; npm ci; npm run build; cd ..
```

Демо-карта `assets/demo/crypt.png` уже в репозитории. Пересоздать её можно командой `backend\.venv\Scripts\python scripts\make_demo_map.py`.

## Запуск

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run.ps1
```

Затем откройте <http://127.0.0.1:8000/gm>. Кнопка «Открыть игровой экран» открывает `/display`: перенесите окно на проектор и сделайте двойной клик, чтобы развернуть на весь экран. Без проектора `/display` работает в соседней вкладке, а превью на `/gm` показывает тот же вывод в 1920×1080 или 1280×720.

Данные хранятся в `data/` (SQLite). Сервер слушает только 127.0.0.1.

Режим разработки с горячей перезагрузкой: запустите backend (`scripts\run.ps1`), а в другом окне выполните `cd frontend; npm run dev` и откройте <http://127.0.0.1:5173/gm>.

## Тесты

```powershell
cd backend; .venv\Scripts\python -m pytest -q; cd ..
cd frontend; npx vitest run; cd ..
cd e2e; npm ci; npx playwright install chromium; npx playwright test; cd ..
```

## Сторонние материалы

Код и демо-карта — оригинальные. Внешние репозитории в `references/` используются только как справочный материал, в сборку не входят и в VCS не хранятся (см. [docs/REFERENCE_ANALYSIS.md](docs/REFERENCE_ANALYSIS.md)).
