"""Editor test playthroughs for the Workshop debug (ADR-0012 level 5, master task §5.4, V6) — the ONE path (Q21).

Both routes — ``POST /api/v2/playthroughs/test-from-draft`` (the Workshop «Тест» button) and ``POST /api/v2/play/test``
(the debug launcher with a scene, a point and placed heroes) — call :func:`create_test`. Earlier the second route
kept its resolved version in the memory of its own store object, which the other routes could not see; now
there is a single mechanism:

* Only the GM / author on this computer (the API checks loopback + no token).
* Built from a campaign DRAFT (resolved with app.game.publish, nothing is published) or from a published
  version. The resolved version is stored as a HIDDEN version ``__test__.<campaign>`` (monotonic number, never in
  the launch catalog or the versions list, unusable by a normal playthrough), so every route and the same
  production rules engine serve it.
* Any scene can be opened (optionally at a given point); test heroes are created with legal stats (or given
  ones) and can be placed on cells; debug commands (``debug_set_hp``, ``debug_teleport``) and the GM world
  commands go through the normal command endpoint.
* Never saved (the store refuses), never listed; leaving the test deletes the playthrough and its hidden version;
  a restart purges whatever is left (``Playthroughs.purge_tests_on_startup``).
"""

from __future__ import annotations

import copy
import inspect
import json
import uuid

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.play.lobby import allowed_classes, allowed_templates, auto_stats, party_of, validate_stats, _ruleset_stats
from app.store.campaigns import TEST_VERSION_PREFIX, Campaigns, content_hash, public_card
from app.store.db import CampaignVersionRow, PlaythroughRow, utcnow
from app.store.errors import Invalid
from app.store.gates import require
from app.store.playthroughs import Actor, PlayCommand, Playthroughs


class PlayStore(Playthroughs):
    """The play service's store (kept as a name for app.api.play); editor tests need nothing extra any more."""


def discard_test(plays: Playthroughs, pid: str) -> None:
    plays.discard_test(pid)       # the playthrough and its hidden version (Playthroughs.discard_test)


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
    publish = require("app.game.publish", "publish_campaign", "publish", feature="тест черновика")
    params = inspect.signature(publish).parameters
    camps = Campaigns(store)
    with store.sm() as db:
        data = json.loads(camps._row(db, cid).data_json)
        campaign, maps, catalog, ruleset = camps._inputs(db, data)
    try:
        kw = {k: v for k, v in {"ruleset": ruleset, "version": 1}.items() if k in params}
        cv = publish(campaign, maps, catalog, **kw)
    except Exception as e:   # the draft does not resolve: refuse, nothing is stored
        issues = [json.loads(i.model_dump_json()) if hasattr(i, "model_dump_json") else dict(i)
                  for i in getattr(e, "issues", None) or []]
        raise Invalid("test_refused", "Черновик не прошёл проверку — тест не запущен", issues=issues) from None
    return json.loads(cv.model_dump_json())


def _store_hidden(store, cid: str, cv: dict) -> tuple[str, int]:
    """Store the resolved version as the next hidden ``__test__.<cid>`` version; drop hidden versions nobody plays."""
    test_cid = f"{TEST_VERSION_PREFIX}{cid}"
    with store.lock, store.sm() as db:
        in_use = {v for (v,) in db.execute(select(PlaythroughRow.campaign_version)
                                           .where(PlaythroughRow.campaign_id == test_cid))}
        n = (db.scalar(select(func.max(CampaignVersionRow.version))
                       .where(CampaignVersionRow.campaign_id == test_cid)) or 0) + 1   # monotonic, never reused
        for old in db.scalars(select(CampaignVersionRow).where(CampaignVersionRow.campaign_id == test_cid)).all():
            if old.version not in in_use:
                db.delete(old)
        cv.update(campaign_id=test_cid, version=n)
        cv["content_hash"] = content_hash(cv)
        now = utcnow()
        db.add(CampaignVersionRow(campaign_id=test_cid, version=n, name=cv["campaign"]["name"],
                                  data_json=json.dumps(cv, ensure_ascii=False),
                                  card_json=json.dumps(public_card(cv, now), ensure_ascii=False),
                                  content_hash=cv["content_hash"], created_at=now))
        db.commit()
    return test_cid, n


