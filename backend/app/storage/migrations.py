"""Minimal ordered schema migrations with a backup before any upgrade (ADR-0004).

Version 0 = M0 database (sessions + commands, no schema_version table).
A fresh database is created at the latest version directly.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import Engine, inspect, text

LATEST = 5


def _m1(engine: Engine) -> None:
    """M1: idempotency payload hash + initiator on commands; all new tables."""
    from app.storage.db import Base

    with engine.begin() as c:
        cols = {col["name"] for col in inspect(c).get_columns("commands")}
        if "payload_hash" not in cols:
            c.execute(text("ALTER TABLE commands ADD COLUMN payload_hash VARCHAR(64)"))
        if "initiator" not in cols:
            c.execute(text("ALTER TABLE commands ADD COLUMN initiator VARCHAR(64)"))
        # Snapshots: M0 scenes had no fog and were fully visible. The M1 default (fog on, nothing
        # revealed) would silently black out an upgraded map, so M0 scenes get fog disabled.
        for sid, raw in c.execute(text("SELECT id, state_json FROM sessions")).all():
            state = json.loads(raw)
            for scene in state.get("scenes", {}).values():
                scene.setdefault("fog", {"enabled": False, "version": 0})
            state.setdefault("name", "Кампания из прошлой версии")
            c.execute(text("UPDATE sessions SET state_json = :j WHERE id = :id"),
                      {"j": json.dumps(state, ensure_ascii=False), "id": sid})
    Base.metadata.create_all(engine)


def _m2(engine: Engine) -> None:
    """G1: adventure save slots (new table only; snapshots gain an optional field)."""
    from app.storage.db import Base

    Base.metadata.create_all(engine)


def _m3(engine: Engine) -> None:
    """G0: calibration moves from snapshots to hardware profiles; campaign metadata; shared saves.

    Runs in one transaction after the backup taken by migrate(), and is idempotent: a rerun finds
    snapshots without `projection`, existing meta rows and already copied saves, and adds nothing.
    """
    from app.domain.state import ProjectionProfile
    from app.services import settings as settings_svc
    from app.services.hardware import BUILTIN_ID, same_geometry
    from app.storage.db import Base, utcnow

    Base.metadata.create_all(engine)  # campaign_meta, saves
    now = utcnow()
    with engine.begin() as c:
        profiles: dict[str, ProjectionProfile] = {
            pid: ProjectionProfile.model_validate_json(raw)
            for pid, raw in c.execute(text("SELECT id, profile_json FROM projection_profiles")).all()}

        def put_profile(p: ProjectionProfile) -> None:
            c.execute(text("INSERT OR REPLACE INTO projection_profiles (id, name, profile_json, updated_at) "
                           "VALUES (:id, :name, :j, :t)"), {"id": p.id, "name": p.name, "j": p.model_dump_json(), "t": now})
            profiles[p.id] = p

        def profile_for(name: str, cal: ProjectionProfile) -> str:
            # same id first (it was loaded from or saved as that profile), then any equal geometry,
            # then the built-in default; otherwise a new profile named after the campaign.
            builtin = profiles.get(BUILTIN_ID, ProjectionProfile())
            candidates = ([profiles[cal.id]] if cal.id in profiles else []) + list(profiles.values()) + [builtin]
            match = next((p for p in candidates if same_geometry(p, cal)), None)
            if match is None:
                pid = f"m3-{len(profiles) + 1}"
                while pid in profiles:
                    pid += "x"
                put_profile(cal.model_copy(update={"id": pid, "name": f"Из кампании «{name}»"[:80]}))
                return pid
            if cal.physically_verified and not match.physically_verified:
                # the ruler check was made on exactly this geometry: keep it
                put_profile(match.model_copy(update={"physically_verified": True}))
            return match.id

        active = c.execute(text("SELECT value FROM app_settings WHERE key = 'active_session'")).scalar()
        active_profile = None
        for sid, raw in c.execute(text("SELECT id, state_json FROM sessions")).all():
            state = json.loads(raw)
            stamps = c.execute(text("SELECT MIN(created_at), MAX(created_at) FROM commands WHERE session_id = :s"),
                               {"s": sid}).one()
            pid = None
            if "projection" in state:
                pid = profile_for(state.get("name", sid), ProjectionProfile.model_validate(state.pop("projection")))
                c.execute(text("UPDATE sessions SET state_json = :j WHERE id = :id"),
                          {"j": json.dumps(state, ensure_ascii=False), "id": sid})
            if sid == active:
                active_profile = pid
            adv = state.get("adventure")
            c.execute(text(
                "INSERT OR IGNORE INTO campaign_meta (session_id, mode, scenario_id, projection_profile_id, "
                "last_setup_json, created_at, last_played_at) VALUES (:s, :m, :sc, :p, NULL, :c, :l)"),
                {"s": sid, "m": "adventure" if adv else "table", "sc": adv.get("scenario_id") if adv else None,
                 "p": pid, "c": stamps[0] or now, "l": stamps[1] or now})

        if active_profile is not None:  # the global default = the profile of the last active campaign
            raw = c.execute(text("SELECT value FROM app_settings WHERE key = :k"), {"k": settings_svc.KEY}).scalar()
            cfg = settings_svc.parse(raw)
            cfg.hardware.default_profile_id = active_profile
            c.execute(text("INSERT OR REPLACE INTO app_settings (key, value) VALUES (:k, :v)"),
                      {"k": settings_svc.KEY, "v": json.dumps(cfg.dump(), ensure_ascii=False)})

        # G1 slots -> shared saves (the old table stays as it is, as a fallback)
        if "adventure_saves" in inspect(c).get_table_names():
            for sid, slot, label, sj, fj, at in c.execute(text(
                    "SELECT session_id, slot, label, state_json, fog_json, created_at FROM adventure_saves")).all():
                c.execute(text(
                    "INSERT OR IGNORE INTO saves (id, session_id, kind, slot, label, schema, state_json, fog_json, "
                    "created_at) VALUES (:id, :s, 'manual', :slot, :label, 2, :sj, :fj, :at)"),
                    {"id": f"m3-{sid}-{slot}"[:64], "s": sid, "slot": slot, "label": label, "sj": sj, "fj": fj, "at": at})


def _m4(engine: Engine) -> None:
    """A1 (night slice): content pack index and import journal; new tables only. Snapshots gain the
    optional `content_lock` field, absent in old ones."""
    from app.storage.db import Base

    Base.metadata.create_all(engine)


def _m5(engine: Engine) -> None:
    """N3/N4 (night slice): table sets and user scenarios (drafts + immutable versions); new tables only."""
    from app.storage.db import Base

    Base.metadata.create_all(engine)


MIGRATIONS: dict[int, Callable[[Engine], None]] = {1: _m1, 2: _m2, 3: _m3, 4: _m4, 5: _m5}


def _current_version(engine: Engine) -> int | None:
    """None = empty database (nothing to migrate or back up)."""
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    if not tables:
        return None
    if "schema_version" not in tables:
        return 0
    with engine.connect() as c:
        return int(c.execute(text("SELECT version FROM schema_version")).scalar_one())


def _set_version(engine: Engine, v: int) -> None:
    with engine.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"))
        c.execute(text("DELETE FROM schema_version"))
        c.execute(text("INSERT INTO schema_version (version) VALUES (:v)"), {"v": v})


def backup(db_path: Path, backup_dir: Path, tag: str) -> Path:
    """Consistent online copy via the SQLite backup API (safe with WAL).

    The copy is made in a temporary file (a dot name, not *.db) and gets a backup name only once it
    is complete and passes quick_check: a failed copy (an SQLite error, a full disk, a killed
    process) never looks like a backup. Publishing never replaces a file, so no earlier backup is
    overwritten (a restart, or a second migrator, in the same second gets the next free name).
    """
    backup_dir.mkdir(parents=True, exist_ok=True)
    stem = f"tabletop-{datetime.now():%Y%m%d-%H%M%S}-{tag}"
    fd, name = tempfile.mkstemp(prefix=f".{stem}-", suffix=".partial", dir=backup_dir)
    os.close(fd)
    tmp = Path(name)
    try:
        with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(tmp)) as out:
            src.backup(out)
            check = out.execute("PRAGMA quick_check").fetchone()[0]
        if check != "ok":
            raise sqlite3.DatabaseError(f"backup copy failed quick_check: {check}")
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        n = 1
        while True:
            dst = backup_dir / (f"{stem}.db" if n == 1 else f"{stem}-{n}.db")
            try:  # atomic and never replacing: Windows rename refuses an existing name, link everywhere
                if os.name == "nt":
                    os.rename(tmp, dst)
                else:
                    os.link(tmp, dst)
                return dst
            except FileExistsError:
                n += 1
    finally:
        tmp.unlink(missing_ok=True)


def migrate(engine: Engine, db_path: Path, backup_dir: Path) -> None:
    from app.storage.db import Base

    v = _current_version(engine)
    if v is None:
        Base.metadata.create_all(engine)
        _set_version(engine, LATEST)
        return
    if v > LATEST:
        raise RuntimeError(f"База данных новее программы (схема {v} > {LATEST}). Обновите приложение.")
    if v == LATEST:
        return
    backup(db_path, backup_dir, f"before-v{LATEST}")
    for target in range(v + 1, LATEST + 1):
        MIGRATIONS[target](engine)
        _set_version(engine, target)
