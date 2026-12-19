"""Autobalance (game/autobalance.py): normal / strong / risky / impossible requests, refusals of fake
counterweights, determinism, the event probability curve, and the corpus check (>= 95 % of supported
weapons / gear / enemies / events evaluate within the accepted range; the rest are reported, never fixed here)."""

import hashlib
import json
from pathlib import Path

import pytest

from app.game import autobalance as ab
from app.game import issue_texts
from app.game import rules
from app.game.catalog import Catalog

RS = rules.load("candidate-1")
CORE = Path(__file__).resolve().parents[2] / "content" / "library" / "core"


@pytest.fixture(scope="module")
def corpus() -> Catalog:
    defs = {}
    for p in sorted(CORE.glob("*.json")):
        if p.name != "manifest.json":
            for d in json.loads(p.read_text(encoding="utf-8")):
                defs[d["id"]] = d
    return Catalog.model_validate({"defs": defs})


def _ru(text: str) -> bool:
    return any("а" <= ch.lower() <= "я" for ch in text)


# ---------------------------------------------------------------- dice / curve

def test_exact_dice_and_curve():
    # 2d6 + 3 >= 9  -> sum >= 6: 26/36; double one never matters here (2+3 < 9)
    assert ab.p_check(RS, 3, 9, attack=True) == pytest.approx(26 / 36)
    # 2d6 + 10 >= 9 always, except the fumble (double one) — on every check, as docs/BALANCE.md says (C-ENG-01)
    assert ab.p_check(RS, 10, 9, attack=True) == pytest.approx(35 / 36)
    assert ab.p_check(RS, 10, 9) == pytest.approx(35 / 36)
    assert ab.event_curve(RS, 2.0) == pytest.approx(RS.events.p_max)
    assert ab.event_curve(RS, 8.0) < ab.event_curve(RS, 4.0) < ab.event_curve(RS, 2.0)
    assert ab.event_curve(RS, ab.max_impact(RS)) == pytest.approx(RS.events.p_min, rel=1e-6)
    assert 13.0 < ab.max_impact(RS) < 14.5          # S8: ~13.7 under candidate-1


# ---------------------------------------------------------------- weapons

def test_weapon_normal_strong_and_counterweights():
    p = ab.propose("weapon", {"category": "melee"}, RS)
    assert p.ok and p.values["attack"]["damage"] == 4 and p.values["movement_mod"] == 0
    assert all(_ru(x) for x in p.explanation)

    strong = ab.propose("weapon", {"category": "melee", "properties": {"damage": 3, "accuracy": 1}}, RS)
    assert strong.ok, strong
    v, _ = ab._weapon_value(RS, "melee", strong.values["attack"]["damage"], strong.values["attack"]["accuracy"], 1, [], None, [])
    tgt, _ = ab._weapon_target(RS, False, 0)
    assert v <= tgt * 1.1 + 1e-9                     # adjusted into the common band
    assert any("выше уровня" in x for x in strong.explanation)

    heavy = ab.propose("weapon", {"category": "melee", "tier": "masterwork", "properties": {"damage": 2},
                                  "counterweights": ["heavy", "two_handed"]}, RS)
    assert heavy.ok and heavy.values["attack"]["damage"] == 6
    assert heavy.values["movement_mod"] == -1 and heavy.values["two_handed"] is True


@pytest.mark.parametrize("cw", ["ugly", "cursed_text", "slow_reload", "noisy"])
def test_fake_counterweight_refused(cw):
    p = ab.propose("weapon", {"category": "melee", "tier": "fine", "properties": {"damage": 2}, "counterweights": [cw]}, RS)
    assert not p.ok and p.refusal_code == "fake_counterweight" and p.refusal_params["counterweight"] == cw
    g = ab.propose("gear", {"slot": "armor", "properties": {"defense": 3}, "counterweights": [cw]}, RS)
    assert not g.ok and g.refusal_code == "fake_counterweight"


def test_weapon_impossible():
    p = ab.propose("weapon", {"category": "ranged", "tier": "masterwork",
                              "properties": {"accuracy": 6, "range": 4, "damage": 8}}, RS)
    assert not p.ok and p.refusal_code == "out_of_engine_range"
    p = ab.propose("weapon", {"category": "melee", "properties": {"range": 3}}, RS)
    assert not p.ok and p.refusal_code == "melee_reach"
    p = ab.propose("weapon", {"category": "melee", "properties": {"sharpness": 3}}, RS)
    assert not p.ok and p.refusal_code == "unsupported_property"


# ---------------------------------------------------------------- gear

