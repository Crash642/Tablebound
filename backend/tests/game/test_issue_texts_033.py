"""0.3.3 W26 / W12 — words of the check an author without English can use: five messages about keys and doors had no Russian
text at all, and a number was compared with a percentage («влияние 1 не совпадает с расчётным 50%»)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.game import issue_texts, validate


def _ru(code, **params):
    return issue_texts.localize({"level": "warning", "code": code, "message": "English text", "params": params, "ref": "door1"}, "ru")["text"]


@pytest.mark.parametrize("code", ["key_behind_own_door", "key_in_one_way_branch", "key_missing", "key_unreachable", "door_never_opens"])
def test_messages_about_keys_are_russian(code):
    text = _ru(code)
    assert re.search("[а-я]{4}", text) and "door1" in text


def test_every_code_of_the_door_diagnosis_has_a_text():
    src = Path(validate.__file__).read_text("utf-8")
    body = src[src.index("def _diagnose_condition"):src.index("def _out_of_reach_enemies")]
    codes = set(re.findall(r'return "([a-z_]+)", ', body))
    assert len(codes) >= 6 and codes <= set(issue_texts.RU)


def test_two_numbers_of_one_message_are_written_alike():
    text = _ru("impact_mismatch", declared=1.0, computed=0.5)
    assert "%" not in text and "0.5" in text and " 1 " in text
    assert "25%" in _ru("fake_risk", p_fail=0.25)               # a chance stays a percentage
