<div align="center">
  <img src="assets/branding/tablebound-cover.jpg" alt="Tablebound: a projected fantasy map, miniatures and dice on a shared table" width="100%">
  <h1>Tablebound</h1>
  <p><strong>Bring your tabletop adventures to life.</strong></p>
  <p>A local-first tabletop RPG companion for physical tables, projectors and shared adventures.</p>
  <p>
    <a href="README.ru.md"><strong>Русская версия</strong></a> ·
    <a href="docs/USER_GUIDE.md">User guide</a> ·
    <a href="docs/USER_GUIDE.ru.md">Руководство игрока</a>
  </p>
  <p>
    <a href="docs/IMPLEMENTATION_PLAN.md"><img src="https://img.shields.io/badge/stage-M1%20preview-B68A50?style=flat-square" alt="M1 preview"></a>
    <img src="https://img.shields.io/badge/local--first-offline%20runtime-526B52?style=flat-square" alt="Local-first">
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-526B52?style=flat-square" alt="MIT license"></a>
  </p>
</div>

Tablebound turns a simple game night into something a little more magical: lay out the miniatures, open a map, reveal the next room and roll the dice together. It was born as a gift for cozy evenings around a shared table, and it is being built for anyone who enjoys physical tabletop games.

A laptop runs the game; an optional projector places the map onto the table. No camera, tracking hardware, account or cloud service is required. You can also use two windows on a single monitor.

> [!NOTE]
> **Development preview (M1).** The tabletop tools are implemented; hardening and physical projector/phone testing are still in progress. The standalone co-operative adventure and local AI Game Master are future milestones, not ready-to-play features. The current UI is in Russian.

## Choose how to play

| Mode | What it offers | Status |
| --- | --- | --- |
| **Tabletop** | Bring your own tabletop rules, maps, miniatures and a human GM | Available in preview |
| **Adventure for two** | A short original story, two playable heroes, choices and dice checks — no dedicated GM | In development plan (G1) |
| **AI Game Master** | Optional local narration and NPC dialogue, with the game engine checking actions | Planned (M4) |

## What is inside

| | |
| --- | --- |
| **Your table, your scale** | Project maps with four-corner correction, custom square grids, ruler-based calibration and a clean player view. |
| **Explore the unknown** | Reveal rooms with fog of war, move physical or digital miniatures and hide markers until needed. |
| **Tell your story** | Work with multiple scenes, story beats, scripted events and explicit blackout. |
| **Roll your way** | Digital d4–d100 dice on the table, modifiers, secret rolls, saved history and manual results from physical dice. |
| **Stay at the table** | Optional GM phone remote via QR pairing on a trusted local network (experimental until real-device verification). |
| **Keep everything local** | Campaigns, maps and calibration profiles are saved on your own computer. Runtime is designed for offline use after installation. |

### Maps included with the preview

<table>
  <tr>
    <td width="50%" align="center"><img src="assets/demo/crypt.png" alt="Bundled crypt map" width="100%"><br><strong>Crypt</strong></td>
    <td width="50%" align="center"><img src="assets/demo/ruins.png" alt="Bundled ruins map" width="100%"><br><strong>Ruins</strong></td>
  </tr>
</table>

These are original maps bundled with the demo campaign. The cover at the top is concept artwork, not a screenshot or a promise of photorealistic in-game rendering.

## Your first evening

**All you need:** a Windows computer, a modern browser, and optionally a projector or a second screen. Physical dice and miniatures are welcome but not required.

