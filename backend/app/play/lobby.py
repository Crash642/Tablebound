"""Pre-start lobby of a playthrough (master task §6.1 two steps, §3.3 class limits; ADR-0013).

Step 1 (the computer: GM or no-GM host or solo player): hero count within the campaign party range, ONE dice
mode for all heroes (digital | physical), death mode (permadeath | lenient, only if the campaign allows it),
display on/off, figures virtual | physical. Nothing about balance or enemy behaviour is asked here.

Step 2 (seats): every hero seat is claimed by one paired hero device (``device:<id>``) or, in solo, by the
computer (``pc``). The owner picks a prepared hero template or creates a hero from an allowed class with a
name, a short description and a legal base-stat allocation (validated here against the pinned ruleset and
again by the engine at start). A limited class is taken by the FIRST valid confirmation (under the store
writer lock, counted from confirmed seats); changing the class before start frees the old slot; a
disconnect frees nothing. Every owner marks ready; ``start`` validates everything and issues the engine
``start`` command (controller = ``device:<id>`` | ``pc``) with a deterministic command id, so a retried or
concurrent start is applied once. After start the lobby is frozen: rules, dice, death and party never
change again (the engine refuses a second ``start`` as well).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update

from app.play.db import DeviceRow, InviteRow, LobbyRow, SeatRow
from app.play.principal import PlayPrincipal
from app.store import media
from app.store.db import Store, utcnow
from app.store.campaigns import voice_coverage
from app.store.errors import Conflict, Invalid, NotFound, StoreError
from app.store.playthroughs import Actor, PlayCommand, Playthroughs

STATS = ("strength", "dexterity", "intellect", "endurance", "perception", "luck")


class Forbidden(StoreError):
    status = 403


class LobbySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hero_count: int = Field(ge=1, le=8)
    dice_mode: Literal["digital", "physical"] = "digital"
    death_mode: Literal["permadeath", "lenient"] = "permadeath"
    display: bool = False
    figures: Literal["virtual", "physical"] = "virtual"
    # C-FTS-07: «озвучка / только текст» belongs to the game (every screen and a resumed save follow it), not to one
    # browser; None = the campaign's default (voice when it has a voice-over)
    voice: Literal["voice", "text"] | None = None


class HeroDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: str | None = Field(default=None, max_length=96)
    class_id: str | None = Field(default=None, max_length=96)
    name: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=500)
    base_stats: dict[str, int] | None = None
    bonus: dict[str, int] | None = None              # ClassDef.free_points, placed by the player


def _ruleset_stats(version: dict) -> dict:
    from app.game.rules import from_snapshot, load
    snap = version.get("ruleset_snapshot")
    r = (from_snapshot(snap, version.get("ruleset_hash")) if snap else load(version.get("ruleset") or "candidate-1")).stats
    return {"base_min": r.base_min, "base_max": r.base_max, "budget": r.budget, "stats": list(STATS)}


def validate_stats(rules: dict, stats: dict[str, int], class_mods: dict | None = None) -> None:
    if set(stats) != set(STATS):
        raise Invalid("invalid_stats", "Нужны все шесть характеристик", stats=list(STATS))
    if any(not isinstance(v, int) or not rules["base_min"] <= v <= rules["base_max"] for v in stats.values()):
        raise Invalid("invalid_stats", "Значение характеристики вне допустимого диапазона",
                      min=rules["base_min"], max=rules["base_max"])
    if sum(stats.values()) > rules["budget"]:
        raise Invalid("stats_over_budget", "Сумма характеристик превышает бюджет", budget=rules["budget"])
    low = sorted(s for s, m in (class_mods or {}).items() if stats.get(s, 0) + int(m) < 0)
    if low:   # D13: the class penalty is paid from the base budget, the hero never gets a negative stat
        raise Invalid("stat_below_class_penalty", "Штраф класса сделал бы характеристику отрицательной: "
                      "вложите в неё не меньше очков, чем штраф", stats=low,
                      need={s: -int(class_mods[s]) for s in low})


def auto_stats(rules: dict, class_mods: dict | None = None) -> dict[str, int]:
    """A legal allocation spending the budget round-robin (test heroes; never a balance suggestion). A class
    penalty is covered first (base >= -modifier, D13)."""
    out = {s: max(rules["base_min"], -int((class_mods or {}).get(s, 0))) for s in STATS}
    left = rules["budget"] - sum(out.values())
    while left > 0 and any(v < rules["base_max"] for v in out.values()):
        for s in STATS:
            if left > 0 and out[s] < rules["base_max"]:
                out[s] += 1
                left -= 1
    return out


def party_of(version: dict) -> dict:
    camp = version.get("campaign") or {}
    p = dict(camp.get("party") or {})
    p.setdefault("min_heroes", 1)
    p.setdefault("max_heroes", 2)
    p.setdefault("allowed_classes", [])
    p.setdefault("class_limits", {})
    p.setdefault("hero_templates", [])
    p.setdefault("modes", ["gm", "no_gm", "solo"])
    p.setdefault("death_modes", ["permadeath", "lenient"])
    return p


def allowed_classes(version: dict) -> list[dict]:
    defs = version.get("defs") or {}
    party = party_of(version)
    ids = party["allowed_classes"] or sorted(k for k, d in defs.items() if (d or {}).get("kind") == "class")
    out = []
    for cid in ids:
        d = defs.get(cid) or {}
        if d.get("kind") == "class" and d.get("status", "supported") == "supported":
            out.append({"id": cid, "name": d.get("name", cid), "limit": party["class_limits"].get(cid),
                        "stat_mods": dict(d.get("stat_mods") or {}),    # D13: the form shows each class minimum
                        # U04: the class card — the player-facing text and how the class fights (never the reference)
                        "flavor": d.get("flavor", ""), "weapon_categories": list(d.get("weapon_categories") or []),
                        "hp_bonus": int(d.get("hp_bonus") or 0), "free_points": int(d.get("free_points") or 0)})
    return out


def template_problem(version: dict, tid: str, rules: dict | None = None) -> dict | None:
    """Why a pinned ready-made hero cannot form a legal hero under this version's rules (None when it can).
    The same check the seat runs on the choice (validate_stats with the class penalty, D13): a player who picks
    a ready-made hero cannot fix its stats, so such a template is not offered at all instead of failing later."""
    defs = version.get("defs") or {}
    d = defs.get(tid) or {}
    try:
        validate_stats(rules or _ruleset_stats(version), dict(d.get("base_stats") or {}),
                       ((defs.get(d.get("class_id") or "") or {}).get("stat_mods")))
    except Invalid as e:
        return {"code": e.code, **(e.params or {})}
    return None


_PREVIEWS: dict[str, dict[str, dict]] = {}   # content_hash of a published (immutable) version -> template previews


def _previews(version: dict, ids: list[str]) -> dict[str, dict]:
    """Each offered ready-made hero as it starts a game (engine.hero_preview), computed once per published version."""
    key = str(version.get("content_hash") or "")
    got = _PREVIEWS.get(key) if key else None
    if got is None or any(t not in got for t in ids):
        from app.game.engine import Actor, build_context, hero_preview
        from app.game.world import CampaignVersion
        ctx = build_context(CampaignVersion.model_validate(version), Actor(role="system"))
        got = {t: hero_preview(ctx, t) for t in ids}
        if key:
            if len(_PREVIEWS) >= 16:
                _PREVIEWS.clear()
            _PREVIEWS[key] = got
    return got


def allowed_templates(version: dict) -> list[dict]:
    """The ready-made heroes a seat may pick: the recommended ones first (tag ``recommended``; ``solo`` / ``party``
    says whether the hero manages alone), each with its player-facing text and its numbers at the start."""
    defs = version.get("defs") or {}
    party = party_of(version)
    classes = {c["id"] for c in allowed_classes(version)}
    ids = party["hero_templates"] or sorted(k for k, d in defs.items() if (d or {}).get("kind") == "hero_template")
    rules = _ruleset_stats(version)
    offered = [tid for tid in ids if (defs.get(tid) or {}).get("kind") == "hero_template"
               and (defs.get(tid) or {}).get("class_id") in classes and template_problem(version, tid, rules) is None]
    previews = _previews(version, offered)
    out = []
    for tid in offered:
        d = defs[tid]
        tags = set(d.get("tags") or [])
        out.append({"id": tid, "name": d.get("name", tid), "class_id": d.get("class_id"),
                    "base_stats": dict(d.get("base_stats") or {}), "flavor": d.get("flavor", ""),
                    "recommended": "recommended" in tags,
                    "fit": "solo" if "solo" in tags else "party" if "party" in tags else None,
                    "start": previews[tid]})
    out.sort(key=lambda t: not t["recommended"])   # stable: the campaign's order inside each group
    return out


class Lobby:
    def __init__(self, store: Store, plays: Playthroughs) -> None:
        self.store = store
        self.plays = plays

    # ------------------------------------------------------------------ helpers
    def _lobby(self, db, pid: str) -> LobbyRow:
        r = db.get(LobbyRow, pid)
        if r is None:
            raise NotFound("lobby_not_found", "Лобби не найдено", id=pid)
        return r

    @staticmethod
    def _open(r: LobbyRow) -> None:
        if r.status != "open":
            raise Conflict("lobby_started", "Игра уже началась: правила и состав больше не меняются")

    @staticmethod
    def _seating(r: LobbyRow) -> None:
        """Seats may be taken/left/readied before start and during a D1-06 hand-over to phones."""
        if r.status not in ("open", "handover"):
            raise Conflict("lobby_started", "Игра уже началась: правила и состав больше не меняются")

    def _seat(self, db, pid: str, seat: str) -> SeatRow:
        s = db.get(SeatRow, (pid, seat))
        if s is None:
            raise NotFound("seat_not_found", "Нет такого места", seat=seat)
        return s

    @staticmethod
    def _bump(r: LobbyRow) -> None:
        r.revision += 1
        r.updated_at = utcnow()

    def exists(self, pid: str) -> bool:
        with self.store.sm() as db:
            return db.get(LobbyRow, pid) is not None

    # ------------------------------------------------------------------ create / settings (step 1)
    @staticmethod
    def _parse(body: dict) -> LobbySettings:
        try:
            return LobbySettings.model_validate(body)
        except ValidationError as e:
            raise Invalid("bad_settings", "Неверные настройки", detail=str(e.errors()[0].get("msg"))[:200]) from None

    @staticmethod
    def _check(s: LobbySettings, party: dict) -> None:
        if not party["min_heroes"] <= s.hero_count <= party["max_heroes"]:
            raise Invalid("party_size", "Количество героев вне диапазона кампании",
                          min=party["min_heroes"], max=party["max_heroes"])
        if s.death_mode not in party["death_modes"]:
            raise Invalid("death_mode_not_allowed", "Кампания не допускает этот режим смерти", allowed=party["death_modes"])

    def create(self, campaign_id: str, version: int, mode: str, settings: dict | None = None) -> dict:
        """D1-07: with `settings` (the launch form) they are validated against the campaign BEFORE anything is
        created — an invalid choice leaves no playthrough behind."""
        if mode not in ("gm", "no_gm", "solo"):
            raise Invalid("bad_mode", "Неизвестный режим", mode=mode)
        from app.store.campaigns import Campaigns
        chosen = self._parse(settings) if settings is not None else None
        pre = party_of(Campaigns(self.store).get_version(campaign_id, version))
        if mode not in pre["modes"]:     # the engine would refuse it at start: never leave an unstartable game
            raise Invalid("mode_not_allowed", "Кампания не допускает этот режим", allowed=pre["modes"])
        if chosen is not None:
            self._check(chosen, pre)
        res = self.plays.create(campaign_id, version, mode)
        pid = res["id"]
        cv = self.plays.version_of(pid)
        party = party_of(cv)
        settings = chosen or LobbySettings(hero_count=party["min_heroes"],
                                           death_mode="permadeath" if "permadeath" in party["death_modes"]
                                           else party["death_modes"][0])
        now = utcnow()
        with self.store.lock, self.store.sm() as db:
            db.add(LobbyRow(playthrough_id=pid, settings_json=settings.model_dump_json(), status="open", revision=0,
                            created_at=now, updated_at=now))
            for i in range(settings.hero_count):
                db.add(SeatRow(playthrough_id=pid, seat_id=f"h{i + 1}", position=i, ready=0))
            db.commit()
        return {"playthrough_id": pid}

    def update_settings(self, pid: str, who: PlayPrincipal, body: dict, expected_revision: int | None) -> None:
        if who.kind != "pc":
            raise Forbidden("forbidden", "Настройки партии меняет только компьютер ведущего/хоста")
        s = self._parse(body)
        self._check(s, party_of(self.plays.version_of(pid)))
        with self.store.lock, self.store.sm() as db:
            r = self._lobby(db, pid)
            self._open(r)
            if expected_revision is not None and expected_revision != r.revision:
                raise Conflict("stale_lobby", "Лобби уже изменилось — обновите", revision=r.revision)
            seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid).order_by(SeatRow.position)))
            for seat in seats[s.hero_count:]:
                if seat.owner is not None:
                    raise Conflict("seat_in_use", "Сначала освободите занятое место", seat=seat.seat_id)
            for seat in seats[s.hero_count:]:
                db.delete(seat)
            for i in range(len(seats), s.hero_count):
                db.add(SeatRow(playthrough_id=pid, seat_id=f"h{i + 1}", position=i, ready=0))
            old = json.loads(r.settings_json)
            if old != s.model_dump():
                for seat in seats[: s.hero_count]:
                    seat.ready = 0                 # everyone confirms the new rules again
            r.settings_json = s.model_dump_json()
            self._bump(r)
            db.commit()

    # ------------------------------------------------------------------ seats (step 2)
    def _owner_check(self, who: PlayPrincipal, seat: SeatRow) -> None:
        if seat.owner != who.label:
            raise Forbidden("not_your_seat", "Это место занято другим участником", seat=seat.seat_id)

    def _may_claim(self, who: PlayPrincipal, mode: str) -> None:
        if who.kind == "hero":
            return
        if who.kind == "pc" and mode == "solo":
            return
        if who.kind == "pc":
            raise Forbidden("phones_required", "В групповой игре каждый герой выбирается на своём телефоне")
        raise Forbidden("forbidden", "Эта роль не занимает место героя")

    def claim(self, pid: str, seat_id: str, who: PlayPrincipal) -> None:
        info, _ = self.plays.load(pid)
        self._may_claim(who, info["mode"])
        with self.store.lock, self.store.sm() as db:
            r = self._lobby(db, pid)
            self._seating(r)
            seat = self._seat(db, pid, seat_id)
            if seat.owner == who.label:
                return                                           # idempotent (reconnect / retry)
            if who.kind == "hero":
                dev = db.get(DeviceRow, who.device_id)
                if dev is None or dev.revoked or dev.playthrough_id != pid:
                    raise Forbidden("forbidden", "Устройство не сопряжено с этой игрой")
                if dev.seat_id is not None and dev.seat_id != seat_id:
                    raise Conflict("device_has_seat", "Это устройство уже заняло другое место", seat=dev.seat_id)
            res = db.execute(update(SeatRow).where(SeatRow.playthrough_id == pid, SeatRow.seat_id == seat_id,
                                                   SeatRow.owner.is_(None)).values(owner=who.label))
            if res.rowcount != 1:
                db.rollback()
                raise Conflict("seat_taken", "Место уже занято", seat=seat_id)
            if who.kind == "hero":
                db.execute(update(DeviceRow).where(DeviceRow.id == who.device_id).values(seat_id=seat_id))
            self._bump(r)
            db.commit()

    def release(self, pid: str, seat_id: str, who: PlayPrincipal) -> None:
        """The owner leaves the seat before start (or the computer frees it, e.g. for a lost phone)."""
        with self.store.lock, self.store.sm() as db:
            r = self._lobby(db, pid)
            self._seating(r)
            seat = self._seat(db, pid, seat_id)
            if seat.owner is None:
                return
            if who.kind != "pc":
                self._owner_check(who, seat)
            if seat.owner.startswith("device:"):
                db.execute(update(DeviceRow).where(DeviceRow.id == seat.owner[7:], DeviceRow.playthrough_id == pid)
                           .values(seat_id=None))
            if r.status == "handover":                 # the hero exists in the game: only the seat is freed
                seat.owner, seat.ready = None, 0
            else:
                seat.owner, seat.hero_json, seat.class_id, seat.ready = None, None, None, 0
            self._bump(r)
            db.commit()

    def set_hero(self, pid: str, seat_id: str, who: PlayPrincipal, body: dict) -> None:
        with self.store.sm() as db:
            if self._lobby(db, pid).status == "handover":
                raise Conflict("hero_exists", "Герой уже есть в игре — займите его место и продолжайте им")
        try:
            draft = HeroDraft.model_validate(body)
        except ValidationError as e:
            raise Invalid("invalid_hero", "Неверные данные героя", detail=str(e.errors()[0].get("msg"))[:200]) from None
        cv = self.plays.version_of(pid)
        rules = _ruleset_stats(cv)
        classes = {c["id"]: c for c in allowed_classes(cv)}
        templates = {t["id"]: t for t in allowed_templates(cv)}
        stats = draft.base_stats
        if draft.template_id:
            t = templates.get(draft.template_id)
            if t is None:
                raise Invalid("template_not_allowed", "Этот готовый герой недоступен в кампании")
            if draft.class_id and draft.class_id != t["class_id"]:
                raise Invalid("invalid_hero", "Класс готового героя изменить нельзя")
            class_id = t["class_id"]
            stats = stats or t["base_stats"]
        else:
            if not draft.class_id or draft.class_id not in classes:
                raise Invalid("class_not_allowed", "Этот класс недоступен в кампании")
            class_id = draft.class_id
            if stats is None:
                raise Invalid("invalid_stats", "Распределите характеристики", budget=rules["budget"])
        validate_stats(rules, dict(stats), ((cv.get("defs") or {}).get(class_id) or {}).get("stat_mods"))
        bonus = {s: n for s, n in (draft.bonus or {}).items() if n}
        free = int(((cv.get("defs") or {}).get(class_id) or {}).get("free_points") or 0)
        if set(bonus) - set(STATS) or any(n < 0 for n in bonus.values()) or sum(bonus.values()) > free:
            raise Invalid("invalid_stats", "Свободных очков у этого класса меньше", free_points=free)
        limit = party_of(cv)["class_limits"].get(class_id)
        hero = {"template_id": draft.template_id, "class_id": class_id, "name": draft.name.strip(),
                "description": draft.description.strip(), "base_stats": dict(stats), "bonus": bonus}
        with self.store.lock, self.store.sm() as db:   # writer lock: the class-limit count and the write are atomic
            r = self._lobby(db, pid)
            self._open(r)
            seat = self._seat(db, pid, seat_id)
            self._owner_check(who, seat)
            if limit is not None and seat.class_id != class_id:
                taken = len(db.scalars(select(SeatRow.seat_id).where(
                    SeatRow.playthrough_id == pid, SeatRow.class_id == class_id, SeatRow.seat_id != seat_id)).all())
                if taken >= limit:
                    raise Conflict("class_limit_reached", "Все места этого класса уже заняты", class_id=class_id,
                                   limit=limit)
            seat.hero_json = json.dumps(hero, ensure_ascii=False)
            seat.class_id = class_id                      # the previous class (if any) is freed here
            seat.ready = 0
            self._bump(r)
            db.commit()

    def set_ready(self, pid: str, seat_id: str, who: PlayPrincipal, ready: bool) -> None:
        with self.store.lock, self.store.sm() as db:
            r = self._lobby(db, pid)
            self._seating(r)
            seat = self._seat(db, pid, seat_id)
            self._owner_check(who, seat)
            if ready and not seat.hero_json:
                raise Conflict("hero_missing", "Сначала выберите или создайте героя", seat=seat_id)
            seat.ready = int(ready)
            self._bump(r)
            db.commit()

    # ------------------------------------------------------------------ start
    def problems(self, pid: str) -> list[dict]:
        with self.store.sm() as db:
            r = self._lobby(db, pid)
            s = LobbySettings.model_validate_json(r.settings_json)
            seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid).order_by(SeatRow.position)))
        out = []
        if len(seats) != s.hero_count:
            out.append({"code": "party_size"})
        for seat in seats:
            if seat.owner is None:
                out.append({"code": "seat_free", "seat": seat.seat_id})
            elif not seat.hero_json:
                out.append({"code": "hero_missing", "seat": seat.seat_id})
            elif not seat.ready:
                out.append({"code": "not_ready", "seat": seat.seat_id})
        return out

    def start(self, pid: str, who: PlayPrincipal) -> dict:
        if who.kind != "pc":
            raise Forbidden("forbidden", "Игру запускает компьютер ведущего/хоста")
        cv = self.plays.version_of(pid)
        party = party_of(cv)
        with self.store.lock:                 # RLock: the store command below re-enters it in this thread
            with self.store.sm() as db:
                r = self._lobby(db, pid)
                status = r.status
                s = LobbySettings.model_validate_json(r.settings_json)
                seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid)
                                        .order_by(SeatRow.position)))
            if status == "open":
                problems = self.problems(pid)
                if problems:
                    raise Conflict("lobby_not_ready", "Не все места готовы", problems=problems)
                counts: dict[str, int] = {}
                for seat in seats:
                    counts[seat.class_id or ""] = counts.get(seat.class_id or "", 0) + 1
                for cid, n in counts.items():
                    lim = party["class_limits"].get(cid)
                    if lim is not None and n > lim:
                        raise Conflict("class_limit_reached", "Превышен лимит класса", class_id=cid, limit=lim)
            heroes = []
            for seat in seats:
                h = json.loads(seat.hero_json or "{}")
                spec: dict[str, Any] = {"id": seat.seat_id, "name": h.get("name", seat.seat_id),
                                        "base_stats": h.get("base_stats"), "bonus": h.get("bonus") or {},
                                        "controller": seat.owner}
                if h.get("template_id"):
                    spec["template_id"] = h["template_id"]
                else:
                    spec["class_id"] = h.get("class_id")
                heroes.append(spec)
            info, _ = self.plays.load(pid)
            cmd = PlayCommand(command_id=f"lobbystart-{pid}"[:64], type="start", expected_revision=info["revision"],
                              payload={"heroes": heroes, "dice_mode": s.dice_mode, "death_mode": s.death_mode})
            if status != "open":
                cmd = cmd.model_copy(update={"expected_revision": 0})   # replay of the stored start result
            res = self.plays.apply(pid, cmd, Actor("gm"))
            if res.get("status") != "committed":
                err = res.get("error") or {}
                raise Conflict(err.get("code", "start_refused"), err.get("message", "Старт отклонён"))
            with self.store.sm() as db:
                r = self._lobby(db, pid)
                if r.status == "open":
                    r.status = "started"
                    self._bump(r)
                    db.commit()
            return res

    # ------------------------------------------------------------------ D1-06: continue with another control
    def switch_control(self, pid: str, who: PlayPrincipal, control: str, again: bool = False) -> dict:
        """Before continuing a SAVED solo / no-GM game, the computer chooses who controls the heroes.

        pc     -> mode solo; every hero is controlled by this computer; every phone paired to this game is
                  revoked (never two controllers of one hero); the lobby stays started.
        phones -> mode no_gm; the heroes wait for phones (controller none) and the lobby enters `handover`:
                  each phone takes the seat of an EXISTING hero (no class or stats are chosen again) and marks
                  ready; `complete_handover` (on resume) writes the controllers. Heroes, positions, inventory,
                  quests, the turn, the rules and the pinned campaign version are untouched — only who controls.
        ``again`` (phones only, also in a game with a GM): the heroes are handed to phones ANEW although phones
        already control them — the way back for a lost, broken or replaced phone. Without it the same happens when a
        hero of a no-GM game has no phone any more (its device was revoked and the computer took the hero).
        Refused while the game is running (resume first saves nothing), for an editor test, without a save, or
        when the campaign does not allow the target mode. Returns {mode, status, revoked: [device ids]}."""
        from app.store.db import PlaythroughRow, PlaythroughSaveRow
        if who.kind != "pc":
            raise Forbidden("forbidden", "Способ управления выбирает компьютер")
        if control not in ("pc", "phones"):
            raise Invalid("bad_control", "Управление: pc или phones")
        info, _ = self.plays.load(pid)
        again = again and control == "phones"
        target = "gm" if again and info["mode"] == "gm" else "solo" if control == "pc" else "no_gm"
        party = party_of(self.plays.version_of(pid))
        if target not in party["modes"]:
            raise Invalid("mode_not_allowed", "Кампания не допускает этот способ игры", allowed=party["modes"])
        revoked: list[str] = []
        with self.store.lock, self.store.sm() as db:
            pr = db.get(PlaythroughRow, pid)
            if pr is None:
                raise NotFound("playthrough_not_found", "Прохождение не найдено", id=pid)
            if pr.test:
                raise Forbidden("forbidden", "Тестовое прохождение не переключается")
            if pr.mode not in ("solo", "no_gm") and not (again and pr.mode == "gm"):
                raise Conflict("control_fixed", "В игре с ведущим управление не переключается")
            if pr.status == "active":
                raise Conflict("game_running", "Способ управления выбирается только при продолжении сохранения")
            save = db.get(PlaythroughSaveRow, pid)
            if save is None:
                raise NotFound("no_save", "У этого прохождения нет сохранения", id=pid)
            r = self._lobby(db, pid)
            if pr.mode == target and r.status != "handover" and not again and not (
                    control == "phones" and self._without_phone(db, pid, json.loads(save.state_json))):
                return {"mode": pr.mode, "status": r.status, "revoked": []}     # nothing to change (idempotent)
            seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid).order_by(SeatRow.position)))
            for d in db.scalars(select(DeviceRow).where(DeviceRow.playthrough_id == pid, DeviceRow.revoked == 0,
                                                         DeviceRow.role == "hero")):
                d.revoked, d.seat_id = 1, None                              # the old phones lose this game
                revoked.append(d.id)
            # … and the codes shown before: whoever kept one would take a hero of the new hand-over
            db.execute(update(InviteRow).where(InviteRow.playthrough_id == pid, InviteRow.role == "hero").values(used=1))
            ctrl = "pc" if control == "pc" else None
            for row in (pr, save):
                st = json.loads(row.state_json)
                if "mode" in st:
                    st["mode"] = target            # the engine's own copy (turn order, secret quests, views)
                for h in st.get("heroes") or []:
                    ch = (st.get("characters") or {}).get(h)
                    if isinstance(ch, dict):
                        ch["controller"] = ctrl
                row.state_json = json.dumps(st, ensure_ascii=False)
            for seat in seats:
                seat.owner, seat.ready = ("pc", 1) if control == "pc" else (None, 0)
            pr.mode = target
            pr.revision += 1                       # clients holding the old control are refused
            r.status = "started" if control == "pc" else "handover"
            self._bump(r)
            db.commit()
            return {"mode": target, "status": r.status, "revoked": revoked}

    @staticmethod
    def _without_phone(db: Any, pid: str, st: dict) -> bool:
        """A hero of the saved game whose controller is not a phone that still belongs to it."""
        live = {f"device:{d}" for d in db.scalars(select(DeviceRow.id).where(
            DeviceRow.playthrough_id == pid, DeviceRow.revoked == 0, DeviceRow.role == "hero"))}
        return any((st.get("characters") or {}).get(h, {}).get("controller") not in live for h in st.get("heroes") or [])

    def handover_problems(self, pid: str) -> list[dict]:
        with self.store.sm() as db:
            seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid).order_by(SeatRow.position)))
        return [{"code": "seat_free", "seat": s.seat_id} if s.owner is None else {"code": "not_ready", "seat": s.seat_id}
                for s in seats if s.owner is None or not s.ready]

    def complete_handover(self, pid: str) -> bool:
        """On resume after `switch_control(phones)`: every hero must have its phone; the controllers are written into
        the save the game continues from. A lobby that is not handing over is left alone. In a game with a GM a hero
        nobody has taken is played at the GM's computer, as after a phone is revoked: one phone is no reason to wait."""
        from app.store.db import PlaythroughRow, PlaythroughSaveRow
        with self.store.lock, self.store.sm() as db:
            r = db.get(LobbyRow, pid)
            if r is None or r.status != "handover":
                return False
            problems = self.handover_problems(pid)
            rows = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid)))
            if problems and db.get(PlaythroughRow, pid).mode != "gm":
                raise Conflict("lobby_not_ready", "Не все герои получили телефон", problems=problems)
            for seat in rows:
                seat.owner, seat.ready = seat.owner or "pc", 1
            seats = {s.seat_id: s.owner for s in rows}
            save = db.get(PlaythroughSaveRow, pid)
            st = json.loads(save.state_json)
            for h in st.get("heroes") or []:
                ch = (st.get("characters") or {}).get(h)
                if isinstance(ch, dict) and h in seats:
                    ch["controller"] = seats[h]
            save.state_json = json.dumps(st, ensure_ascii=False)
            r.status = "started"
            self._bump(r)
            db.commit()
            return True

    # ------------------------------------------------------------------ views
    def view(self, pid: str, who: PlayPrincipal, connected: set[str] | frozenset[str] = frozenset()) -> dict:
        info, _ = self.plays.load(pid)
        cv = self.plays.version_of(pid)
        with self.store.sm() as db:
            r = self._lobby(db, pid)
            seats = list(db.scalars(select(SeatRow).where(SeatRow.playthrough_id == pid).order_by(SeatRow.position)))
            settings, status, rev = json.loads(r.settings_json), r.status, r.revision
        party = party_of(cv)
        out_seats = []
        for seat in seats:
            mine = seat.owner is not None and seat.owner == who.label
            h = json.loads(seat.hero_json) if seat.hero_json else None
            hero = None
            if h is not None:
                hero = {"name": h["name"], "class_id": h["class_id"], "template_id": h.get("template_id"),
                        "description": h.get("description", "")}
                if mine or who.kind == "pc":
                    hero["base_stats"], hero["bonus"] = h["base_stats"], h.get("bonus") or {}
            out_seats.append({
                "seat": seat.seat_id, "position": seat.position, "claimed": seat.owner is not None, "mine": mine,
                "owner_kind": None if seat.owner is None else ("pc" if seat.owner == "pc" else "device"),
                "connected": seat.owner == "pc" or (seat.owner in connected if seat.owner else False),
                "hero": hero, "ready": bool(seat.ready)})
        camp = cv.get("campaign") or {}
        return {"playthrough_id": pid, "mode": info["mode"], "status": status, "revision": rev,
                "campaign": {"id": info["campaign_id"], "version": info["campaign_version"], "name": camp.get("name"),
                             "voice": voice_coverage(cv, media.available_ids(self.store))},
                "settings": settings,
                "party": {"min_heroes": party["min_heroes"], "max_heroes": party["max_heroes"],
                          "death_modes": party["death_modes"], "class_limits": party["class_limits"],
                          "modes": party["modes"]},
                "classes": allowed_classes(cv), "templates": allowed_templates(cv), "rules": _ruleset_stats(cv),
                "seats": out_seats, "problems": (self.problems(pid) if status == "open" else
                             self.handover_problems(pid) if status == "handover" else []),
                "you": {"kind": who.kind, "seat": next((s["seat"] for s in out_seats if s["mine"]), None)}}
