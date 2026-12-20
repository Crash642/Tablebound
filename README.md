<div align="center">
  <img src="assets/branding/tablebound-cover.jpg" alt="Tablebound: a projected fantasy map, miniatures and dice on a shared table" width="100%">
  <h1>Tablebound</h1>
  <p><strong>Bring your tabletop adventures to life.</strong></p>
  <p>A local game for friends around one table: a shared screen or projector, heroes on phones, real or digital dice.</p>
  <p>
    <a href="README.ru.md"><strong>Русская версия</strong></a> ·
    <a href="docs/USER_GUIDE.md">User guide</a> ·
    <a href="docs/USER_GUIDE.ru.md">Руководство пользователя</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-0.3.2-B68A50?style=flat-square" alt="Version 0.3.2">
    <img src="https://img.shields.io/badge/local--first-offline%20runtime-526B52?style=flat-square" alt="Local-first">
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-526B52?style=flat-square" alt="MIT license"></a>
  </p>
</div>

Tablebound was born as a gift for cozy game nights for two or a small group. The computer shows the shared board, on a monitor or projected onto the table. Each player runs a hero from their phone, or one player plays alone at the computer. One rules engine runs turn-based fights, skill checks, conversations and events. No internet, account or cloud service is needed.

> [!NOTE]
> **Version 0.3.2** adds «Ведьмы. Седьмая ложка» for new games. Existing saves of «Ведьмы» keep their original story. The interface supports English and Russian. The built-in stories and their voice tracks are in Russian.

## Ways to play

| Mode | What it is |
| --- | --- |
| **No Game Master** | A ready-made adventure alone or with friends. Heroes are either on phones (the computer is the shared screen) or all at this computer, with no phone needed. |
| **With a Game Master** | A live GM at the computer runs enemies and events; every player controls a hero from their own phone. |
| **Free table** | Maps and surroundings for your own tabletop game: no story, the table decides. |
| AI adventure | Not available yet: the menu entry is disabled. |

### Adventures

- **«Ведьмы. Седьмая ложка»** takes 1–3 heroes from a village fair to a wedding. Nine locations, a choice of routes and several endings come with Russian dialogue, illustrations and a score that changes with the action.
- **«Царство теней»** adapts Robert E. Howard’s *The Shadow Kingdom*. Explore its maps with optional narrated passages.
- **«Придорожный тракт»** is a free-table setting for up to four heroes. Choose a ready-made hero or create your own.

Without a GM, choose voice or text in party setup. The text stays on screen with either setting. With a GM, the GM reads the story. The menu book shows the last save with its scene illustration, campaign cover or a neutral picture.

## What is inside

| | |
| --- | --- |
| **Turn-based play on a grid** | Movement, doors, items, skill checks, fights, conditions, and death or revival by the rules chosen before the start. |
| **Hero phones** | Join on the home network with a QR code or a 6-digit PIN. A phone shows that hero's actions and turn, inventory, journal and map. |
| **Your choice of dice** | Digital (the computer rolls) or physical: the player enters the faces and the program checks them. |
| **Projector** | Four-corner keystone calibration and a ruler check of the scale; the shared table can open on a second screen. |
| **Workshop** | Your own maps, campaigns, heroes, items and enemies; campaign validation before publishing and a test run. |
| **Saving** | Use «Save and finish» between checks and transitions; continue from the main menu, also with different phones. |
| **Local only** | Campaigns, saves and settings stay on this computer. |

## Your first evening

**Windows 10/11 installer.** Build it with `desktop\build.ps1` (see the [developer guide](docs/DEVELOPMENT.ru.md#сборка-установщика-windows), in Russian) or use a `Tablebound-Setup-0.3.2.exe` someone gave you. It installs without admin rights and needs neither Python nor Node.js.

**From source.** Install [Python 3.12+](https://www.python.org/downloads/) (tick «Add python.exe to PATH») and [Node.js LTS](https://nodejs.org/), then double-click `start.bat`. The first start downloads dependencies and builds the UI, so it needs the internet; after that the program runs offline at `http://127.0.0.1:8000/`.

Then: **Start game → Campaign → choose whether to play with a GM → adventure → party options → heroes → Start game**. For phones, turn on local network access right in the party setup and scan the QR code. Details: [user guide](docs/USER_GUIDE.md).

## Documentation

| For | Read |
| --- | --- |
| Players and GMs | [User guide](docs/USER_GUIDE.md) · [Руководство пользователя](docs/USER_GUIDE.ru.md) (fuller) |
| Developers | [Setup, build, tools](docs/DEVELOPMENT.ru.md) · [Architecture](docs/ARCHITECTURE.md) · [Tests](docs/TESTING.md) · [Balance](docs/BALANCE.md) |
| Design decisions | [ADR](docs/ADR/) |

## For developers

Python / FastAPI / SQLAlchemy / SQLite; React / TypeScript / Vite; Canvas 2D and WebGL2; pywebview + PyInstaller + Inno Setup on Windows. One rules engine (`backend/app/game`), idempotent commands with revisions, role-filtered WebSocket snapshots.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Open
```

## Privacy and limitations

Tablebound is meant for a trusted home network. It is not a server for playing over the internet. The main interface listens on this computer only; phone access is switched on by hand and is off again after a restart. Do not forward ports on your router. A phone sees only its own hero and what the party can see. Game control and calibration are available only on the computer.

## License

The code is [MIT licensed](LICENSE) © 2026 Crash642. The original «Ведьмы» and «Царство теней» use Silero narration marked [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Its noncommercial and attribution requirements also apply when sharing a bundle containing those recordings. See [third-party notices](THIRD_PARTY_NOTICES.md) and [cover credits](assets/branding/README.md).

<div align="center"><strong>See you at the table.</strong></div>
