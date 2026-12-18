"""The two shipped story campaigns are playable to the end on the real engine (night task A06).

The scripted explorer (tools/llm/playtest.py: objects, conversations, exits, fights with class abilities) plays
«Ведьмы» and «Царство теней» with the Warrior-veteran. In the middle of the game the playthrough goes through
its JSON form — what a save keeps — and the game continues from the restored copy to the victory. The explorer
is a script, not a player: it proves that the campaign can be finished and that nothing on the main path is a
dead end, not how hard it feels (docs/BALANCE.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.game.builtin_campaigns import load_builtin, publish_builtin  # noqa: E402
from tools.llm import playtest  # noqa: E402


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_shipped_campaign_is_won_with_a_save_and_continue_in_the_middle(cid):
    version = publish_builtin(load_builtin(cid))
    e = playtest.Explorer(version, "hero_template.warrior.veteran", seed=1)
    for _ in range(40):
        assert e.step(), (e.rep.error, e.rep.steps[-10:])
    mid_scenes = list(e.rep.scenes)
    assert len(mid_scenes) >= 2, mid_scenes                   # the save happens after real progress

    # save → continue: the state the store keeps, restored, and the same game goes on from it
    raw = e.d.pt.model_dump_json()
    e.d.pt = type(e.d.pt).model_validate_json(raw)
    assert e.d.pt.model_dump_json() == raw

    rep = e.play(1500)
    assert rep.outcome == "victory", (rep.error, rep.steps[-12:])
    assert set(mid_scenes) <= set(rep.scenes)
    done = [q for q, v in rep.quests.items() if v == "done"]
    assert len(done) >= 3, rep.quests


# the cases the trio matrix once left unfinished: the armlet in a companion's bag, a one-cell corridor to the exit
@pytest.mark.parametrize("cid,hero,seed", [("witches", "hero_template.ranger.pathfinder", 1),
                                           ("shadow_kingdom", "hero_template.paladin.crusader", 2)])
def test_a_party_of_three_wins_the_shipped_campaign(cid, hero, seed):
    """A party of three (the campaigns' largest) leaves every scene and finishes the story (audit C-STO-01/02)."""
    version = publish_builtin(load_builtin(cid))
    e = playtest.Explorer(version, hero, seed=seed,
                          companion=["hero_template.warrior.veteran", "hero_template.healer.field_medic"])
    rep = e.play(1500)
    assert rep.outcome == "victory", (rep.error, rep.steps[-12:])
    assert len(e.d.pt.heroes) == 3
