# Tablebound — user guide

[Home](../README.md) · [Полное руководство на русском](USER_GUIDE.ru.md)

Tablebound is a turn-based game for friends around one table. The computer shows the shared board on a monitor or through a projector. Heroes are played from phones or at the computer itself. Nothing needs the internet, an account or a cloud service.

## Install and start

- **Installer:** run `Tablebound-Setup-0.3.3.exe`. It installs per user into `%LOCALAPPDATA%\Programs\Tablebound` without admin rights. The installer is unsigned, so Windows SmartScreen may warn: choose «More info» → «Run anyway».
- **From source:** install Python 3.12+ (tick «Add python.exe to PATH») and Node.js LTS, then double-click `start.bat`. The first start needs the internet to fetch dependencies; after that the app opens at `http://127.0.0.1:8000/`.

Starting the app a second time on the same data shows a message instead of running a second copy.

## Start a party

Select «Ведьмы. Седьмая ложка» to start the new story. **Continue** opens the adventure associated with the save, including the original «Ведьмы». To hear the Russian dialogue, choose voice in a game without a GM. You can always read the lines on screen.

1. Select **Start game**, then **Campaign** for a story or **Free table** for your own game.
   - **No Game Master**: a ready-made adventure, alone or together. In the party options choose phones (the computer is the shared screen) or this computer, which needs no phone.
   - **With a Game Master**: a GM at the computer runs enemies and events; players use their phones.
   - **Free table**: maps and surroundings for your own game, no story.
2. Pick an adventure.
3. **Step 1, party options:** number of heroes, dice (digital or physical, fixed for the whole party), death (permanent or with revival), figures (virtual or physical), and whether to open the shared table on a second screen.
4. **Step 2, heroes and readiness:** take a seat and choose a ready-made hero (recommended ones are marked) or create your own. When every seat is ready, press **Start game**.

### Hero phones

Turn on local network access in the party setup. On the phone, scan the QR code, or open the shown address and type the **6-digit PIN**. The PIN works for 5 minutes; if it has run out, press «QR для телефона героя» («QR for a hero phone») again. The phone takes a seat, picks a hero and presses «Ready». If it cannot connect, open **«Не подключается?»** («Cannot connect?») under the invitation:

- the phone must be on the same Wi‑Fi, not a guest network or mobile data;
- pick the recommended address, not a VPN or virtual adapter;
- **Allow in firewall** adds a private-network rule;
- a Wi‑Fi marked «Public» in Windows can be switched to «Private».

**A lost, broken or replaced phone.** Save and finish the party, press **Continue**, then **Connect the phones anew**. The old phones and codes stop working, and a new phone takes an existing hero with everything they carry. With a Game Master, the GM plays the heroes without a phone.

## Playing

- **Turns.** Heroes act in the order fixed in the lobby, then the active enemies.
  - A hero moves and takes any number of simple actions: doors, items, talk.
  - A **check** (an attack, picking a lock, a risky answer) ends the turn whatever the result.
- **Dice.** A check is two six-sided dice plus the hero's bonus; the sum must reach the difficulty. Two ones always fail, even when the bonus would be enough; two sixes in a successful attack add 2 damage. With digital dice the computer rolls and everybody sees it: the dice land on the shared map first, then health changes and the story is told. With physical dice the player enters the faces they rolled. Enemies and events always roll digitally.
- **Revival.** In «Ведьмы. Седьмая ложка», with revival enabled, the party carries fallen allies with attempts left to the courtyard well. Stand beside the body at the well and choose the call. A failed check also spends the attempt. The last living hero falling ends the game.
- **Saving.** There is no autosave. Open the session menu (**Esc**) and choose **Save and finish**; continue later from the main menu, also with different phones. Progress after the last save is lost when you quit without saving. **Back** in the browser, on a mouse or on a phone opens the session menu and loses nothing. Closing the program window in the middle of a party asks first.

**Sound.** The quiet campfire and lake in the main menu follow «Ambience» in Settings → Sound; the click of the menu follows «Sound effects».

## Projector

Settings → Projector walks through four steps:

1. Open the game screen on the projector and take its resolution.
2. Measure the table rectangle in millimetres.
3. Drag the four coloured corners onto the corners of the rectangle.
4. Check it with a ruler: «100 mm» and five cells «127 mm» must match within ±5 mm at the centre and at every edge. Then tick «Checked with a ruler».

Settings → Game → «Correct the table window for the projector» warps the shared table with this profile. The board is fitted into the calibrated rectangle. Cells match physical miniatures only when the table and the map have the same proportions.

The narrator's words run in two lines at the lower edge of the table; a long text turns its pages by itself. If they are in the way, switch off Settings → Game → «Narration text on the projector», or press «Take the narration text off the projector» in the session menu. The voice and the text on the computer and the phones stay.

## Data

| Started as | Data folder |
| --- | --- |
| Installed app | `%LOCALAPPDATA%\Tablebound` |
| From source | `data\` in the project folder |

Campaigns, saves and settings are in `tablebound2.db`, with backups in `backups\`. Uninstalling keeps the data. To move to another PC, close the app and copy the whole data folder.

## Check it on your hardware

Automated tests cover the maths and the browser interface. They do not replace real devices. Before a serious game:

- **Projector:** ±5 mm at the centre and edges.
- **Each phone:** connects by QR and by PIN, plays a turn, and reconnects after Wi‑Fi is off for 10–20 s.
- **iPhone Safari:** the same, plus rotation and returning from the background.
- **Low-end PC:** the first scenes of «Ведьмы. Седьмая ложка» with the voice-over on, then save and continue; turns without noticeable delay.
