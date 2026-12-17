"""Editor test playthroughs for the Workshop debug (ADR-0012 level 5, master task §5.4, V6).

* Only the GM / author on this computer (the API checks loopback + no token).
* Built from a campaign DRAFT (resolved in memory with app.game.publish, nothing is published) or from a
  published version. The resolved version gets a private campaign id ``~test~<hex>`` and lives only in memory
  (``PlayStore.test_versions``): it is never stored as a campaign version, never in the launch catalog, never
  listed, never saved (store refuses), discarded on exit or restart.
* Any scene can be opened (the test version starts there, optionally at a given point); test heroes are
  created with legal stats (or given ones) and can be placed on cells; debug commands (``debug_set_hp``,
  ``debug_teleport``) and the GM world commands (forced triggers / events, when the world module provides
  them) go through the normal command endpoint.
"""

from __future__ import annotations

import copy
import json
import secrets
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.play.lobby import allowed_classes, allowed_templates, auto_stats, party_of, validate_stats, _ruleset_stats
from app.store.campaigns import Campaigns
from app.store.errors import Invalid, NotFound
from app.store.gates import require
from app.store.playthroughs import Actor, PlayCommand, Playthroughs

TEST_PREFIX = "~test~"


class PlayStore(Playthroughs):
    """Playthroughs + in-memory resolved versions of editor tests."""

    def __init__(self, *a, **kw) -> None:
        super().__init__(*a, **kw)
        self.test_versions: dict[str, dict] = {}

    def _version(self, db, cid: str, v: int) -> dict:
        if cid.startswith(TEST_PREFIX):
            cv = self.test_versions.get(cid)
            if cv is None:
                raise NotFound("version_not_found", "Тестовая версия больше не существует", id=cid)
            return cv
        return super()._version(db, cid, v)

    def discard_test(self, pid: str) -> None:
        info, _ = self.load(pid)
        super().discard_test(pid)
        self.test_versions.pop(info["campaign_id"], None)


class DebugHero(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_id: str | None = Field(default=None, max_length=96)
    template_id: str | None = Field(default=None, max_length=96)
    name: str | None = Field(default=None, min_length=1, max_length=40)
    base_stats: dict[str, int] | None = None
    x: int | None = Field(default=None, ge=0, lt=200)
    y: int | None = Field(default=None, ge=0, lt=200)


class DebugIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign_id: str = Field(max_length=96)
    version: int | None = Field(default=None, ge=1)     # None = the current draft
    scene_id: str | None = Field(default=None, max_length=64)
    point_id: str | None = Field(default=None, max_length=64)
    heroes: list[DebugHero] = Field(default_factory=list, max_length=8)


def _draft_version(store, cid: str) -> dict:
    publish = require("app.game.publish", "publish_campaign", feature="тест черновика")
    camps = Campaigns(store)
    with store.sm() as db:
        data = json.loads(camps._row(db, cid).data_json)
        campaign, maps, catalog, ruleset = camps._inputs(db, data)
    try:
        cv = publish(campaign, maps, catalog, ruleset=ruleset, version=1)
    except Exception as e:   # the draft does not resolve: refuse, nothing is stored
        issues = [json.loads(i.model_dump_json()) if hasattr(i, "model_dump_json") else i
                  for i in getattr(e, "issues", None) or []]
        raise Invalid("test_refused", str(e)[:300] or "Черновик не проходит проверку", issues=issues) from None
    return json.loads(cv.model_dump_json())


def create_test(store, plays: PlayStore, body: DebugIn) -> dict:
    if body.version is None:
        cv = _draft_version(store, body.campaign_id)
    else:
        cv = copy.deepcopy(Campaigns(store).get_version(body.campaign_id, body.version))
    camp = cv["campaign"]
    if body.scene_id is not None:
        if body.scene_id not in {s["id"] for s in camp.get("scenes", [])}:
            raise Invalid("unknown_scene", "Нет такой сцены", scene=body.scene_id)
        if body.scene_id != camp.get("start_scene"):
            camp["start_point"] = None
        camp["start_scene"] = body.scene_id
    if body.point_id is not None:
        camp["start_point"] = body.point_id
    tid = TEST_PREFIX + secrets.token_hex(6)
    cv["campaign_id"] = tid
    cv["content_hash"] = f"{cv.get('content_hash', '')}{tid}"
    plays.test_versions[tid] = cv
    try:
        res = plays.create(tid, cv["version"], "gm", test=True)
    except Exception:
        plays.test_versions.pop(tid, None)
        raise
    pid = res["id"]
    try:
        _start_test(plays, pid, cv, body.heroes)
    except Exception:
        plays.discard_test(pid)
        raise
    return plays.load(pid)[0]


def _start_test(plays: PlayStore, pid: str, cv: dict, heroes: list[DebugHero]) -> None:
    rules = _ruleset_stats(cv)
    classes = [c["id"] for c in allowed_classes(cv)]
    templates = {t["id"]: t for t in allowed_templates(cv)}
    party = party_of(cv)
    if not heroes:
        heroes = [DebugHero() for _ in range(max(1, party["min_heroes"]))]
    specs = []
    for i, h in enumerate(heroes):
        spec: dict = {"id": f"t{i + 1}", "name": h.name or f"Тест {i + 1}", "controller": "pc"}
        if h.template_id:
            if h.template_id not in templates:
                raise Invalid("template_not_allowed", "Этот готовый герой недоступен")
            spec["template_id"] = h.template_id
        else:
            if not classes:
                raise Invalid("no_classes", "В кампании нет доступных классов")
            cid = h.class_id or classes[i % len(classes)]
            if cid not in classes:
                raise Invalid("class_not_allowed", "Этот класс недоступен", class_id=cid)
            spec["class_id"] = cid
        mods = ((cv.get("defs") or {}).get(spec.get("class_id") or "") or {}).get("stat_mods") or {}
        stats = h.base_stats or (templates[h.template_id]["base_stats"] if h.template_id else auto_stats(rules, mods))
        cls_id = spec.get("class_id") or (templates[h.template_id]["class_id"] if h.template_id else None)
        validate_stats(rules, dict(stats), ((cv.get("defs") or {}).get(cls_id or "") or {}).get("stat_mods"))
        spec["base_stats"] = dict(stats)
        specs.append(spec)
    gm = Actor("gm")

    def run(type_: str, payload: dict) -> dict:
        info, _ = plays.load(pid)
        res = plays.apply(pid, PlayCommand(command_id=uuid.uuid4().hex, type=type_,
                                           expected_revision=info["revision"], payload=payload), gm)
        if res.get("status") != "committed":
            err = res.get("error") or {}
            raise Invalid(err.get("code", "test_refused"), err.get("message", "Тест не запущен"))
        return res

    run("start", {"heroes": specs, "dice_mode": "digital", "death_mode": "permadeath"})
    for spec, h in zip(specs, heroes):
        if h.x is not None and h.y is not None:
            run("debug_teleport", {"character": spec["id"], "x": h.x, "y": h.y})