1. Download the source from **Code → Download ZIP** and extract it, or clone this repository.
2. Install [Python 3.12+](https://www.python.org/downloads/) (enable PATH during setup) and [Node.js LTS](https://nodejs.org/). The original development setup used Windows 11, Python 3.14 and Node.js 25; consult the locked dependencies if working with a different version.
3. Double-click `start.bat`. The first run downloads dependencies and builds the local UI, so internet is needed. There is no packaged installer yet.
4. Open **Пульт ведущего** (GM console) and **Игровой экран** (Table display). The demo campaign “Crypt and Ruins” (shown in the UI as «Демо: склеп и руины») is created on first launch.
5. On a single monitor keep both windows side by side. With a projector, use an extended desktop, move the display window to the projector, and double-click to enter full screen. Calibrate with the ruler before using real miniatures.

[Full player guide in English →](docs/USER_GUIDE.md) · [Подробное руководство на русском →](docs/USER_GUIDE.ru.md)

## Where we are going

| Milestone | Focus | Status |
| --- | --- | --- |
| M0 | Geometry, single-monitor prototype, core state | Implemented |
| M1 | Maps, grids, fog, tokens, dice, events and phone remote | Preview / validation |
| G1 | Original one-to-two-player co-op adventure with save/resume | Next |
| M2 | Tactical tools, dynamic effects, sound and animated maps | Planned |
| M3 | Local player clients and modular rules | Planned |
| M4 | Optional AI Game Master using local models (LM Studio / Ollama) | Planned |

The first standalone adventure is meant to be approachable, short and atmospheric, not a massive CRPG. Both people should be able to play as heroes without taking turns being the GM. It must remain playable without internet or AI.

[Detailed roadmap](docs/IMPLEMENTATION_PLAN.md)

## Documentation

| For | Start here |
| --- | --- |
| Players / GM | [English user guide](docs/USER_GUIDE.md) · [Руководство на русском](docs/USER_GUIDE.ru.md) |
| Development | [Developer setup in Russian](docs/DEVELOPMENT.ru.md) · [Architecture](docs/ARCHITECTURE.md) |
| QA | [Acceptance criteria](docs/ACCEPTANCE.md) · [Testing](docs/TESTING.md) |
| Design decisions | [ADRs](docs/ADR/) · [Reference analysis](docs/REFERENCE_ANALYSIS.md) |

Most technical documentation and UI labels are currently in Russian. The README and user guide have full Russian and English variants.

<details>
<summary><strong>Technical overview and developer commands</strong></summary>

Backend: Python, FastAPI, SQLAlchemy, SQLite. Frontend: React, TypeScript, Vite, Canvas 2D and WebGL2. REST commands and role-specific WebSocket updates synchronise the local windows. The projection pipeline converts map pixels to table millimetres and then projector pixels.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
```

With the backend running, use `cd frontend; npm run dev` for hot reload (`http://127.0.0.1:5173/gm`).

Tests from the repository root:

```powershell
cd backend; .venv\Scripts\python -m pytest -q; cd ..
cd frontend; npx tsc -b; npx vitest run; npm run build; cd ..
cd e2e; npm ci; npx playwright install chromium; npx playwright test; cd ..
```

See the [testing documentation](docs/TESTING.md) for recorded results and hardware acceptance. Use a disposable data folder for development tests; user campaigns live in `data/`.

</details>

## Privacy and limitations

Tablebound is for a trusted local setup, not an internet-hosted multi-user service. The GM server starts on loopback; optional LAN access is explicitly enabled and uses HTTP. Do not expose it with router port forwarding. The projector is a trusted display and receives the map and fog mask; it is not a security boundary for untrusted clients. Phone and real-projector acceptance are still pending.

### Known issues

An independent review of M1 (2026-12-15) found defects that are **not fixed yet**. They are scheduled before the G1 adventure is integrated. The ones you may notice:

- **Phone remote over Wi-Fi.** Pairing can succeed while the buttons send nothing: command IDs rely on a browser API that is unavailable on plain-HTTP LAN pages. Use the PC console until this is fixed.
- **Hidden story events** can be revealed to a paired phone through a live notification.
- **Switching the active campaign** while a window is reconnecting can leave that window on the wrong campaign.
- **Fog of war.** A very small fog rectangle on a large map can fail with a server error. If a new fog mask fails to load, the display can keep showing the previous, more revealed mask.

The full list with priorities is in the [implementation plan](docs/IMPLEMENTATION_PLAN.md).

## License

[MIT](LICENSE) © 2026 Crash642. Attribution and third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The project does not include proprietary game rules, characters or published adventures. Cover artwork was generated for Tablebound as a visual concept; see [branding notes](assets/branding/README.md).

<div align="center"><strong>See you around the table.</strong></div>
