<div align="center">
  <h1>Tablebound</h1>
  <p><strong>Bring your tabletop adventures to life.</strong></p>
  <p>A local game for friends around one table: a shared screen or projector, heroes on phones, real or digital dice.</p>
  <p>
    <a href="README.ru.md"><strong>Русская версия</strong></a> ·
    <a href="docs/players/first-game.md"><strong>First game</strong></a> ·
    <a href="docs/players/first-game.ru.md">Первый вечер</a> ·
    <a href="docs/USER_GUIDE.md">User guide</a> ·
    <a href="docs/USER_GUIDE.ru.md">Руководство пользователя</a>
  </p>
</div>

## Download for Windows

**[Download `Tablebound-Windows-x64.zip`](https://github.com/Crash642/Tablebound/releases/latest/download/Tablebound-Windows-x64.zip)** (about 520 MB) · [Release page and installer](https://github.com/Crash642/Tablebound/releases/latest) · [User guide](docs/USER_GUIDE.md)

1. Download the archive from the link above.
2. Right-click it and choose **Extract All…**
3. Open **`Tablebound.exe`** in the **Tablebound** folder.

**[Start on one PC](docs/players/first-game.md#launch)** · [Use two phones](docs/players/first-game.md#two-phones) · [Set up a projector](docs/players/table.md)

> **There is no autosave.** On the PC choose **Esc → Save and finish**. Wait for the book. [How to resume](docs/players/first-game.md#take-a-break).

<img src="assets/branding/tablebound-cover.jpg" alt="Tablebound: a projected fantasy map, miniatures and dice on a shared table" width="100%">

## Your first evening

All you need is a Windows 10 or 11 PC and a mouse. [Download the game](https://github.com/Crash642/Tablebound/releases/latest/download/Tablebound-Windows-x64.zip), extract the whole archive and open **`Tablebound.exe`**. You can play offline without an account. [Step by step](docs/players/first-game.md#launch).

In the book, choose **Start a game → Campaign → Without a GM**. The game tells the story and runs the enemies. Play solo or keep the shared map on your computer while each player controls a hero from their phone.

> **Coming back to a 0.3.3 game?** In 0.4.0 a new game of «Ведьмы. Седьмая ложка» opens at a wedding. Games that began at the fair go on with the earlier story. [What is new for players](docs/USER_GUIDE.md#seventh-spoon-in-version-040).

## Ways to play

- **[With a GM](docs/players/gm.md)**. The game master describes scenes and runs events on the PC. Each player uses a phone.
- **[Free table](docs/players/workshop.md#free-table)**. Build or import a set of maps and make up the story together.
- **[Workshop](docs/players/workshop.md)**. Create a hero and a map, link two scenes, playtest the adventure and share it with friends.

### Adventures

- **«Ведьмы. Седьмая ложка»**. A folk tale set in the village of Подгорье for a party of 1–3 heroes.
- **«Царство теней»**. An adventure inspired by Robert E. Howard’s *The Shadow Kingdom*.

The interface supports English and Russian. The built-in stories and recordings are in Russian. In the Windows app «Седьмая ложка» has a full cast, music, and sounds for places and events. Without a GM you can choose voiceover or text only.

## What is inside

[Turns, combat and items](docs/USER_GUIDE.md#playing) · [Physical dice and miniatures](docs/players/table.md) · [Troubleshooting](docs/players/first-game.md#help)

## Documentation

| For | Read |
| --- | --- |
| New players | [First game](docs/players/first-game.md) · [Help at the table](docs/players/first-game.md#help) |
| Players and GMs | [User guide](docs/USER_GUIDE.md) · [Руководство пользователя](docs/USER_GUIDE.ru.md) |
| Developers | [Setup, build, tools](docs/DEVELOPMENT.ru.md) · [Architecture](docs/ARCHITECTURE.md) · [Tests](docs/TESTING.md) · [Balance](docs/BALANCE.md) |
| Design decisions | [ADR](docs/ADR/) |

## For developers

To run from source, test or build, see the [developer guide](docs/DEVELOPMENT.ru.md) (in Russian). The full voiceover of «Седьмая ложка» is not stored in Git. It comes with the Windows app.

Python / FastAPI / SQLAlchemy / SQLite, React / TypeScript / Vite, Canvas 2D and WebGL2, pywebview + PyInstaller + Inno Setup on Windows. One rules engine (`backend/app/game`), idempotent commands with revisions, role-filtered WebSocket snapshots.

## Privacy and limitations

Tablebound is meant for a trusted home network. It is not a server for playing over the internet. The main window runs on the PC. Turn phone access back on each time you restart the game. Do not forward ports on your router. Use your phone to control your hero, follow the shared map and read private messages. Use the PC to save the game and calibrate the projector.

## License

The code is [MIT licensed](LICENSE) © 2026 Crash642. The living scenes and voices of «Седьмая ложка» were made with AI models that ran locally and have terms of their own. «Царство теней» uses Silero narration marked [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Its noncommercial and attribution requirements also apply when sharing a bundle containing those recordings. See [third-party notices](THIRD_PARTY_NOTICES.md) and [cover credits](assets/branding/README.md).

<div align="center"><strong>See you at the table.</strong></div>
