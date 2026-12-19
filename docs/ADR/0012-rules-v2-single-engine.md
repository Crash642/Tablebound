# ADR-0012 — Rules v2: one spatial turn-based engine replaces the G1 node prototype

Status: accepted (owner decision 17.12.2026, product decisions v11 §47). Supersedes ADR-0008 (adventure engine G1),
the saves part of ADR-0002/0004 (slots, quick save, autosave) and the "no map on the phone / group at one PC" parts of ADR-0011.
Numbers (dice, targets, formulas) are **research candidates**, not approved balance.

## 1. Decision

TABLEBOUND has exactly one game engine: `backend/app/game/`. Every mode (GM, no-GM group, solo PC, free table,
editor test) and every producer (manual forms, procedural generator, AI preparation, import, simulations) uses the same
typed contracts and the same pure command reducer. The G1 node engine (`app/adventure/`), its scenarios, the 2-hero / 3-stat
limits, the save slots / quick save / autosave and the prototype schema reader are removed from the current game.
No migration of prototype data: a new storage file is created; an old prototype database is detected and left untouched.

Reused (adapted): command idempotency + revisions (ADR-0002 idea), server dice authority (ADR-0007), pinned immutable
published versions, reachability analysis ideas, privacy/blind discipline, LAN pairing/roles (ADR-0005), instance lock and
backups (ADR-0004), projection calibration, packaging (ADR-0010).

## 2. Levels (never mixed)

1. **Definition** — `game/catalog.py`: stable id + version, unique human name (normalized: NFKC, casefold, whitespace,
   dashes, ё→е), kind, typed mechanics. Tags/sets/names never create mechanics. Status: supported / research_candidate /
   needs_mechanic / invalid; only `supported` enters launchable content.
2. **Prepared map** — `game/world.py::MapDef`: grid (optional), one static blocked mask (`#`), entry/exit/spawn points,
   regions (desired placement areas, trigger areas), base objects. No story.
3. **Campaign** — `world.Campaign` draft → `world.CampaignVersion` immutable local publication: scene instances of maps,
   transitions, story layer, quests/motives, event pools (resolved and shuffled at publish), resolved container contents,
   pinned definition snapshots, ruleset id+version, seed, validation report. Library edits never change a published version.
4. **Playthrough** — `game/state.py`: own id, pinned campaign version, heroes, positions, queue, statuses, inventory,
   world object states, event pool cursors, quests, flags, explored cells, RNG counter. Two playthroughs never share progress.
5. **Editor test** — a playthrough with `test=True`, created only from the Workshop, allows debug commands, never saved,
   never listed in the launch menu.

## 3. Turn and check rules (from the master task §3; values from the ruleset)

- Fixed hero order chosen in the lobby; in combat all heroes in that order, then active enemies one by one.
- A hero turn: movement up to the derived movement value (server-validated path, mask, occupancy, closed doors),
  any number of simple actions (open an unlocked door, take an item, use a consumable without risk, equip outside a pending check,
  ordinary talk). A **meaningful check** (attack, pick lock, force, disarm, risky dialogue option, stun exit…) ends the turn
  exactly once whatever the result. Voluntary `end_turn`. A prepared interrupt (trap, event op `end_turn`) can end it.
- Three action classes: simple (no roll) / availability condition (stat, item, state — no roll) / check (roll).
- Dice: one mode for all heroes fixed at start: digital (server RNG) or physical (player enters faces; server validates
  range and the pending check context, one result only). Enemies and system/event checks are always digital.
- While a check is pending: no item use, no equipment change, no other command for that hero.
- Statuses: one temporary buff per character (a new successful buff replaces any old one, the old never returns);
  debuffs coexist by canonical type; same canonical type → one instance, replaced only by higher potency, or equal potency with
  longer duration; weaker never removes/shortens a stronger one. Permanent class/gear properties and instant effects do not use the
  buff slot. Stun: at the start of the stunned character's turn an exit check is made; success removes it **and spends the turn**.
  Control immunity after a control ends and a cap on control duration prevent chain locks.
- Death: permadeath by default; lenient mode (chosen before start) allows N revive attempts per hero via a prepared condition +
  check. Disconnect never kills or reassigns a hero.
  Audit F07 (2026-12-19): the prepared condition is a flag set by an authored event — `revive_ready.<hero>`,
  `revive_ready.scene.<scene>` (only on that scene) or `revive_ready`; the shipped campaigns set the scene flag once on
  entering a sacred/safe place (a `scene_enter` trigger conditioned on `death_mode.lenient`, which the engine sets at the
  start of a lenient game). A living ally next to the body rolls the ruleset check; the flag and one attempt are spent
  together whatever the roll. In lenient mode the fallen with attempts left travel with the party, so the body reaches
  the authorised place. Owner decision: when no hero is left alive — solo or group — the game ends in defeat; a lone hero
  is never revived. Views carry `revive: {available, possible, reason, attempts_left}` on every hero.
- Stand-off (audit F08): combat holds the party only while an engaged enemy can fight — some hero can reach it or strike it,
  or it can reach or strike a hero, counting doors and other changeable blockers as passable and ranges as pure distances
  (`app/game/reach.py`); a walled-off enemy ends combat with `reason: out_of_reach`. The publish validator warns
  (`enemy_out_of_reach`) and refuses a required «defeat» target nobody can fight (`enemy_out_of_reach_required`).

## 4. Storage

New SQLite file `tablebound2.db` in the data folder (format 2, schema version 1). Tables: definitions, maps, campaigns
(drafts), campaign_versions, playthroughs (live state + revision), playthrough_commands (idempotency log),
playthrough_saves (exactly one per playthrough, written only by "save and finish"), plus kept infrastructure tables
(settings, assets, projection profiles, the projection table session). Phone devices and invitations of the lobby live in
`app.play.db` (ADR-0013); the prototype projection-remote pairing was removed on 2026-12-18. The live state is transactional for reconnect; it is never the
resumable snapshot. An existing prototype `tablebound.db` is reported and never opened as format 2.

## 5. Module ownership (night 17.12)

| Module | Content |
|---|---|
| `game/rules.py` | Ruleset model + loader (`data/ruleset_*.json`) |
| `game/catalog.py` | Definitions, ops, conditions, groups, name normalization |
| `game/world.py` | MapDef, Campaign, CampaignVersion models |
| `game/state.py`, `game/engine.py`, `game/grid.py`, `game/effects.py`, `game/combat.py`, `game/enemy_ai.py`, `game/views.py` | play state + pure reducer |
| `game/events.py`, `game/quests.py`, `game/dialogue.py`, `game/narrative.py`, `game/triggers.py` | world systems called by the reducer |
| `game/fill.py`, `game/placement.py`, `game/capacity.py`, `game/validate.py`, `game/publish.py` | preparation, BFS validation, publication |
| `game/autobalance.py` | proposal/refusal with explanations |
| `game/library.py`, `services/game_store.py`, API routes | persistence, uniqueness, import/export |
| `content/library/core/` | original corpus (JSON) |
