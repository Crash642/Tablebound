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
    <img src="https://img.shields.io/badge/version-0.3.0-B68A50?style=flat-square" alt="Version 0.3.0">
    <img src="https://img.shields.io/badge/local--first-offline%20runtime-526B52?style=flat-square" alt="Local-first">
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-526B52?style=flat-square" alt="MIT license"></a>
  </p>
</div>

Tablebound was born as a gift for cozy game nights for two or a small group. The computer shows the shared board, on a monitor or projected onto the table. Each player runs a hero from their phone, or one player plays alone at the computer. One rules engine runs turn-based fights, skill checks, conversations and events. No internet, account or cloud service is needed.

> [!NOTE]
> **Version 0.3.0.** The two built-in campaigns can be played from start to finish. Automated tests and interface runs check this. A real projector, a phone on home Wi‑Fi and a low-end PC are checked by hand with the checklist in the [user guide](docs/USER_GUIDE.md#check-it-on-your-hardware). Those results depend on the hardware. The interface is in Russian and English; the built-in adventures are in Russian.

## Ways to play

| Mode | What it is |
| --- | --- |
| **No Game Master** | A ready-made adventure alone or with friends. Heroes are either on phones (the computer is the shared screen) or all at this computer, with no phone needed. |
| **With a Game Master** | A live GM at the computer runs enemies and events; every player controls a hero from their own phone. |
| **Free table** | Maps and surroundings for your own tabletop game: no story, the table decides. |
| AI adventure | Not available yet: the menu entry is disabled. |

Built-in campaigns: «Ведьмы» (after O. Somov's «Киевские ведьмы», 1833) and «Царство теней» (after R. E. Howard's «The Shadow Kingdom», 1929), both public domain, adapted with a local model. Each has its own map backgrounds and a voiced narrator (the text is always shown too). The free-table set «Придорожный тракт» takes up to 4 heroes. Each offers ten ready-made heroes, and you can also create your own.

## What is inside

| | |
| --- | --- |
| **Turn-based play on a grid** | Movement, doors, items, skill checks, fights, conditions, and death or revival by the rules chosen before the start. |
| **Hero phones** | Join on the home network with a QR code or a 6-digit PIN. A phone shows that hero's actions and turn, inventory, journal and map. |
| **Your choice of dice** | Digital (the computer rolls) or physical: the player enters the faces and the program checks them. |
| **Projector** | Four-corner keystone calibration and a ruler check of the scale; the shared table can open on a second screen. |
| **Workshop** | Your own maps, campaigns, heroes, items and enemies; campaign validation before publishing and a test run. |
| **Saving** | «Save and finish» at any time; continue from the main menu, also with different phones. |
| **Local only** | Campaigns, saves and settings stay on this computer. |

## Your first evening

**Windows 10/11 installer.** Build it with `desktop\build.ps1` (see the [developer guide](docs/DEVELOPMENT.ru.md#сборка-установщика-windows), in Russian) or use a `Tablebound-Setup-0.3.0.exe` someone gave you. It installs without admin rights and needs neither Python nor Node.js.

**From source.** Install [Python 3.12+](https://www.python.org/downloads/) (tick «Add python.exe to PATH») and [Node.js LTS](https://nodejs.org/), then double-click `start.bat`. The first start downloads dependencies and builds the UI, so it needs the internet; after that the program runs offline at `http://127.0.0.1:8000/`.

Then: **Start game → mode → adventure → party options → heroes → Start game**. For phones, turn on local network access right in the party setup and scan the QR code. Details: [user guide](docs/USER_GUIDE.md).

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

[MIT](LICENSE) © 2026 Crash642. Third-party licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The project ships no closed rules, characters or published adventures of other tabletop products. The cover is concept art, not a screenshot; [artwork notes](assets/branding/README.md).

<div align="center"><strong>See you at the table.</strong></div>
