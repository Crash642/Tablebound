"""Format-2 store (rules v2, ADR-0012 §4): a NEW SQLite file `tablebound2.db` in the data folder.

The prototype database (`tabletop.db`, see legacy.py) is never opened here, never converted and never
modified. A file named tablebound2.db that is not a format-2 store is refused unchanged.

Schema version 1. Tables:
  definitions          library definitions; every edit is a new (id, version) row, the previous one is
                       marked superseded. A partial UNIQUE index on norm_name over current rows makes the
                       human name unique atomically (create / rename / clone / batch / import / races).
  maps                 prepared maps, versioned the same way (unique current name).
  campaigns            editable drafts (unique name).
  campaign_versions    immutable local publications (content_hash); library edits never touch them.
  playthroughs         live state + revision (transactional for reconnect; NOT the resumable snapshot).
  playthrough_commands idempotency log: (playthrough_id, command_id) unique, payload hash, stored result.
  playthrough_saves    PRIMARY KEY playthrough_id -> exactly one snapshot, written only by save-and-finish.
  asset_meta           licence/attribution of local media (export packs only distributable licences).
  store_meta           format / schema / seeding facts.
Kept infrastructure tables (their ORM models live in app.storage.db, the metadata is copied here), used by
settings / assets / projection profiles / the projection table session on this file:
app_settings, assets, projection_profiles, table_sessions, table_commands. (Files written before 2026-12-18
may still hold the tables `devices` / `pairing_codes` of the removed projection-remote pairing; nothing
reads them.)
Other modules may add their own tables on this engine (app.play.db, app.store.media).
"""

from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
import threading
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Index, Integer, MetaData, String, Text, create_engine, event, text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.store.errors import StoreFormatError

DB_NAME = "tablebound2.db"
FORMAT = 2
SCHEMA = 1
INFRA_TABLES = ("app_settings", "assets", "projection_profiles", "table_sessions", "table_commands")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Base(DeclarativeBase):
    metadata = MetaData()


class StoreMeta(Base):
    __tablename__ = "store_meta"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class DefinitionRow(Base):
    __tablename__ = "definitions"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    subtype: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    norm_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    setting: Mapped[str] = mapped_column(String(32), nullable=False)
    data_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    superseded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ux_definitions_name_current", "norm_name", unique=True, sqlite_where=text("superseded = 0")),
        Index("ux_definitions_id_current", "id", unique=True, sqlite_where=text("superseded = 0")),
    )


class MapRow(Base):
    __tablename__ = "maps"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    norm_name: Mapped[str] = mapped_column(String(160), nullable=False)
    data_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    superseded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("ux_maps_name_current", "norm_name", unique=True, sqlite_where=text("superseded = 0")),
        Index("ux_maps_id_current", "id", unique=True, sqlite_where=text("superseded = 0")),
    )


class CampaignRow(Base):
    __tablename__ = "campaigns"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    norm_name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    prep: Mapped[str] = mapped_column(String(16), nullable=False)
    data_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)
    rev: Mapped[int] = mapped_column(Integer, nullable=False, default=1)   # optimistic edit check


