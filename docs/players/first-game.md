# Your first evening with Tablebound

[Home](../../README.md) · [Player guide](../USER_GUIDE.md) · [Русский](first-game.ru.md)

You can play on one PC or use it as the shared board while each player controls a hero from their phone. The menus are available in English and Russian. The built-in stories and recordings are in Russian.

[Launch](#launch) · [One PC](#one-pc) · [Two phones](#two-phones) · [First turn](#first-turn) · [Take a break](#take-a-break) · [Projector](#projector) · [Help](#help)

> **Before you stop**, open **Menu (Esc) → Save and finish** on the PC. There is no autosave.

> **Which edition are you playing?** Check the first map of a new game. The 0.3.3 source on GitHub (8f7b20b) opens «Ведьмы. Седьмая ложка» at the fair. The app version alone may not identify the story edition. If yours starts at a wedding, see [the guide to the newer edition](../USER_GUIDE.md#if-your-game-starts-at-the-wedding). A saved game can still use an earlier version of the story.

## Launch

**Starting from GitHub?** You need a Windows 10 or 11 PC, a mouse and a browser. The repository contains the source. You can run it without opening a code editor.

1. On the [project page](https://github.com/Crash642/Tablebound), choose **Code → Download ZIP**. In File Explorer, select **Extract All**. Open the folder containing `README.md` and `start.bat`.
2. Install [Python 3.12 or later](https://www.python.org/downloads/) and [Node.js LTS](https://nodejs.org/). If the Python installer offers **Add python.exe to PATH**, select it.
3. Double-click **`start.bat`**. The first run needs internet access and can take a few minutes. Give it time before opening anything again. Leave the launch window open while you play. If setup finishes and your browser hasn't opened, go to [the game on this PC](http://127.0.0.1:8000/).
4. Wait for the open book. Next time, use the same file in the same folder. You can put a shortcut to it on your desktop.

<details>
<summary>I already have the Windows app</summary>

If Tablebound is installed, open **Tablebound** from the Start menu. If the game came in a ZIP, extract the entire archive. In File Explorer, open the **Tablebound** folder and double-click **Tablebound.exe**. Keep the files together. The Windows app needs neither Python nor Node.js.

If Microsoft Edge WebView2 Runtime is missing, install the [Evergreen Standalone Installer for x64](https://developer.microsoft.com/microsoft-edge/webview2/) and open the game again. Preparing the book can take a few minutes the first time.

If you're unsure where the file came from or Windows warns you about an unknown publisher, stop and check with whoever provided it. Keep Windows protection on.

</details>

**Seeing Russian menus?** Choose **Настройки → Общие → Язык → English**. Close Settings. Look for **Start a game** on the right. Names on hero cards, place names and story choices can still appear in Russian.

![The open book before the first save. Start a game is at the top of the right page.](images/menu-en.webp)

**On the PC**, choose **Start a game → Campaign → Without a GM**. The game tells the story and runs the enemies. Select **«Ведьмы. Седьмая ложка» → Prepare the game**.

Try **Digital dice**, **Virtual** figures and **Monitor**. For shared narration, choose **Play the voiceover** or **Text only**. The adventure card shows how many lines have recordings. If a line has no recording, read it on screen. Check **Hero death** before you start. Even with revival enabled, a fallen hero needs a living companion.

## One PC

1. Leave the number of heroes at one and choose **On this computer**.
2. Select **Next: participants**. Click **Choose** on a hero card, enter a name and select **Ready**.
3. When you see “1 of 1 ready”, select **Start the game**. Move on to your [first turn](#first-turn).

You can control several heroes on one PC. Set the number before you go to participants and fill every seat. Switch heroes in the right panel. Only the hero whose turn it is can act.

## Two phones

First [launch the game](#launch) and reach **Prepare the game**. Connect both phones to the same home network as the PC. The PC can use a cable to the same router. Each phone only needs a browser.

1. **On the PC**, set the number of heroes to two. Choose **From phones → Next: participants**. Check that you have two seats.
2. Under **Phones over the local network**, select **Turn on**, then **QR for a hero phone**.
3. **On the first phone**, scan the code on the PC. Open the link. If the Player phone form appears, tap **Connect**. Under the first seat, tap **Take the seat**.
4. **On the PC**, select **QR for a hero phone** again. **On the second phone**, open the new invitation and take the second seat. Keep the first phone connected.
5. **On each phone**, choose a hero, enter a different name for each hero and tap **Ready**.
6. **On the PC**, wait for “2 of 2 ready” and select **Start the game**. Watch the board on the PC and choose actions on your phones.

**No camera?** Enter the full address shown under **Without the QR** in your phone browser. Type the six digits into **PIN or pairing code** and tap **Connect**. A PIN works once and expires after five minutes. Generate another invitation if needed.

<details>
<summary>Where to find the code on the PC and enter it on the phone</summary>

The address and codes in this example are covered. Use the invitation on your PC. Keep it private.

![On the PC, the PIN sits below the square and the manual address appears further down.](images/invite-en.webp)

<img src="images/phone-en.webp" width="240" alt="On the phone the first field takes the PIN, the second takes a device name. Connect is below.">

</details>

**For example**, Sam could pick a warrior (Воин) and Robin a guardian (Страж). Look for the class on each card. Leave **Monitor** selected if you're sharing a single screen. The example below uses a second display.

![Party settings for two heroes controlled from phones, with a separate display for the map. Next: participants is at the bottom right.](images/options-en.webp)

## First turn

1. Read the opening lines. Select **Continue** on your screen when prompted. The name after “Waiting for” tells you who still needs to respond.
2. When you see **Your turn**, pick an empty blue cell on the small map on the right, or on your phone if you're using one. Select **Move here**. Your marker moves and the number of steps left drops.
3. Walk up to a character. Select them and choose **Interact**. Pick your own reply. Choose **Finish** to leave the conversation when that option appears.
4. If it's still your turn, choose **End turn**. Look for the next hero's name or a new round number. If the game already passed the turn, your partner can act right away.

<img src="images/move-en.webp" width="278" alt="Sam's phone after selecting an empty cell. Move here appears below the map. The short line above the actions opens the panel.">

**Asked to roll?** With digital dice, wait for the result. With physical dice, enter each face separately. If you rolled 3 and 4, enter 3 and 4. The game adds your bonus. Check whose turn it is after the roll.

[Combat and abilities](../USER_GUIDE.md#combat-and-abilities) · [Travel as a group](../USER_GUIDE.md#travelling-together) · [Why is everyone waiting?](#help)

## Take a break

**Tonight.** On the PC select **Esc → Save and finish**. If a check or transition is in progress, complete it first. Wait for the book and check the names and save time. You can now close the app. If you started via `start.bat`, close the launch window too.

**Next time.** Launch the same copy of the game on the same PC under the same Windows account.

1. If you use phones, open **Settings → General** and turn phone access back on **before resuming**. Access switches off when the app restarts. In the fair edition the switch may be missing during a session.
2. Select **Continue game** in the book. For a different save, check **Other saves**. Choose **From phones** or **On this computer**. Choosing the PC disconnects the phones from their heroes.

If the recap appears, check the names, location and round. If you've opened the wrong save and haven't made any changes, choose **Esc → Exit without saving**. In the book, choose **Other saves**.

Return to the same browser tabs on the phones. If a tab is closed, reopen the game page from the history of the same browser. Look for your hero’s name. If this fails, save the open session and return to the book. To replace a phone or restore a lost pairing, choose **Connect the phones anew** when resuming, create fresh invitations and take the existing heroes. You keep their progress.

## Projector

This step is optional. Connect the projector as a second display. Press **Win + P → Extend** in Windows. Choose **Projector / TV** during setup or **Menu (Esc) → Open the table display** during play. Drag just the map window to the second screen. Double-click for full screen. The table should show a map with no controls.

[Align the board, measure cells and place miniatures](table.md) · [Back to the first turn](#first-turn)

## Help

| What happened? | What to try and what to look for |
| --- | --- |
| No book | Once setup finishes, open [the local page](http://127.0.0.1:8000/). If setup failed, check both programs in [step 2](#launch). |
| No invitation | Choose phone control, go to participants and turn on phone access. Select **QR for a hero phone**. A square code should appear. |
| The second phone can't join | Check that you have two seats. Issue a fresh invitation, take the empty seat, choose a hero, enter a name and tap **Ready**. The PC shows “2 of 2 ready” once **both** players have tapped **Ready**. |
| The phone can't open the page | Open the connection help beside the invitation. Check [your network](../USER_GUIDE.md#hero-phones) and the address from your game. Look for the connection form. |
| No move button | On your turn, tap an empty blue cell and expand the bottom panel using the short handle. Look for **Move here**. |
| Everyone has read the text | Look for the name after “Waiting for”. That person should respond on their screen. With a GM, [check the requests](gm.md). |
| We can't leave | Bring any stragglers to the exit. Once someone proposes [travel](../USER_GUIDE.md#travelling-together), check the other screens for a prompt. |
| No sound | In **Settings → Sound**, choose the game window on this computer. Check the volume and listen for the next shared line. [More on sound](table.md#sound). |
| The table shows menus, a black screen or a skewed map | [Check the second window, blackout and corners](table.md#display-problems). |
| Where's last night's game? | Start the same copy and check **Other saves**. [How to resume](#take-a-break). |

[Back to the top](#your-first-evening-with-tablebound) · [Player guide](../USER_GUIDE.md) · [Build an adventure](workshop.md) · [Home](../../README.md)
