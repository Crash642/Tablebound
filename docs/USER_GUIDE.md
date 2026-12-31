# Tablebound — user guide

[Home](../README.md) · [First game](players/first-game.md) · [Русское руководство](USER_GUIDE.ru.md)

[Phones](#hero-phones) · [Turns](#playing) · [Saving](#saving) · [GM](players/gm.md) · [Projector](players/table.md) · [Workshop](players/workshop.md) · [Help](#troubleshooting)

> **There is no autosave.** Before you leave, choose **Esc → Save and finish** on the PC. Wait for the book to show your new save.

> **Which edition are you playing?** Check the first map of a new game. The 0.3.3 source on GitHub (8f7b20b) opens «Ведьмы. Седьмая ложка» at the fair. The app version alone may not identify the story edition. If yours starts at a wedding, see [the guide to the newer edition](#if-your-game-starts-at-the-wedding). A saved game can still use an earlier version of the story.

## Install and start

[Run the GitHub source or open an existing Windows app](players/first-game.md#launch). The first run from source needs internet access. After setup, phones connect to the computer over your home network. You can also play on the PC alone without phones or a projector.

## Main menu

- **Start a game** opens the mode picker. Try **Campaign → Without a GM** first. Try «Ведьмы. Седьмая ложка» for your first adventure. «Царство теней» is a separate adventure. The AI option is disabled.
- **Continue game** opens the save shown in the book. Check **Other saves** to find an earlier party. To return to an older story, open its save.
- **Workshop** holds your maps, heroes and adventures. **Settings** covers the language, gameplay, network, sound and projection. Changing the interface language leaves the built-in story text, names and recordings in Russian.
- **Exit** closes the app. When playing in a browser, follow the prompt to close the tab and the launch window. Save first.

## Start a party

Without a game master, the game runs the enemies. You can control several heroes in turn on one PC. [Two phones](players/first-game.md#two-phones) let each player answer privately. In **With a GM**, [the GM](players/gm.md) takes the computer. **Free table** opens [sets you've prepared](players/workshop.md#free-table).

Choose a number of heroes within the adventure's limits. Set the controls, dice, death rules, voiceover, screen and figures. Dice mode is fixed for the session. Each hero takes one seat. The GM doesn't need a seat.

On the participants screen, read the class descriptions. A ready-made hero already has stats. If **Your own hero** is available, enter a name, choose a class and distribute the points within the limits shown. Clear any warnings before selecting **Ready**. Give each hero a distinct name.

### Hero phones

[Connect one device at a time by QR or PIN](players/first-game.md#two-phones). Enable access on a trusted network. Use the address from the invitation on each phone. The launch address on the PC works only on the computer itself.

If the page won't load, check that both devices are on the same home network. A guest network can isolate devices. Check the help beside the invitation. Windows may request separate permission for local network access. Keep the firewall on, keep the invitation private and leave the game off the public internet.

After a disconnection, return to the same tab and check your hero's name. If you closed the tab, reopen the page from the same browser's history. For a replacement device, [reassign the existing heroes](players/first-game.md#take-a-break).

## Playing

### Turns and conversations

Heroes act in order each round. Check your name and marker. Wait for **Your turn**, select a reachable cell on your own map and choose **Move here**. The path must fit your remaining steps. Even with no steps left, you may be able to use an adjacent object.

Select a nearby character and choose **Interact**. Finish the conversation before ending your turn. Check the journal for a missed line or the quest list for your objective. An ordinary conversation, opening a door with a key or picking up an item may need no roll. You can take several simple actions in one turn.

### Items and checks

Open **Hero → Items**. Compare the changes to your stats before choosing **Equip**. If your class can use the item, check your gear afterwards. For a consumable, select **Use** and choose a valid target if prompted. Drinking a simple potion and attempting a risky action with an item can have different costs.

A check decides whether an action succeeds. Look at the dice and bonus shown. For example, with two six-sided dice, 3 and 4 plus a bonus of 2 give 9. That meets a difficulty of 9. Under these rules, double ones always fail and double sixes on a successful attack add 2 damage. Other rulesets may differ.

With digital dice, wait for the result. With physical dice, enter **each face** and confirm. The game rolls for enemies and events. While a check is open, you can't change equipment. Attacks and other checks that spend your action end the turn even on failure. Once a roll goes through, check the log and the next hero's name.

### Combat and abilities

1. Check whose turn it is. In combat, active enemies act after the heroes.
2. Select an enemy on the map. Check the target's name and your weapon's range. If the enemy is too far away, move closer and select it again.
3. Choose an attack or ability. For a support ability, check which hero will benefit. Look at weapon requirements, distance, remaining uses and cooldown. A countdown tells you when you can use an ability again.
4. After the roll, check health and the log. A hit can change the target's condition. Temporary bonuses and penalties expire. Check the character card for the effect and how many turns it lasts. A stun can cost a turn.

### Death and revival

With permanent death, a player can watch the rest of the party. With revival enabled, a living ally must meet the story's conditions and use the available revival action. Attempts are limited. A failed attempt counts. Losing the last living hero ends the game. A lone hero has no ally to bring them back. A disconnection doesn't kill a hero.

### Private information and waiting

The shared display shows the board and public results. Players read personal goals, inventory and private replies on their own devices. Let each player decide what to share. If several heroes use the PC, remember who can see the hero panel.

For a shared message, everyone who sees **Continue** should select it. If one hero is answering, the others listen. “Waiting for” tells you who needs to respond. If someone has dropped out, try reconnecting first. Use **Continue without waiting for the others** only where offered.

### Travelling together

Select the exit. If some heroes are too far away, bring them closer on their turns. Finish combat and active conversations. Check any conditions for leaving. Choose **Travel** or the button naming your destination, such as **Go to «Old bridge»**. If prompted, the others choose **Agree** or **Decline**. A refusal keeps the group in place. After travelling, check the scene name on each screen.

### Saving

Complete the current check or transition, then select **Esc → Save and finish**. Wait for the book and check the time of the save. Leaving without saving loses changes since your last save. When the story ends, select **Save and return to the menu** on the PC if that button appears. [Resume a game or replace a phone](players/first-game.md#take-a-break).

## If your game starts at the wedding

These tips cover the newer edition of «Ведьмы. Седьмая ложка». These options and rules are unavailable in the fair edition. Scene art and recordings depend on your copy. The source archive does not include the full Russian voice pack for the wedding. If your Windows copy includes that pack, a new game shows 1,331 out of 1,331. Older saves may use different recordings. If the adventure card says the voiceover is partial, some lines will appear as text only.

- **Heroes and combat.** Read the new hero cards before choosing. Training fights restrict weapons. If you see “not in a training fight”, pick an available attack. Check the range hint and target's name. A heal that only restores health is unavailable at full health and costs nothing. An ability that also removes a condition may still help an uninjured hero.
- **Group questions.** Check who answers. If anyone may respond, the first answer counts for the party. In a vote everyone picks on their own screen. You can change your selection before submitting. On a shared PC, use **Choose again** if the choice is hidden. **Give your voice. It cannot be changed later** makes your vote final. Until the decision, others see who has voted without seeing the choices. If there's a tie, follow the dice prompt. Read private replies and private check results on your own screen.
- **Connections.** After restarting, select **Turn on** if the notice next to a hero says phone access is off. Reopen the same tab on the phone. You can also use **Esc → QR for a hero phone → Turn on**. If Robin's phone disconnects, give them a moment to return. **Go on without Robin…** skips one vote for this question. **Play from the computer: Robin… → Yes, take to the computer: Robin** hands control of that hero to the PC. Check the name before confirming. To return control to phones, save and reassign the heroes when resuming.
- **Shared display.** [Narration placement and dice appearance](players/table.md#newer-edition) affect presentation only. The defaults are fine for a first session.

## Projector

[Open the map on a separate display](players/table.md#second-screen). Players should see the board without the GM controls. [Choose the window for sound](players/table.md#sound).

### Calibration

[Field size, corners and ruler check](players/table.md#size-and-corners) · [Moving physical figures](players/table.md#miniatures).

## Workshop

[Make a map, a hero and your own adventure](players/workshop.md) · [Share an adventure](players/workshop.md#sharing).

### Try the editor on a copy

[Make a copy](players/workshop.md#try-a-copy), rename it and run the check. A test game leaves your regular saves alone.

The narrator's words run in two lines at the lower edge of the table; a long text turns its pages by itself. If they are in the way, switch off Settings → Game → «Narration text on the projector», or press «Take the narration text off the projector» in the session menu. The voice and the text on the computer and the phones stay.

## Data

- The installed and extracted Windows apps share the same user’s data in `%LOCALAPPDATA%\Tablebound`.
- If you run `start.bat`, look for the `data` folder inside the project folder.

This folder contains the `tablebound2.db` database, local assets and backups under `backups`. Before updating, fully close the game and copy the entire folder somewhere safe. Keep untested copies separate from your working data. Saves may be incompatible across versions. To share an adventure, export it from the Workshop.

## Troubleshooting

[Invitations, movement, waiting, sound and missing saves](players/first-game.md#help) · [Display problems](players/table.md#display-problems).

If the game is already running, switch to its window. If your data came from a newer version, back it up and reopen it in that version. When asking for help, mention how you started, what you selected, what you saw and whether the game was saved. Hide names, links, codes and private answers.

## Check it on your hardware

Play a round before a long session. Try rotating each phone, putting it to sleep and reconnecting to the same hero. Measure the centre and edges of the projected board. Save, fully restart the game and return to the same party.

[First game](players/first-game.md) · [Home](../README.md)
