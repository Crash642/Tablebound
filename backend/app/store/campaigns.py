"""Campaign drafts and immutable local publications (ADR-0012 level 3, master task §5.4).

publish = draft -> app.game.publish.publish(campaign, maps, catalog, ruleset) -> CampaignVersion, stored
with a content hash as a NEW immutable row. Library / map edits after that never change the stored
version: it carries its own pinned definition and map snapshots. validate/publish answer 501 until the
maps agent's modules exist.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.game import rules as rules_mod
from app.game.catalog import normalize_name
from app.game.world import Campaign, CampaignVersion, MapDef
from app.store.db import (
    CampaignRow, CampaignVersionRow, PlaythroughRow, PlaythroughSaveRow, Store, utcnow,
)
from app.store.errors import Conflict, Invalid, NotFound
from app.store.library import Library
from app.store.maps import Maps
from app.store.refs import def_refs, map_refs

log = logging.getLogger("tablebound.store")

# Hidden editor-test publications (api/v2_extra test-from-draft) live under this campaign_id prefix:
# never in the launch catalog, never in a campaign's versions list (which filters by the exact id).
TEST_VERSION_PREFIX = "__test__."


def validate_campaign(data: Any) -> dict:
    if not isinstance(data, dict):
        raise Invalid("invalid_campaign", "Кампания должна быть объектом")
    try:
        return json.loads(Campaign.model_validate(data).model_dump_json())
    except ValidationError as e:
        err = e.errors()[0]
        loc = ".".join(str(x) for x in err.get("loc", ()))
        raise Invalid("invalid_campaign", f"{loc}: {err.get('msg', 'invalid')}".strip(": "), field=loc) from None


def content_hash(cv: dict) -> str:
    body = {k: v for k, v in cv.items() if k not in ("version", "content_hash")}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def public_card(cv: dict, created_at: str) -> dict:
    """Launch-menu card: only the public opening, never scenes/quests/events/texts."""
    c = cv["campaign"]
    party = c.get("party") or {}
    return {"campaign_id": cv["campaign_id"], "version": cv["version"], "name": c["name"],
            "premise": c.get("premise", ""), "players": {"min": party.get("min_heroes", 1),
                                                         "max": party.get("max_heroes", 1)},
            "modes": party.get("modes", []), "duration": c.get("duration"), "origin": c.get("prep"),
            # D1-07: the party rules the launch form needs BEFORE a lobby exists (public rules, no content)
            "death_modes": list(party.get("death_modes") or ["permadeath", "lenient"]),
            "kind": c.get("kind"), "setting": c.get("setting"), "published_at": created_at,
            # §12: the voice-over the campaign ships — the launch form offers «озвучка» only when there is some
            "voice": voice_coverage(c)}


def voice_coverage(c: dict) -> dict:
    """How many narrative points carry a voice-over file, of all of them (public numbers, no content)."""
    pts = [p for s in c.get("scenes") or [] for p in s.get("narrative") or []]
    return {"voiced": sum(1 for p in pts if p.get("audio")), "points": len(pts)}


class Campaigns:
    def __init__(self, store: Store, library: Library | None = None, maps: Maps | None = None) -> None:
        self.store = store
        self.library = library or Library(store)
        self.maps = maps or Maps(store)

    # ------------------------------------------------------------------ drafts
    def _row(self, db: Session, cid: str) -> CampaignRow:
        r = db.get(CampaignRow, cid)
        if r is None:
            raise NotFound("campaign_not_found", "Кампания не найдена", id=cid)
        return r

    def _name_conflict(self, db: Session, name: str, except_id: str | None = None) -> Conflict | None:
        r = db.scalar(select(CampaignRow).where(CampaignRow.norm_name == normalize_name(name)))
        if r is not None and r.id != except_id:
            return Conflict("name_taken", f"Кампания «{r.name}» уже есть", name=name,
                            existing={"id": r.id, "name": r.name})
        return None

    def _summary(self, db: Session, r: CampaignRow) -> dict:
        n = db.scalar(select(func.max(CampaignVersionRow.version)).where(CampaignVersionRow.campaign_id == r.id))
        return {"id": r.id, "name": r.name, "prep": r.prep, "created_at": r.created_at, "updated_at": r.updated_at,
                "rev": r.rev, "latest_version": n}

    def _full(self, db: Session, r: CampaignRow) -> dict:
        data = json.loads(r.data_json)
        known = set(self.library.all_current(db))
        missing_defs = sorted(x for x in self._candidate_refs(data) if x not in known)
        missing_maps = sorted(f"{m}@{v}" for m, v in map_refs(data) if self.maps.snapshot(db, m, v) is None)
        return self._summary(db, r) | {"campaign": data, "missing_refs": missing_defs, "missing_maps": missing_maps}

    @staticmethod
    def _candidate_refs(data: dict) -> set[str]:
        from app.store.refs import TARGET_LITERALS, candidate_def_refs

        return candidate_def_refs(data) - TARGET_LITERALS

    def list(self) -> list[dict]:
        with self.store.sm() as db:
            return [self._summary(db, r) for r in db.scalars(select(CampaignRow).order_by(CampaignRow.updated_at.desc()))]

    def get(self, cid: str) -> dict:
        with self.store.sm() as db:
            return self._full(db, self._row(db, cid))

    def create(self, data: Any) -> dict:
        data = validate_campaign(data)
        with self.store.lock, self.store.sm() as db:
            if db.get(CampaignRow, data["id"]) is not None:
                raise Conflict("id_exists", f"Идентификатор кампании {data['id']} уже занят", id=data["id"])
            c = self._name_conflict(db, data["name"])
            if c:
                raise c
            now = utcnow()
            r = CampaignRow(id=data["id"], name=data["name"].strip(), norm_name=normalize_name(data["name"]),
                            prep=data.get("prep", "manual"), data_json=json.dumps(data, ensure_ascii=False),
                            created_at=now, updated_at=now, rev=1)
            db.add(r)
            self._commit(db, r)
            return self._full(db, r)

    def _commit(self, db: Session, r: CampaignRow) -> None:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise (self._name_conflict(db, r.name, except_id=r.id)
                   or Conflict("id_exists", "Идентификатор кампании уже занят", id=r.id)) from None

    def update(self, cid: str, data: Any, expected_rev: int | None = None) -> dict:
        data = validate_campaign(data)
        if data["id"] != cid:
            raise Invalid("id_immutable", "Идентификатор кампании менять нельзя", id=cid)
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, cid)
            if expected_rev is not None and expected_rev != r.rev:
                raise Conflict("stale_version", "Черновик уже изменён", id=cid, current_rev=r.rev)
            c = self._name_conflict(db, data["name"], except_id=cid)
            if c:
                raise c
            r.name, r.norm_name = data["name"].strip(), normalize_name(data["name"])
            r.prep, r.data_json = data.get("prep", "manual"), json.dumps(data, ensure_ascii=False)
            r.updated_at, r.rev = utcnow(), r.rev + 1
            self._commit(db, r)
            return self._full(db, r)

    def delete(self, cid: str) -> None:
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, cid)
            if db.scalar(select(CampaignVersionRow.version).where(CampaignVersionRow.campaign_id == cid).limit(1)):
                raise Conflict("has_versions", "У кампании есть опубликованные версии; черновик нельзя удалить",
                               id=cid)
            db.delete(r)
            db.commit()

    # ------------------------------------------------------------------ validate / publish
    def _inputs(self, db: Session, data: dict) -> tuple[Campaign, dict[str, MapDef], Any, Any]:
        campaign = Campaign.model_validate(data)
        maps: dict[str, MapDef] = {}
        missing = []
        for m, v in sorted(map_refs(data)):
            snap = self.maps.snapshot(db, m, v)
            if snap is None:
                missing.append(f"{m}@{v}")
            else:
                maps[f"{m}@{v}"] = MapDef.model_validate(snap)
        if missing:
            raise Invalid("missing_maps", "В кампании есть сцены с отсутствующими картами", maps=missing)
        catalog = self.library.catalog()
        try:
            ruleset = rules_mod.load(campaign.ruleset)
        except KeyError:
            raise Invalid("unknown_ruleset", "Неизвестный набор правил", ruleset=campaign.ruleset) from None
        return campaign, maps, catalog, ruleset

    def fill_scene(self, cid: str, scene_id: str, data: Any | None, *, seed: int,
                   requests: list[dict] | None = None, clear_only: bool = False) -> dict:
        """«Случайное наполнение» / «Очистить незакреплённое» of ONE scene of a draft (the editor's unsaved copy
        when ``data`` is given). Required keys are reserved first; pinned and hand-placed objects stay. Nothing
        is stored: the editor shows the result and the author saves it."""
        from app.game.fill import GroupRequest, regenerate_scene, strip_unpinned
        with self.store.sm() as db:
            stored = json.loads(self._row(db, cid).data_json)
            draft = validate_campaign(data) if data is not None else stored
            if draft["id"] != cid:
                raise Invalid("id_immutable", "Идентификатор кампании менять нельзя", id=cid)
            campaign, maps, catalog, ruleset = self._inputs(db, draft)
        if scene_id not in {s.id for s in campaign.scenes}:
            raise Invalid("scene_missing", "Такой сцены в кампании нет", scene=scene_id)
        if clear_only:
            c = strip_unpinned(campaign, scene_id, maps)
            return {"campaign": json.loads(c.model_dump_json()), "issues": [], "log": [], "changed": [scene_id]}
        reqs = [GroupRequest(scene=scene_id, group=str(r["group"]), count=max(1, min(int(r.get("count", 1)), 50)),
                             region=r.get("region") or None) for r in (requests or [])]
        res = regenerate_scene(campaign, scene_id, maps, catalog, seed=seed, requests=reqs, ruleset=ruleset, check=False)
        return {"campaign": json.loads(res.campaign.model_dump_json()),
                "issues": [json.loads(i.model_dump_json()) for i in res.issues], "log": res.log,
                "changed": res.changed_scenes}

    def validate(self, cid: str) -> dict:
        from app.game.validate import validate_campaign
        with self.store.sm() as db:
            data = json.loads(self._row(db, cid).data_json)
            campaign, maps, catalog, ruleset = self._inputs(db, data)
        issues = [json.loads(i.model_dump_json()) for i in validate_campaign(campaign, maps, catalog, ruleset)]
        return {"ok": not any(i.get("level") == "error" for i in issues), "issues": issues}

    def publish(self, cid: str, *, only_if_changed: bool = False) -> dict:
        """only_if_changed (built-in content upgrade): when the resolved content equals the latest published
        version's (the version number is not hashed), nothing is stored and {"unchanged": True, ...} returns."""
        from app.game.publish import publish_campaign
        with self.store.sm() as db:
            r = self._row(db, cid)
            data, rev = json.loads(r.data_json), r.rev
            campaign, maps, catalog, ruleset = self._inputs(db, data)
            nxt = (db.scalar(select(func.max(CampaignVersionRow.version))
                             .where(CampaignVersionRow.campaign_id == cid)) or 0) + 1
        try:
            cv = publish_campaign(campaign, maps, catalog, ruleset=ruleset, version=nxt)
        except Exception as e:  # publish refuses invalid content by raising; nothing is stored
            issues = getattr(e, "issues", None)
            issues = [json.loads(i.model_dump_json()) if hasattr(i, "model_dump_json") else i
                      for i in issues or []]
            log.info("publish refused for %s: %s", cid, type(e).__name__)
            raise Invalid("publish_refused", str(e)[:500] or "Публикация отклонена проверкой", issues=issues) from None
        with self.store.lock, self.store.sm() as db:
            r = self._row(db, cid)
            if r.rev != rev:
                raise Conflict("stale_version", "Черновик изменился во время публикации; повторите", id=cid)
            n = (db.scalar(select(func.max(CampaignVersionRow.version))
                           .where(CampaignVersionRow.campaign_id == cid)) or 0) + 1
            body = json.loads(cv.model_dump_json())
            body.update(campaign_id=cid, version=n)
            body["content_hash"] = body.get("content_hash") or content_hash(body)
            if only_if_changed and n > 1:
                latest = db.get(CampaignVersionRow, (cid, n - 1))
                if latest is not None and latest.content_hash == body["content_hash"]:
                    return {"campaign_id": cid, "version": n - 1, "content_hash": latest.content_hash,
                            "unchanged": True}
            CampaignVersion.model_validate(body)
            now = utcnow()
            card = public_card(body, now)
            db.add(CampaignVersionRow(campaign_id=cid, version=n, name=body["campaign"]["name"],
                                      data_json=json.dumps(body, ensure_ascii=False),
                                      card_json=json.dumps(card, ensure_ascii=False),
                                      content_hash=body["content_hash"], created_at=now))
            db.commit()
            return {"campaign_id": cid, "version": n, "content_hash": body["content_hash"], "card": card,
                    "issues": body.get("issues", [])}

    def store_version(self, db: Session, cv: dict) -> dict:
        """Insert an already-built CampaignVersion (tests, import). Caller commits."""
        CampaignVersion.model_validate(cv)
        cv = dict(cv)
        cv["content_hash"] = cv.get("content_hash") or content_hash(cv)
        now = utcnow()
        card = public_card(cv, now)
        db.add(CampaignVersionRow(campaign_id=cv["campaign_id"], version=cv["version"], name=cv["campaign"]["name"],
                                  data_json=json.dumps(cv, ensure_ascii=False),
                                  card_json=json.dumps(card, ensure_ascii=False), content_hash=cv["content_hash"],
                                  created_at=now))
        return card

    # ------------------------------------------------------------------ published versions
    def versions(self, cid: str) -> list[dict]:
        with self.store.sm() as db:
            return [json.loads(r.card_json) | {"content_hash": r.content_hash}
                    for r in db.scalars(select(CampaignVersionRow).where(CampaignVersionRow.campaign_id == cid)
                                        .order_by(CampaignVersionRow.version))]

    def get_version(self, cid: str, version: int) -> dict:
        with self.store.sm() as db:
            r = db.get(CampaignVersionRow, (cid, version))
            if r is None:
                raise NotFound("version_not_found", "Опубликованная версия не найдена", id=cid, version=version)
            return json.loads(r.data_json)

    def launch_catalog(self) -> list[dict]:
        """Latest published version of every campaign as a public card + completion status.

        `completion`: completed / in_progress / not_started (unchanged). `result` distinguishes the outcomes of
        this campaign's (non-test) playthroughs: victory if any was won, else defeat if any was lost, else
        never_finished if one was played without an outcome, else not_started; `results` counts them."""
        with self.store.sm() as db:
            latest = dict(db.execute(select(CampaignVersionRow.campaign_id, func.max(CampaignVersionRow.version))
                                     .where(~CampaignVersionRow.campaign_id.startswith(TEST_VERSION_PREFIX, autoescape=True))
                                     .group_by(CampaignVersionRow.campaign_id)).all())
            from app.store.content_upgrade import retired_campaigns
            hidden = retired_campaigns(self.store)
            out = []
            for cid, v in sorted(latest.items()):
                if cid in hidden:            # an old built-in: its versions stay for saves, no new games
                    continue
                r = db.get(CampaignVersionRow, (cid, v))
                card = json.loads(r.card_json)
                plays = db.scalars(select(PlaythroughRow).where(PlaythroughRow.campaign_id == cid,
                                                                PlaythroughRow.test == 0)).all()
                outcomes = [json.loads(p.state_json).get("outcome") for p in plays]
                done = any(outcomes)
                saved = db.scalar(select(func.count()).select_from(PlaythroughSaveRow)
                                  .where(PlaythroughSaveRow.campaign_id == cid)) or 0
                card["completion"] = "completed" if done else ("in_progress" if saved else "not_started")
                results = {"victory": outcomes.count("victory"), "defeat": outcomes.count("defeat"),
                           "neutral": outcomes.count("neutral"),
                           "never_finished": sum(1 for o in outcomes if o not in ("victory", "defeat", "neutral"))}
                card["results"] = results
                card["result"] = next((k for k in ("victory", "neutral", "defeat", "never_finished") if results[k]), "not_started")
                card["versions"] = v
                out.append(card)
            return out

    def def_refs(self, data: dict) -> set[str]:
        return def_refs(data, set(self.library.all_current()))
