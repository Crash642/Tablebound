# Workshop · A path to the bridge

[Home](../../README.md) · [First game](first-game.md) · [Player guide](../USER_GUIDE.md) · [Русский](workshop.ru.md)

[Copy a draft](#try-a-copy) · [Map](#map) · [Hero](#hero) · [Two scenes](#two-scenes) · [Story](#story) · [Playtest](#playtest) · [Sharing](#sharing)

Build a short adventure. A traveller leaves a clearing, finds a lantern and heads for a bridge. You'll need one map, two scenes and a hero. Choose **Workshop** in the book. Everything you create stays on this PC until you share it.

## Try a copy

Under **Campaigns**, find a story you already know. Click **⧉** beside **Open editor**. The tooltip says **Make a copy**. Look for “(copy)” in the name. Give the draft a distinctive name, **Save draft**, then go **To the catalogue**. Check that you see two entries. Editors can reveal later events, so avoid opening a story you're still playing.

For the exercise below, start with a blank map. The sample adventure is one you'll make yourself. The later screenshots show an imported copy with Russian place names.

## Map

1. Choose **Maps and scenes → + Create**. Under **Map properties**, name your map “Pine clearing”. Keep the 12 × 8 grid.
2. In **Layout and placement**, choose **Place entry**. Click the second cell from the left in row four.
3. Choose **Place exit**. Click column 11 in the same row. Leave a clear path between the arrows.
4. Select **Check**, then **Save map**. Return to the catalogue and look for Pine clearing.

![A 12 by 8 board with an entry on the left and an exit on the right. The row between them is clear.](images/map-en.webp)

<details>
<summary>Add an item or a barrier</summary>

Select **Place object → Choose from the catalogue**. Pick an item and click an empty cell. Each extra click places another copy. Switch back to **Select / edit** to inspect the result. Blocked cells prevent movement. After changing obstacles or the size of the map, check that both arrows and the path between them are still usable. Read the list of affected objects before confirming a smaller map.

</details>

## Hero

1. Choose **Game content → Characters → + Create**. In the **Group** and **Type** steps, pick **Characters** and **Ready-made hero**. Use **Next** between steps.
2. Name your traveller “Ash”. Enter “Knows every trail in the valley” as a description. In **Features**, select the warrior class (Воин). Leave the remaining defaults for this exercise.
3. Continue to **Review**. When the check passes, click **Save**. If the card doesn't reopen, check the catalogue for the name before trying again.

## Two scenes

A map is a reusable board. A scene is a place in your adventure with its own events. We'll use the same map for two places.

1. Choose **Campaigns → + Create**. Name it “At the bridge”. For the opening line, try “Someone left a lantern by the bridge.” Players will see it in the catalogue. Choose **Free table** to tell the story yourselves. Select **Go to maps**.
2. In **Maps and transitions**, choose **+ Add map → Add** for Pine clearing. Repeat with the same map. Select the second scene. Change **Instance name** to “Old bridge”. Editing this copy leaves the original library map intact.
3. Check **Start** and **Start point**. You want the first clearing and its entry, `entry1`.
4. Choose **+ Add transition**. Check the direction carefully. Under **From**, set Pine clearing and exit `exit1`. Under **To**, set Old bridge and entry `entry1`. Keep **Both ways** checked if players can return. Choose **with confirmation**.
5. In **Settings → Party → Hero templates**, add Ash. Save the draft. Listing heroes limits the choices offered at setup. Include your custom hero here so the hero travels with the package.

![The start is Сосновая поляна (Pine clearing). Its exit leads to the entry of Старый мост (Old bridge) on the right.](images/link-en.webp)

## Story

Want the game to tell the story? Make a separate copy and choose **Story adventure**. In **Story**, write an outline for yourself. Select the current scene and choose **New story point**. Give players a short line such as “A lantern hangs from the railing.” Choose when it should appear. For a location on the map, mark a reachable cell or area. Walk into it during your test.

Mentioning a lantern in the text won't put one in a hero's bag. If players can pick it up, create an item in **Game content**, connect it to an action or reward and check the hero's inventory. Use **Links** to set up quests, events and other connections. In **Points and filling**, check their placement. To add a fork, create another transition and set its condition. Try the route both with and without meeting that condition.

## Playtest

1. Go to **Check and publish → Run the automatic check**. Use **Open** on each error, make a correction and run the check again. Read the warnings even if there are no errors.
2. Under **Current scene**, choose the clearing. A test starts at the scene selected here, even if the adventure normally starts elsewhere. No test hero? Return to **Settings**, add a hero template or an allowed class, save and check again.
3. Click **Start a test game** once. Wait for the board. The draft runs as a test and won't appear as a regular save in the book. Check the hero, the starting scene and the route to the bridge.

![The check passed on the left. The right column has the scene picker, test button, snapshot and package controls.](images/check-en.webp)

## Free table

Choose **Publish snapshot** and confirm the version. This creates a fixed playable copy **on this PC only**. You can keep editing the draft. Wait for the version number to appear. After editing, run the check and publish another snapshot to make those changes available for new games.

Open **Start a game → Free table**. If it's empty, check the adventure type and whether a snapshot has been published. Select “At the bridge” and **Prepare the game**. Try one hero on the PC. Walk Ash from the entry to the exit and [travel to the next scene](../USER_GUIDE.md#travelling-together). You can choose [a GM](gm.md) or take turns narrating. A blank set leaves the story up to you. A copy of an existing campaign may still contain its events.

## Sharing

1. Under **Check and publish → Export campaign (zip)**, read the package summary. Look for one map and the hero card. Check any omissions before choosing **Download package**.
2. Share the intact ZIP. It carries the adventure materials. Your saved session and computer settings stay on your PC.
3. On the receiving PC, open **Workshop → Import data**. Select the ZIP. Review the contents before you click **Import**. For a name conflict, enter a new name and select **Check again**.
4. Find the imported **draft** in **Campaigns**. Inspect the map, hero and transition. Run the check and publish a local snapshot to play it from the book.

[Home](../../README.md) · [First game](first-game.md) · [Player guide](../USER_GUIDE.md) · [Русский](workshop.ru.md)
