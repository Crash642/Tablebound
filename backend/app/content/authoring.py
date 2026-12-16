"""User content storage (N3 table sets, N4 scenario drafts) — separate from built-in content.

Drafts are editable and may be incomplete (their problems are stored with them); a published
version is immutable and is the only thing a campaign can start from. Publishing validates
everything again and writes the version in ONE transaction: no half-published version.

Ids: table set `ts_<hex>`, draft `sd_<hex>`, published scenario `u_<draft hex>_v<n>` — the `u_`
prefix routes adv.start through `load_user_scenario` (app.adventure.scenario.set_user_loader).
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from app.adventure.scenario import CURRENT_LOCK, parse_scenario
from app.content.analysis import analyze, control_playthrough
from app.content.compose import CompileError, compile_document
from app.content.entities import installed_entities
from app.content.templates import TEMPLATES
from app.domain.state import ContentLock
from app.library.manifest import CONTEXT, Problem
from app.library.registry import context_fits
from app.storage.db import ScenarioDraftRow, ScenarioVersionRow, TableSetRow, TableSetVersionRow, utcnow

SET_FORMAT = "tb.tableset@1"


def _probs(ps: list[Problem]) -> list[dict[str, str]]:
    return [p.model_dump() for p in ps]


# --- N3: table sets --------------------------------------------------------------------------------

class SetDoc(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    format: str
    title: str = Field(min_length=1, max_length=80)
    context: str = Field(pattern=CONTEXT)
    rules: Literal["m1.v1"] = "m1.v1"  # free table = the M1 GM rules (no scripted adventure)
    allow: list[str] = Field(default_factory=list, max_length=50)  # explicit per-ref exceptions
    maps: list[str] = Field(default_factory=list, max_length=100)
    entities: list[str] = Field(default_factory=list, max_length=500)
    templates: list[str] = Field(default_factory=list, max_length=20)


def validate_set(lib, raw: Any, db=None) -> tuple[SetDoc | None, list[Problem]]:
    try:
        doc = SetDoc.model_validate(raw)
    except ValidationError as e:
        return None, [Problem(path=".".join(str(x) for x in err["loc"]) or "(root)", code="schema",
                              message=str(err["msg"])) for err in e.errors()[:20]]
    probs: list[Problem] = []
    if doc.format != SET_FORMAT:
        probs.append(Problem(path="format", code="unsupported_format", message=f"ожидается {SET_FORMAT}"))
    if not doc.maps:
        probs.append(Problem(path="maps", code="empty_set", message="в наборе нет ни одной карты"))
    allow = tuple(doc.allow)
    for i, ref in enumerate(doc.maps):
        pr = lib.check_ref(ref, category="map", context=doc.context, allow=allow, path=f"maps[{i}]", db=db)
        if pr:
            probs.append(pr)
    ents = installed_entities(lib, db)
    for i, ref in enumerate(doc.entities):
        hit = ents.get(ref)
        if hit is None:
            probs.append(Problem(path=f"entities[{i}]", code="unknown_entity", message=f"{ref} не установлен"))
        elif not (context_fits(hit[2], doc.context) or ref in allow):
            probs.append(Problem(path=f"entities[{i}]", code="out_of_context",
                                 message=f"{ref} не относится к контексту {doc.context}; добавьте его явно в allow"))
    for i, t in enumerate(doc.templates):
        if t not in TEMPLATES:
            probs.append(Problem(path=f"templates[{i}]", code="unsupported_template", message=f"шаблон {t} не поддерживается"))
    for i, ref in enumerate(doc.allow):
        if ref not in doc.maps and ref not in doc.entities:
            probs.append(Problem(path=f"allow[{i}]", code="unused_allow", message="исключение не используется в наборе"))
    return doc, probs


def save_set(lib, set_id: str | None, raw: Any) -> dict[str, Any]:
    with lib.sm() as db:
        doc, probs = validate_set(lib, raw, db)
        title = (doc.title if doc else str((raw or {}).get("title") or "Набор"))[:80] if isinstance(raw, dict) else "Набор"
        now = utcnow()
        if set_id is None:
            set_id = f"ts_{uuid.uuid4().hex[:12]}"
            db.add(TableSetRow(id=set_id, title=title, doc_json=json.dumps(raw, ensure_ascii=False),
                               problems_json=json.dumps(_probs(probs), ensure_ascii=False), created_at=now,
                               updated_at=now))
        else:
            row = db.get(TableSetRow, set_id)
            if row is None:
                raise KeyError(set_id)
            row.title, row.doc_json = title, json.dumps(raw, ensure_ascii=False)
            row.problems_json, row.updated_at = json.dumps(_probs(probs), ensure_ascii=False), now
        db.commit()
    return {"id": set_id, "problems": _probs(probs)}


def publish_set(lib, set_id: str) -> dict[str, Any]:
    with lib.lock, lib.sm() as db:  # installed-check and version write atomic w.r.t. pack removal
        row = db.get(TableSetRow, set_id)
        if row is None:
            raise KeyError(set_id)
        raw = json.loads(row.doc_json)
        doc, probs = validate_set(lib, raw, db)
        if probs or doc is None:
            raise CompileError(probs)
        n = (db.scalar(select(func.max(TableSetVersionRow.n)).where(TableSetVersionRow.set_id == set_id)) or 0) + 1
        lock = lib.make_lock(f"tableset:{set_id}@{n}", doc.maps, allowed_maps=doc.maps,
                             allowed_entities=doc.entities, db=db)
        ents = installed_entities(lib, db)
        for r in doc.entities:
            lock.packs.setdefault(r.split(":", 1)[0], ents[r][1])
        db.add(TableSetVersionRow(set_id=set_id, n=n, doc_json=row.doc_json, lock_json=lock.model_dump_json(),
                                  created_at=utcnow()))
        db.commit()
    return {"id": set_id, "version": n, "lock": json.loads(lock.model_dump_json())}


def set_version(lib, set_id: str, n: int) -> tuple[SetDoc, ContentLock]:
    with lib.sm() as db:
        row = db.get(TableSetVersionRow, (set_id, n))
        if row is None:
            raise KeyError(f"{set_id}@{n}")
        return SetDoc.model_validate_json(row.doc_json), ContentLock.model_validate_json(row.lock_json)


def check_lock_installed(lib, lock: ContentLock) -> list[Problem]:
    """Before a start: every pinned asset is still installed in its exact version."""
    out = []
    for ref in lock.assets:
        if lib.locked(lock, ref) is None:
            out.append(Problem(path=ref, code="pinned_missing", message=f"закреплённая версия {ref} не установлена"))
    return out


# --- N4: scenario drafts ----------------------------------------------------------------------------

def _draft_problems(lib, raw: Any, draft_id: str, db=None) -> tuple[list[Problem], dict | None, Any]:
    """Full validation of a draft without storing a version: compile + analysis."""
    try:
        scn_json, lock = compile_document(lib, raw, f"u_{draft_id[3:]}_check", f"draft:{draft_id}", db=db)
    except CompileError as e:
        return e.problems, None, None
    tok = CURRENT_LOCK.set(lock)
    try:
        scn = parse_scenario(json.dumps(scn_json, ensure_ascii=False))
    finally:
        CURRENT_LOCK.reset(tok)
    rep, probs = analyze(scn)
    return probs, {"scenario": scn_json, "lock": lock, "analysis": rep.as_dict(), "parsed": scn}, None


class BlindDraft(Exception):
    """A blind draft is touched only by the blind path until the owner reveals it."""


def save_draft(lib, draft_id: str | None, raw: Any, origin: str = "author", blind: bool = False) -> dict[str, Any]:
    with lib.sm() as db:
        now = utcnow()
        if draft_id is None:
            draft_id = f"sd_{uuid.uuid4().hex[:12]}"
            row = ScenarioDraftRow(id=draft_id, title="", doc_json="{}", problems_json="[]", origin=origin,
                                   blind=int(blind), created_at=now, updated_at=now)
            db.add(row)
        else:
            row = db.get(ScenarioDraftRow, draft_id)
            if row is None:
                raise KeyError(draft_id)
            if row.blind:
                raise BlindDraft(draft_id)
        probs, _, _ = _draft_problems(lib, raw, draft_id, db)
        title = raw.get("title") if isinstance(raw, dict) and isinstance(raw.get("title"), str) else "Черновик"
        row.title, row.doc_json = title[:80] or "Черновик", json.dumps(raw, ensure_ascii=False)
        row.problems_json, row.updated_at = json.dumps(_probs(probs), ensure_ascii=False), now
        db.commit()
    return {"id": draft_id, "problems": _probs(probs)}


def publish_draft(lib, draft_id: str, *, blind_path: bool = False) -> dict[str, Any]:
    """Validate, analyse, replay a control path on the real engine, then write ONE immutable version.
    The library lock is held so a pinned pack version cannot be removed between check and write."""
    with lib.lock, lib.sm() as db:
        row = db.get(ScenarioDraftRow, draft_id)
        if row is None:
            raise KeyError(draft_id)
        if row.blind and not blind_path:  # its report (path to the ending) would be a spoiler (QA F3)
            raise BlindDraft(draft_id)
        raw = json.loads(row.doc_json)
        n = (db.scalar(select(func.max(ScenarioVersionRow.n)).where(ScenarioVersionRow.draft_id == draft_id)) or 0) + 1
        sid = f"u_{draft_id[3:]}_v{n}"
        try:
            scn_json, lock = compile_document(lib, raw, sid, f"scenario:{sid}", db=db)
        except CompileError:
            raise
        tok = CURRENT_LOCK.set(lock)
        try:
            scn = parse_scenario(json.dumps(scn_json, ensure_ascii=False))
        finally:
            CURRENT_LOCK.reset(tok)
        rep, probs = analyze(scn)
        if probs:
            raise CompileError(probs)
        if row.blind:  # the players see a neutral title; the real one stays on the author surface
            scn_json["title"] = "Приключение-сюрприз"
            lock.blind = True
        ctl = control_playthrough(scn)
        if not ctl["ok"]:
            raise CompileError([Problem(path="nodes", code="control_failed",
                                        message=f"контрольное прохождение на движке не дошло до концовки: {ctl['reason']}")])
        report = {"analysis": rep.as_dict(), "control": {"ending": ctl["ending"], "steps": len(ctl["steps"]),
                                                         "path": ctl["steps"]}}
        db.add(ScenarioVersionRow(scenario_id=sid, draft_id=draft_id, n=n,
                                  compiled_json=json.dumps(scn_json, ensure_ascii=False),
                                  lock_json=lock.model_dump_json(), report_json=json.dumps(report, ensure_ascii=False),
                                  created_at=utcnow()))
        db.commit()
    return {"scenario_id": sid, "version": n, "report": report}


def discard_blind(lib, draft_id: str) -> None:
    """Undo a blind start that could not create its campaign: the blind draft and its versions go,
    so no ghost adventure is left behind (follow-up E1/AI-blind; also used by the procedural path)."""
    with lib.lock, lib.sm() as db:
        row = db.get(ScenarioDraftRow, draft_id)
        if row is None or not row.blind:
            return
        for v in db.scalars(select(ScenarioVersionRow).where(ScenarioVersionRow.draft_id == draft_id)).all():
            db.delete(v)
        db.delete(row)
        db.commit()


def user_loader(lib):
    """For set_user_loader: published version -> (compiled JSON, its lock). Drafts are never loadable."""
    def load(scenario_id: str) -> tuple[str, ContentLock]:
        with lib.sm() as db:
            row = db.get(ScenarioVersionRow, scenario_id)
            if row is None:
                raise KeyError(scenario_id)
            return row.compiled_json, ContentLock.model_validate_json(row.lock_json)
    return load
