"""Minimal ordered schema migrations with a backup before any upgrade (ADR-0004).

Version 0 = M0 database (sessions + commands, no schema_version table).
A fresh database is created at the latest version directly.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import Engine, inspect, text

LATEST = 2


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


MIGRATIONS: dict[int, Callable[[Engine], None]] = {1: _m1, 2: _m2}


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
    """Consistent online copy via the SQLite backup API (safe with WAL)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / f"tabletop-{datetime.now():%Y%m%d-%H%M%S}-{tag}.db"
    with sqlite3.connect(db_path) as src, sqlite3.connect(dst) as out:
        src.backup(out)
    return dst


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