def test_gear_needs_real_counterweight():
    plain = ab.propose("gear", {"slot": "armor", "properties": {"defense": 2}}, RS)
    assert plain.ok and plain.values["stat_mods"] == {}            # ordinary armor: no artificial drawback
    p = ab.propose("gear", {"slot": "armor", "properties": {"defense": 3}}, RS)
    assert not p.ok and p.refusal_code == "needs_counterweight" and p.alternatives
    p = ab.propose("gear", {"slot": "armor", "properties": {"defense": 3}, "counterweights": ["movement", "dexterity"]}, RS)
    assert p.ok and p.values["defense"] == 3 and p.values["movement_mod"] < 0


def test_gear_resist_without_effect(corpus):
    p = ab.propose("gear", {"slot": "accessory", "properties": {"resist": "petrify"}}, RS, corpus)
    assert not p.ok and p.refusal_code == "resist_without_effect"
    a = ab.evaluate({"id": "gear.x", "kind": "gear", "name": "X", "slot": "accessory", "resist": ["petrify"]}, RS, corpus)
    assert [i.code for i in a.issues] == ["resist_without_effect"]


# ---------------------------------------------------------------- consumables

def test_consumable_normal_risky_fake_and_impossible():
    p = ab.propose("consumable", {"properties": {"heal": 5}}, RS)
    assert p.ok and p.values["ops"] == [{"op": "heal", "amount": 5, "target": "self"}]
    risky = ab.propose("consumable", {"properties": {"heal": 12},
                                      "risk": {"check": "normal", "stat": "endurance", "damage_on_fail": 4}}, RS)
    assert risky.ok and risky.values["risk_check"] == {"stat": "endurance", "difficulty": "normal"}
    assert risky.values["ops"][0]["amount"] < 12                   # benefit trimmed into the risky band
    assert risky.assessment["budget"]["risk_fail"] >= ab.RISK_MIN_FAIL
    fake = ab.propose("consumable", {"properties": {"heal": 12}, "risk": {"check": "trivial", "damage_on_fail": 4}}, RS)
    assert not fake.ok and fake.refusal_code == "fake_risk"
    assert not ab.propose("consumable", {"properties": {"heal": 25}}, RS).ok
    assert ab.propose("consumable", {"properties": {}}, RS).refusal_code == "no_effect"


def test_consumable_evaluate_fake_risk():
    d = {"id": "consumable.x", "kind": "consumable", "name": "X", "ops": [{"op": "heal", "amount": 10}],
         "risk": [{"op": "damage", "amount": 2, "target": "self"}], "risk_check": {"stat": "luck", "difficulty": "trivial"}}
    a = ab.evaluate(d, RS)
    assert a.verdict == "out_of_range" and "fake_risk" in [i.code for i in a.issues]


# ---------------------------------------------------------------- events

def test_events():
    small = ab.propose("event", {"category": "positive", "ops": [{"op": "heal", "amount": 4, "target": "self"}]}, RS)
    assert small.ok and small.values["impact"] == 1.0
    extreme = ab.propose("event", {"category": "positive", "ops": [{"op": "heal", "amount": 30, "target": "party"}]}, RS)
    assert not extreme.ok and extreme.refusal_code == "too_extreme"
    assert extreme.alternatives and extreme.alternatives[0]["max_impact"] < 15
    wrong = ab.propose("event", {"category": "positive", "ops": [{"op": "damage", "amount": 2, "target": "self"}]}, RS)
    assert not wrong.ok and wrong.refusal_code == "category_mismatch"
    neutral_dmg = ab.propose("event", {"category": "neutral", "ops": [{"op": "damage", "amount": 1, "target": "self"}]}, RS)
    assert neutral_dmg.refusal_code == "category_mismatch"
    bad = ab.propose("event", {"category": "negative", "ops": [{"op": "explode"}]}, RS)
    assert not bad.ok and bad.refusal_code == "invalid_ops"


def test_event_impact_matches_corpus_formula(corpus):
    events = [d for d in corpus.of("event") if d.status == "supported"]
    mismatched = [d.id for d in events if abs(min(10.0, ab.event_impact(d.ops, corpus)) - d.impact) > 0.05]
    assert not mismatched, mismatched


# ---------------------------------------------------------------- effects

def test_effects(corpus):
    assert ab.propose("effect", {"canonical": "stun", "mode": "control", "control": "stun", "duration": 5}, RS
                      ).refusal_code == "control_too_long"
    assert ab.propose("effect", {"canonical": "rally", "polarity": "buff", "mode": "control", "duration": 1}, RS
                      ).refusal_code == "polarity_mode_mismatch"
    ok = ab.propose("effect", {"canonical": "poison", "mode": "periodic", "strength": "minor", "duration": 3}, RS, corpus)
    assert ok.ok and ok.values["effect"]["damage"] == 1 and ok.values["effect"]["potency"] == 1
    clash = ab.propose("effect", {"canonical": "poison", "polarity": "debuff", "mode": "modifier", "field": "strength"},
                       RS, corpus)
    assert clash.refusal_code == "canonical_conflict"
    for d in corpus.of("effect"):                       # the corpus follows the canonical potency scale
        assert ab.effect_potency(d.effect) == d.effect.potency, d.id