class CampaignVersionRow(Base):
    __tablename__ = "campaign_versions"
    campaign_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    data_json: Mapped[str] = mapped_column(Text, nullable=False)        # CampaignVersion JSON
    card_json: Mapped[str] = mapped_column(Text, nullable=False)        # public launch card (no spoilers)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class PlaythroughRow(Base):
    __tablename__ = "playthroughs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    campaign_version: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    test: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state_json: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False)    # active | finished
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class PlaythroughCommandRow(Base):
    __tablename__ = "playthrough_commands"
    playthrough_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    command_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    initiator: Mapped[str] = mapped_column(String(80), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class PlaythroughSaveRow(Base):
    __tablename__ = "playthrough_saves"
    playthrough_id: Mapped[str] = mapped_column(String(64), primary_key=True)   # exactly one per playthrough
    campaign_id: Mapped[str] = mapped_column(String(96), nullable=False)
    campaign_version: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state_json: Mapped[str] = mapped_column(Text, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False)     # public card of the save
    saved_at: Mapped[str] = mapped_column(String(32), nullable=False)


class AssetMetaRow(Base):
    __tablename__ = "asset_meta"
    asset_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    license: Mapped[str] = mapped_column(String(40), nullable=False)       # see transfer.DISTRIBUTABLE
    author: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    attribution: Mapped[str] = mapped_column(Text, nullable=False, default="")


def _copy_infra_tables() -> None:
    """The kept infrastructure models (app.storage.db) are created in this file with the store's tables."""
    from app.storage import db as infra

    for name in INFRA_TABLES:
        if name not in Base.metadata.tables:
            infra.Base.metadata.tables[name].to_metadata(Base.metadata)


_copy_infra_tables()


@dataclass
class Store:
    data_dir: Path
    engine: Engine
    sm: sessionmaker[Session]
    created: bool                      # True when this open created the file (first run of format 2)
    seed_report: dict = field(default_factory=dict)
    builtin_report: dict = field(default_factory=dict)
    # One writer at a time inside the process (the instance lock gives one process per folder): no
    # SQLITE_BUSY_SNAPSHOT on read-then-write; the unique indexes stay the authority for uniqueness.
    lock: threading.RLock = field(default_factory=threading.RLock)

    @property
    def path(self) -> Path:
        return self.data_dir / DB_NAME

    @property
    def assets_dir(self) -> Path:
        return self.data_dir / "assets"

    def meta(self, key: str) -> str | None:
        with self.sm() as db:
            row = db.get(StoreMeta, key)
            return row.value if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.sm() as db:
            row = db.get(StoreMeta, key)
            if row is None:
                db.add(StoreMeta(key=key, value=value))
            else:
                row.value = value
            db.commit()

    def close(self) -> None:
        self.engine.dispose()   # WAL checkpointed on the last connection close


def inspect_file(path: Path) -> tuple[int, int] | None:
    """(format, schema) of an existing file read strictly read-only, None if it is not a format-2 store."""
    uri = "file:" + path.resolve().as_posix() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='store_meta'").fetchone():
                return None
            rows = dict(c.execute("SELECT key, value FROM store_meta").fetchall())
    except sqlite3.DatabaseError:
        return None
    try:
        return int(rows["format"]), int(rows["schema"])
    except (KeyError, ValueError):
        return None


def open_store(data_dir: Path | str, *, take_lock: bool = False, seed: bool = True,
               builtin: bool = False) -> Store:
    """Open (or safely create) the format-2 store of a data folder.

    builtin=True (the application does this) also publishes the built-in campaigns into a newly created,
    seeded store, and on an EXISTING store upgrades the built-in content a newer build corrected
    (app.store.content_upgrade: backup first, owner edits and pinned versions kept); library-level callers
    and tests get the bare core seed.

    take_lock=True takes the one-instance-per-folder lock (app.storage.instance_lock) before the file is
    touched. An existing tablebound2.db that is not format 2 or has a newer schema is refused and left as is.
    seed=True imports the original core library on the FIRST creation only (library.seed_core).
    """
    data_dir = Path(data_dir)
    if take_lock:
        from app.storage import instance_lock

        instance_lock.acquire(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / DB_NAME
    created = not path.exists() or path.stat().st_size == 0
    if not created:
        info = inspect_file(path)
        if info is None:
            raise StoreFormatError("Файл tablebound2.db не является хранилищем формата 2; он оставлен без изменений.")
        fmt, schema = info
        if fmt != FORMAT:
            raise StoreFormatError(f"Хранилище формата {fmt}, ожидается {FORMAT}; файл оставлен без изменений.")
        if schema > SCHEMA:
            raise StoreFormatError(f"Хранилище новее программы (схема {schema} > {SCHEMA}). Обновите приложение.")
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):  # durability + sane concurrency for a local single-writer app
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=FULL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    sm = sessionmaker(engine, expire_on_commit=False)
    store = Store(data_dir=data_dir, engine=engine, sm=sm, created=created)
    if created:
        with sm() as db:
            db.add_all([StoreMeta(key="format", value=str(FORMAT)), StoreMeta(key="schema", value=str(SCHEMA)),
                        StoreMeta(key="created_at", value=utcnow())])
            db.commit()
        if seed:
            from app.store.library import Library

            store.seed_report = Library(store).seed_core()
            if builtin:
                store.builtin_report = _install_builtin(store)
    elif seed and builtin:
        store.builtin_report = _upgrade_builtin(store)
    return store


def _install_builtin(store: Store) -> dict:
    """Built-in campaigns (Black Tower, demo adventures) published into a NEW store right after the core seed,
    so the launch catalog of a clean data folder is not empty. Never blocks startup: a failure is logged and
    reported; the store stays usable (the campaigns can be installed again later, the call is idempotent)."""
    try:
        from app.game.builtin_campaigns import install_builtin
        from app.store.content_upgrade import record_fresh_install

        report = install_builtin(store)
        record_fresh_install(store)
        return report
    except Exception as e:  # noqa: BLE001 - startup must survive a broken built-in folder
        logging.getLogger("tablebound.store").exception("built-in campaigns not installed")
        return {"error": type(e).__name__}


def _upgrade_builtin(store: Store) -> dict:
    """An EXISTING store: bring corrected built-in content (library entries, built-in campaigns) up to this build
    without touching the owner's edits or the versions their playthroughs pinned (app.store.content_upgrade).
    Never blocks startup: a failure is logged and reported."""
    try:
        from app.store.content_upgrade import upgrade_builtin_content

        return upgrade_builtin_content(store)
    except Exception as e:  # noqa: BLE001 - startup must survive a broken built-in folder
        logging.getLogger("tablebound.store").exception("built-in content not upgraded")
        return {"error": type(e).__name__}


def backup(store: Store, tag: str) -> Path:
    """Consistent online copy via the SQLite backup API (safe with WAL) into <data>/backups.

    Same discipline as the prototype backup (ADR-0004): the copy is a dot-named *.partial until it is
    complete and passes quick_check, then it is renamed to a free name; an earlier backup is never replaced.
    """
    backup_dir = store.data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stem = f"tablebound2-{datetime.now():%Y%m%d-%H%M%S}-{tag}"
    fd, name = tempfile.mkstemp(prefix=f".{stem}-", suffix=".partial", dir=backup_dir)
    os.close(fd)
    tmp = Path(name)
    try:
        with closing(sqlite3.connect(store.path)) as src, closing(sqlite3.connect(tmp)) as out:
            src.backup(out)
            check = out.execute("PRAGMA quick_check").fetchone()[0]
        if check != "ok":
            raise sqlite3.DatabaseError(f"backup copy failed quick_check: {check}")
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        n = 1
        while True:
            dst = backup_dir / (f"{stem}.db" if n == 1 else f"{stem}-{n}.db")
            try:
                if os.name == "nt":
                    os.rename(tmp, dst)
                else:
                    os.link(tmp, dst)
                return dst
            except FileExistsError:
                n += 1
    finally:
        tmp.unlink(missing_ok=True)
