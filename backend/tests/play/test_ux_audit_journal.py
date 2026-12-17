"""UX audit (§7): the adventure's chronicle tells who was hurt or healed (same audience as the log line). The
taken-item names and the check breakdown are checked through the real UI in e2e/tests-play/solo.spec.ts."""

from app.game.engine import CHRONICLE_KINDS


def test_damage_and_heal_belong_to_the_chronicle():
    assert {"damage", "heal"} <= CHRONICLE_KINDS