# ---------------------------------------------------------------- enemies

def test_enemies():
    p = ab.propose("enemy", {"role": "skirmisher", "subtype": "bandit"}, RS)
    assert p.ok and 0.5 < p.values["threat"] < 1.5
    assert p.values["behaviour"]["profile"] == "cautious"
    hard = ab.propose("enemy", {"role": "skirmisher", "difficulty": "hard"}, RS)
    easy = ab.propose("enemy", {"role": "skirmisher", "difficulty": "easy"}, RS)
    assert easy.values["threat"] < p.values["threat"] < hard.values["threat"]
    boss = ab.propose("enemy", {"role": "boss"}, RS)
    assert boss.ok and boss.values["campaign_bound"] is True
    assert ab.propose("enemy", {"role": "dragon"}, RS).refusal_code == "unknown_role"
    imp = ab.propose("enemy", {"role": "elite", "difficulty": "hard", "stats": {"strength": 8}}, RS)
    assert not imp.ok and imp.refusal_code == "hero_checks_pointless"


def test_unsupported_and_bad_requests():
    assert ab.propose("door", {}, RS).refusal_code == "unsupported_kind"
    assert ab.propose("weapon", "sword", RS).refusal_code == "bad_request"
    assert ab.propose("weapon", {"properties": {"damage": "a lot"}}, RS).refusal_code == "bad_property"
    a = ab.evaluate({"id": "x", "kind": "weapon"}, RS)
    assert a.verdict == "refused" and a.issues[0].code == "schema_invalid"
    assert ab.evaluate({"id": "item.x", "kind": "item", "name": "Ложка"}, RS).verdict == "not_applicable"


# ---------------------------------------------------------------- determinism

REQUESTS = [
    ("weapon", {"category": "magic", "tier": "fine", "properties": {"damage": 2}}),
    ("gear", {"slot": "shield", "properties": {"defense": 2}, "counterweights": ["movement"]}),
    ("consumable", {"properties": {"heal": 9}, "risk": {"check": "hard", "stat": "luck", "damage_on_fail": 3}}),
    ("event", {"category": "negative", "ops": [{"op": "damage", "amount": 3, "target": "party"}]}),
    ("enemy", {"role": "archer", "difficulty": "hard", "seed": 42}),
    ("effect", {"canonical": "slow", "mode": "modifier", "field": "movement_mod", "strength": "minor"}),
]


def test_deterministic():
    def run() -> str:
        out = [ab.propose(k, r, RS).model_dump() for k, r in REQUESTS]
        return hashlib.sha256(json.dumps(out, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert run() == run()
    a = ab.propose("enemy", {"role": "archer", "seed": 1}, RS).values
    assert a == ab.propose("enemy", {"role": "archer", "seed": 1}, RS).values
    assert ab.propose("weapon", {"category": "melee"}, RS).version == ab.AUTOBALANCE_VERSION


# ---------------------------------------------------------------- corpus

def test_corpus_within_accepted_range(corpus, capsys):
    kinds = ("weapon", "gear", "enemy", "event")
    total = inside = 0
    findings = []
    for k in kinds:
        for d in corpus.of(k):
            if d.status != "supported":
                continue
            a = ab.evaluate(d, RS, corpus)
            total += 1
            if a.in_range:
                inside += 1
            else:
                findings.append((d.id, a.verdict, [i.code for i in a.issues if i.level != "info"]))
    share = inside / total
    print(f"corpus autobalance: {inside}/{total} = {share:.1%} in range; findings: {findings}")
    assert total > 200          # U33: the shipped core keeps one exemplar per weapon/armour property (was > 300)
    assert share >= 0.95, findings


def test_issue_texts_ru():
    a = ab.evaluate({"id": "consumable.x", "kind": "consumable", "name": "X", "ops": [{"op": "heal", "amount": 10}],
                     "risk": [{"op": "damage", "amount": 2}], "risk_check": {"stat": "luck", "difficulty": "trivial"}}, RS)
    i = issue_texts.localize(a.issues[0].model_dump(), "ru")
    assert i["code"] == "fake_risk" and i["message"].startswith("risk check") and _ru(i["text"]) and "%" in i["text"]
    assert issue_texts.text("unknown_code", {}, "ru", "fallback") == "fallback"
    assert issue_texts.text("ref_missing", {}, "ru").startswith("Ссылка")   # missing param never breaks the text
    assert issue_texts.wants_ru("ru-RU,ru;q=0.9,en;q=0.8") and not issue_texts.wants_ru("en-US,ru;q=0.5")
