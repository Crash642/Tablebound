# Tablebound

**A local-first projection engine for tabletop role-playing games.** The game master prepares and runs the session on a laptop; a projector shows the map on the physical table at true scale: fog of war, tokens, scripted story events and dice. Without a projector it runs in a second window on the same monitor.

Everything runs on one computer. There is no account, no cloud service, no telemetry, and the internet is needed only to install dependencies. Phones on the same Wi-Fi can be paired as remote controls; this is off by default.

> **Status: M1 (MVP) complete.** The GM tools, projection, fog, story events, dice and phone remote are implemented and covered by automated tests. Calibration is verified only against **virtual** displays so far: accuracy on a real projector still has to be checked by hand ([checklist](docs/ACCEPTANCE.md)). The UI is currently in Russian.

Русская версия: [README.ru.md](README.ru.md).

## Features

- **Projector calibration.** Four-corner keystone correction (homography) with true physical scale: a grid cell is 25.4 mm (1 inch) or any size you choose. Profiles are saved per projector setup. Marking a profile as "checked with a ruler" is a deliberate manual step.
- **Maps and grid.** Upload your own PNG, JPEG or WebP maps. Each scene has its own square grid (cell size, colour, opacity, snapping), which you can calibrate by dragging over one cell.
- **Fog of war.** Brush, rectangle and named regions, with up to 50 undo steps. Masks are stored on the server and survive restarts.
- **Tokens.** Physical size in millimetres, labels, and hidden tokens that only the GM sees.
- **Ruler.** Measures in cells, game units and centimetres.
- **Story engine.** Beats and events such as "reveal the hall", "show the enemy", "switch scene" and "black out the table". Every event fires exactly once, even if a click is retried.
- **Dice.** d4 to d100 with count and modifier, public or secret rolls, and manual entry for physical dice. The server decides every result; the table animation only presents it, and reloading a page never replays old rolls.
- **Instant blackout.** It can only be lifted explicitly; story events never lift it.
- **Phone remote.** Pair a phone by a one-time QR code to control blackout, beats, events and dice. Devices can be revoked at any time. A phone never gets GM rights.
- **Campaigns.** Several campaigns, a demo campaign generated on first launch, and automatic database backups before upgrades.

## Quick start (Windows)

1. Install **Python 3.12+** from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH") and **Node.js LTS** from [nodejs.org](https://nodejs.org/).
2. Double-click **`start.bat`**. The first run downloads dependencies and builds the UI, which takes a few minutes. After that, startup takes seconds and works offline.
3. A browser opens the start page:
   - **GM console** (`/gm`): maps, fog, tokens, story, dice, projector setup, phone pairing.
   - **Table display** (`/display`): drag this window to the projector and double-click it for full screen.
4. To stop the app, close the `start.bat` console window.

User data (database, uploaded maps and backups) lives in `data/`. Copy that folder to move your campaigns to another computer.

Tested on Windows 11 with Python 3.14 and Node.js 25. The backend and frontend are cross-platform, but the launch scripts are PowerShell or batch files.

## Architecture

```
 GM browser (/gm) ──REST commands──▶ ┌────────────────────────────┐ ◀── phone (/remote)
        ▲                            │  FastAPI server            │     LAN listener, paired
        │ full state (WebSocket)     │  · command log + snapshot  │     device token, limited
        │                            │  · SQLite (data/)          │     "remote" view
 Display (/display) ◀── public state │  · fog masks, dice RNG     │
   WebGL2 warp to projector          └────────────────────────────┘
```

- **The server is the single source of truth.** Every change is a command with a client-generated ID. The command and the new state snapshot are written in one SQLite transaction, under a monotonically increasing revision. A retried command returns the stored result instead of running twice; reusing an ID with a different payload is rejected.
- **Role-based views.** The GM receives the full state. The display receives a public DTO: unpublished scenes, hidden tokens, story notes and secret rolls are removed **on the server**. Phones receive their own restricted view.
- **Ordered real-time updates.** Commands are applied and broadcast under a single lock. Each WebSocket connection has its own send queue, and clients drop snapshots older than the one they already have.
- **Coordinate pipeline.** Map pixels go to table millimetres through an affine placement, then to projector pixels through a 4-point homography (DLT). The output is letterboxed when the window resolution differs from the calibrated one. The same geometry is implemented in TypeScript and Python and checked against shared fixtures.
- **Fog** is a versioned greyscale mask in map space, served to the display as an RGBA overlay.
- **Security.** The GM API listens on `127.0.0.1` only. Host and Origin checks block DNS rebinding and cross-site requests. The LAN listener for phones starts only when the GM enables it. Pairing codes expire after 10 minutes; the database stores only hashes of codes and device tokens, and tokens never appear in URLs.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the architecture decision records in [docs/ADR/](docs/ADR/).

