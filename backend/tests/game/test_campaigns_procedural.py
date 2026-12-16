"""Procedural adventures (app/game/procedural.py): several seeds publish, same seed -> same hash, keys are
reserved before their doors, impossible requests are refused with anonymised messages, and a generated
adventure is playable on the real engine."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import core_catalog
from app.game.procedural import GRATE_ID, ProceduralRequest, build

from .campaign_driver import Driver, template_hero


@pytest.fixture(scope="module")
def cat():
    return core_catalog()


@pytest.mark.parametrize("kw", [
    dict(seed=1), dict(seed=2, rooms=4, locked_doors=2, encounters=2, containers=2),
    dict(seed=3, theme="crypt"), dict(seed=7, rooms=5, locked_doors=3, encounters=3, containers=1),
    dict(seed=11, rooms=2, locked_doors=0, encounters=0, containers=0),
])
def test_seeds_publish_with_keys_before_doors(cat, kw):
    r = build(ProceduralRequest(**kw), cat)
    assert r.ok and r.status == "published", r.issues
    assert not [i for i in r.issues if i.level == "error"]
    v = r.version
    assert v.campaign.prep == "procedural"
    rooms = v.campaign.scenes[0]
    doors = [p for p in rooms.placements if p.ref == GRATE_ID]
    keys = [p for p in rooms.placements if p.id.startswith("rk-")]
    assert len(doors) == kw.get("locked_doors", 1) == len(keys)
    for door in doors:                                   # each reserved key lies west of (before) its door
        key = next(k for k in keys if k.id == f"rk-{door.id}")
        assert key.cell.x < door.cell.x
    gen = [p for p in rooms.placements if p.id.startswith("gen-")]
    assert len(gen) == kw.get("encounters", 1) + kw.get("containers", 1)
    assert {i.code for i in v.issues if i.level == "ok"} >= {"terminal_reachable", "no_soft_lock"}


def test_same_seed_same_hash_different_seed_different_hash(cat):
    a = build(ProceduralRequest(seed=42, rooms=3, locked_doors=2), cat)
    b = build(ProceduralRequest(seed=42, rooms=3, locked_doors=2), cat)
    c = build(ProceduralRequest(seed=43, rooms=3, locked_doors=2), cat)
    assert a.version.content_hash == b.version.content_hash != c.version.content_hash


@pytest.mark.parametrize("kw,code", [
    (dict(seed=5, rooms=2, locked_doors=3), "request_impossible"),
    (dict(seed=5, rooms=9), "request_impossible"),
    (dict(seed=5, theme="space_station"), "theme_unknown"),
    (dict(seed=4, rooms=2, encounters=8), "request_unsatisfiable"),
])
def test_impossible_requests_are_refused_gracefully_and_blind(cat, kw, code):
    r = build(ProceduralRequest(**kw), cat)
    assert not r.ok and r.version is None and r.status == "refused"
    assert r.issues[0].code == code and r.issues[0].level == "error"
    names = {d.name for d in cat.defs.values()} | set(cat.defs)
    for i in r.issues:
        assert i.ref is None and (i.scene is None or i.scene.startswith("scene-"))
        assert not any(n in i.message for n in names if len(n) > 3), i.message


def test_unblind_refusal_keeps_details(cat):
    r = build(ProceduralRequest(seed=4, rooms=2, encounters=8, blind=False), cat)
    assert not r.ok and any("group.encounter" in (i.ref or "") for i in r.issues)


def test_generated_adventure_is_playable(cat):
    r = build(ProceduralRequest(seed=2, rooms=4, locked_doors=2, encounters=0, containers=1), cat)
    v = r.version
    d = Driver(v, [template_hero("a", "hero_template.warrior.veteran")], seed=1)
    rooms = v.campaign.scenes[0]
    doors = sorted((p for p in rooms.placements if p.ref == GRATE_ID), key=lambda p: p.cell.x)
    for door in doors:
        assert d.interact("a", f"rk-{door.id}", "take")
        assert d.interact("a", door.id, "unlock")
        assert d.obj(door.id).state == "open"
    exit_cell = next(p.cell for p in v.maps[f"{rooms.map_id}@1"].points if p.id == "exit")
    d.travel("a", "out", (exit_cell.x, exit_cell.y))
    assert d.pt.outcome == "victory"