def create_test(store, plays: Playthroughs, body: DebugIn, *, specs: list[dict] | None = None,
                start: bool = True, dice_mode: str = "digital") -> dict:
    """Create (and by default start) an editor test playthrough. ``specs``: ready hero specs of the «start» command
    (the Workshop button's format, with optional x/y placement); otherwise ``body.heroes`` are completed with legal
    stats. Returns the playthrough info plus draft_campaign_id / test_version / hidden."""
    if body.version is None:
        cv = _draft_version(store, body.campaign_id)
    else:
        cv = copy.deepcopy(Campaigns(store).get_version(body.campaign_id, body.version))
    camp = cv["campaign"]
    if body.scene_id is not None:
        if body.scene_id not in {s["id"] for s in camp.get("scenes", [])}:
            raise Invalid("scene_not_found", "Сцена не найдена в черновике", scene=body.scene_id)
        if body.scene_id != camp.get("start_scene"):
            camp["start_point"] = None
        camp["start_scene"] = body.scene_id
    if body.point_id is not None:
        camp["start_point"] = body.point_id
    test_cid, n = _store_hidden(store, body.campaign_id, cv)
    res = plays.create(test_cid, n, "gm", test=True)
    pid = res["id"]
    try:
        if start:
            _start_test(plays, pid, cv, body.heroes, specs=specs, dice_mode=dice_mode)
    except Exception:
        discard_test(plays, pid)
        raise
    info = {k: v for k, v in plays.load(pid)[0].items() if k != "state"}
    return info | {"draft_campaign_id": body.campaign_id, "test_version": n, "hidden": True}


def _start_test(plays: Playthroughs, pid: str, cv: dict, heroes: list[DebugHero], *, specs: list[dict] | None = None,
                dice_mode: str = "digital") -> None:
    gm = Actor("gm")

    def run(type_: str, payload: dict) -> dict:
        info, _ = plays.load(pid)
        res = plays.apply(pid, PlayCommand(command_id=uuid.uuid4().hex, type=type_,
                                           expected_revision=info["revision"], payload=payload), gm)
        if res.get("status") != "committed":
            err = res.get("error") or {}
            raise Invalid(err.get("code", "test_refused"), err.get("message", "Тест не запущен"))
        return res

    if specs is not None:      # the Workshop button's ready specs; placement keys are not part of «start»
        clean = [{k: v for k, v in sp.items() if k not in ("x", "y")} for sp in specs]
        rules = _ruleset_stats(cv)
        for sp in clean:       # a class hero without stats gets legal ones (class minimums included), like below
            if sp.get("class_id") and not sp.get("template_id") and not sp.get("base_stats"):
                mods = ((cv.get("defs") or {}).get(sp["class_id"]) or {}).get("stat_mods") or {}
                sp["base_stats"] = dict(auto_stats(rules, mods))
        run("start", {"heroes": clean, "dice_mode": dice_mode})
        for sp in specs:
            if isinstance(sp.get("x"), int) and isinstance(sp.get("y"), int) and sp.get("id"):
                run("debug_teleport", {"character": sp["id"], "x": sp["x"], "y": sp["y"]})
        return
    rules = _ruleset_stats(cv)
    classes = [c["id"] for c in allowed_classes(cv)]
    templates = {t["id"]: t for t in allowed_templates(cv)}
    party = party_of(cv)
    if not heroes:
        heroes = [DebugHero() for _ in range(max(1, party["min_heroes"]))]
    built = []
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
        built.append(spec)
    run("start", {"heroes": built, "dice_mode": dice_mode, "death_mode": "permadeath"})
    for spec, h in zip(built, heroes):
        if h.x is not None and h.y is not None:
            run("debug_teleport", {"character": spec["id"], "x": h.x, "y": h.y})