| Layer | Stack |
|---|---|
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Pydantic 2, Pillow, segno |
| Frontend | React 19, TypeScript, Vite, Canvas 2D + WebGL2 |
| Tests | pytest, vitest, Playwright |

```
backend/   FastAPI app (domain, services, storage, realtime) and pytest suites
frontend/  React UI: gm/, display/, remote/, renderer/, calibration/
shared/    geometry fixtures shared by the Python and TypeScript tests
e2e/       Playwright end-to-end tests
scripts/   setup.ps1, run.ps1, demo map generator
docs/      architecture, ADRs, plan, acceptance, testing
```

## Development

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # venv, pip install, npm ci, build (idempotent)
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open  # server on http://127.0.0.1:8000
```

For hot reload, run `run.ps1`, then `cd frontend; npm run dev` and open <http://127.0.0.1:5173/gm>.

| Environment variable | Meaning |
|---|---|
| `TABLETOP_DATA_DIR` | data directory (default `data/`) |
| `TABLETOP_LAN_HOST`, `TABLETOP_LAN_PORT` | phone listener address (default `0.0.0.0:8001`; started only from the UI) |

## Testing

```powershell
cd backend;  .venv\Scripts\python -m pytest -q; cd ..
cd frontend; npx tsc -b; npx vitest run; npx oxlint; npm run build; cd ..
cd e2e;      npm ci; npx playwright install chromium; npx playwright test; cd ..
```

Current results: 97 backend tests, 58 frontend unit tests and 8 Playwright end-to-end tests, all passing. They cover concurrency and retries, privacy of the display and phone views, pairing and revocation, cross-site protection, calibration under different DPRs, aspect ratios and extreme keystone, and the full GM → table flow with pixel checks. The end-to-end tests fail if the app requests any address other than the local machine. See [docs/TESTING.md](docs/TESTING.md) for the inventory and for what still needs real hardware.

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| M0 | Calibration geometry, single-monitor prototype, state and command model | ✅ done |
| M1 | MVP: campaigns, maps and grid, fog, tokens, story engine, dice, phone remote | ✅ done (needs physical projector check) |
| G1 | Original co-op adventure for two players at one computer: rules, scenario format with validation, 4 scenes, save slots | next ([plan](docs/IMPLEMENTATION_PLAN.md)) |
| M2 | Tactical and atmosphere features: hex grid, areas of effect, initiative and rounds, video maps, weather layers, dynamic light, music | planned |
| M3 | Local multiplayer: players join from phones with GM approval, character sheets, campaign export and import, rules plugins | planned |
| M4 | Optional AI assistant via local models (LM Studio, Ollama); the app always works without AI | planned |

Out of scope: cameras, computer vision and automatic recognition of physical objects.

Known limitations: a trusted display receives the full map image with the fog applied as an overlay; the phone connection uses plain HTTP on the local network; Python and Node.js must be installed (no packaged installer yet); there are no hex grids and no polygon regions yet. See the full list in [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md).

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ADR/](docs/ADR/): architecture and decisions
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): milestones, technical debt and the G1 plan
- [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md): acceptance criteria status and the physical projector checklist
- [docs/TESTING.md](docs/TESTING.md): test inventory and results
- [docs/REFERENCE_ANALYSIS.md](docs/REFERENCE_ANALYSIS.md): projects studied for ideas

Project documentation other than the READMEs is written in Russian.

## License

[MIT](LICENSE) © 2026 Crash642. Third-party components and their licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Code, demo maps and demo story are original. No code was taken from the reference projects; GPL-licensed projects were studied for concepts only.
