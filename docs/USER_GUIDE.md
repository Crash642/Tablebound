# Tablebound — user guide

[Home](../README.md) · [Полное руководство на русском](USER_GUIDE.ru.md)

Tablebound complements a physical tabletop session. A human GM manages the map and events while the group sees the published board. Use your own RPG rules and miniatures. A no-GM co-op adventure for two players is playable at **Play** on the start page (Russian text; not yet playtested by real players): pick turn-based or free mode, choose actions with buttons or keys 1–9, and optionally open the projector window, which receives only the map. Progress is saved after every action; three manual save slots are available. A new game, a restart or a loaded save never lifts a blackout that is on: tick the "show the table" box before starting, or press **Показать стол** (Show table) in the game.

> **M1 development preview:** projector and phone features are implemented but physical hardware acceptance and stability work are pending. Verify the version before relying on it for a live session. The current UI labels are Russian; translations are provided below.

## Install and start

1. Download the repository through **Code → Download ZIP**, extract it, and install [Python](https://www.python.org/downloads/) 3.12+ (add to PATH) and [Node.js](https://nodejs.org/) LTS. The original tested development combination is Windows 11 / Python 3.14 / Node.js 25; check dependency compatibility with your version.
2. Double-click `start.bat`. It downloads dependencies and builds the UI on the first run; internet is required for that step. There is no standalone installer yet.
3. Open `http://127.0.0.1:8000/` if the start page does not open automatically. Click **Пульт ведущего** (GM console) and **Игровой экран** (table display).
4. The bundled demo campaign, Crypt and Ruins (shown in the UI as «Демо: склеп и руины»), is created on first launch. Choose a scene in **Карта** (Map), click **Показать на столе** (Show on table), and explicitly lift blackout if you intend to reveal the board.
5. Try revealing a fog region and rolling digital dice. Close the launcher console to stop the server.

## Set up the board

A single monitor is enough — put the two browser windows side by side. For a real projector, connect it as an extended desktop (Windows Win+P → Extend), move the clean player display to the projector, and double-click for full screen. Follow the manufacturer's installation guidelines; keep the mount stable and ventilation unobstructed.

1. Mark a known rectangle on a flat table and measure width and height in millimetres.
2. Open **Проектор** (Projector). Set table size and output resolution. Use the actual display resolution.
3. Toggle **Показать калибровочную решётку** (Show calibration grid), then drag the four corners to match the physical marks — top-left, top-right, bottom-right, bottom-left.
4. Measure the 100 mm test line and five 25.4 mm cells (127 mm). Acceptance target for the five cells is ±5 mm at the centre and edges.
5. Mark **Проверено линейкой на реальном столе** (Verified with a ruler on a real table) only after physically measuring the result. Save the profile.
6. Re-check whenever the projector position, focus/keystone settings, table surface or output resolution changes. Fit-to-table is convenient for overview maps but does not guarantee true scale.

See the [physical acceptance checklist](ACCEPTANCE.md). Virtual previews cannot prove physical accuracy.

## Run a tabletop session

- Create or select your campaign. Import PNG/JPEG/WebP maps (40 MB maximum; dimension restrictions also apply).
- Set each scene's grid spacing, colour, opacity, origin, snapping and physical cell size. Editor zoom is separate from the table scale.
- Publish a scene deliberately; selecting a working scene alone does not publish it.
- Reveal/hide areas with the fog brush or rectangles, and manage digital tokens. Move physical miniatures manually — the app has no camera or miniature tracking.
- Use **Сюжет** (Story) to prepare stages and events, such as opening a room or publishing a scene. The GM triggers actions from the console.
- Use the explicit blackout button before transitions if necessary.

## Roll dice

On **Кости** (Dice), select a die from d4 to d100, quantity (up to 20), modifier and optional label. A digital roll is calculated by the server, not the animation. Public rolls appear on the board when it is not blacked out; a secret roll is intended for the GM console and authorised GM remote. Avoid giving an untrusted player access to the privileged remote.

For physical dice, tick **Ввести с настоящих кубиков** (Enter from physical dice) and record actual face values. The result is not re-rolled. You can disable the dice animation or change its display duration.

## Experimental phone remote

The phone and PC must use the same trusted local Wi-Fi. In **Телефон** (Phone), explicitly enable LAN access, generate a QR code and open it on the phone. The pairing code is intended to be single-use and valid for 10 minutes. Allow firewall access only for a trusted private network. Do not forward the port from a router or use public Wi-Fi.

Verify blackout, a story action and dice before using the remote at a table. If pairing succeeds but actions fail, or displays disagree, use the PC console instead. Real phone acceptance is pending. Revoke the device and disable LAN when finished. Do not give the GM remote to a player who should not see privileged state.

## Save, move and upgrade

The application automatically saves committed session state. Your `data/` directory holds the database, assets and migration backups. Stop the application entirely before copying the whole directory. Back it up separately before an upgrade, and keep it out of Git. Do not start an older app on a newer database unless using a compatible backup. If an upgrade fails, stop and preserve the original data folder.

## Troubleshooting

| Issue | What to check |
| --- | --- |
| Start page absent | Console output, dependency setup, 127.0.0.1:8000 |
| Table is black | Explicit blackout, published scene, map and current fog-mask loading |
| Scale is wrong | Extended desktop, true-scale mode, output size, corners, ruler |
| Phone actions do not work | Same trusted Wi-Fi, valid pairing, LAN enabled, firewall; fall back to the GM console |
| Map cannot be loaded | Size limit, dimensions, format and file integrity |
| Installation fails offline | First installation needs dependencies downloaded |
| Campaign missing after an update | Stop, preserve data, consult migration errors and backups |

The projection, digital dice and tabletop toolkit are the M1 goals. A finished small cooperative adventure, advanced tactical and atmospheric features, and a local AI GM are planned separately. See the [roadmap](IMPLEMENTATION_PLAN.md). 
