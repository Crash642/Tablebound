"""SQLite persistence: transactional campaign snapshot + command history + side tables.

Large or growing data lives in its own tables, not in the snapshot:
fog masks (small PNG blobs per version), dice rolls, event executions.
Map images live as files in data/assets (only metadata here). See ADR-0002, ADR-0004.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Integer, LargeBinary, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    """One campaign and its live play state."""

    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state_json: Mapped[str] = mapped_column(Text, nullable=False)


class CommandRow(Base):
    """Applied (or rejected) commands; (session_id, command_id) makes retries idempotent."""

    __tablename__ = "commands"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    command_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    # sha256 of type+payload: the same command_id with a different payload is refused.
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    initiator: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class AssetRow(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 hex (dedupe key)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(32), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    rel_path: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class FogMaskRow(Base):
    __tablename__ = "fog_masks"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scene_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    png: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class DiceRollRow(Base):
    __tablename__ = "dice_rolls"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    command_id: Mapped[str] = mapped_column(String(64), nullable=False)
    visibility: Mapped[str] = mapped_column(String(8), nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class EventExecutionRow(Base):
    __tablename__ = "event_executions"
    execution_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    definition_id: Mapped[str] = mapped_column(String(64), nullable=False)
    triggering_command_id: Mapped[str] = mapped_column(String(64), nullable=False)
    initiator: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # committed (rejected ones are not stored)
    cause: Mapped[str] = mapped_column(String(32), nullable=False)  # manual | story_beat.entered:<id>
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class ProjectionProfileRow(Base):
    """Saved calibration profiles per physical table, shared by all campaigns."""

    __tablename__ = "projection_profiles"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    profile_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class DeviceRow(Base):
    """Paired LAN devices (GM remote now; players later). Only a hash of the token is stored."""

    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    last_seen_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PairingCodeRow(Base):
    __tablename__ = "pairing_codes"
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[str] = mapped_column(String(32), nullable=False)
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class HeroSeatRow(Base):
    """Follow-up E3: a phone bound to ONE hero of ONE campaign (schema 6). Created with the invitation
    (device_id empty); the pairing that consumes the code fills device_id in the same transaction.
    `host` is a separate, session-scoped capability (save / pause), never GM or author rights."""

    __tablename__ = "hero_seats"
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    hero_id: Mapped[str] = mapped_column(String(64), nullable=False)
    host: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AdventureSaveRow(Base):
    """G1 save slots (schema 2). Since schema 3 the slots live in `saves`; migration v3 copies
    them there and leaves this table untouched as a fallback. Nothing writes to it any more."""

    __tablename__ = "adventure_saves"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    state_json: Mapped[str] = mapped_column(Text, nullable=False)
    fog_json: Mapped[str] = mapped_column(Text, nullable=False)  # {scene_id: base64 png}
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class CampaignMetaRow(Base):
    """What the shell knows about a campaign beyond its play state (G0.4, ADR-0010)."""

    __tablename__ = "campaign_meta"
    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)  # adventure | table | sandbox
    scenario_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # A reference to a hardware profile, never a copy of it (ADR-0010, clarification 1).
    projection_profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_setup_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # last session setup (G0.5)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    last_played_at: Mapped[str] = mapped_column(String(32), nullable=False)


class SaveRow(Base):
    """Every kind of save of every campaign (G0.8): manual slots, the quick save, the autosave ring.

    state_json is a snapshot without calibration; fog_json holds the current masks {scene_id: b64}.
    """

    __tablename__ = "saves"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)  # manual | quick | auto
    slot: Mapped[int] = mapped_column(Integer, nullable=False)  # manual: 1..N; quick and auto: 0
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    schema: Mapped[int] = mapped_column(Integer, nullable=False)  # database schema the snapshot was written by
    state_json: Mapped[str] = mapped_column(Text, nullable=False)
    fog_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class PackRow(Base):
    """Installed content pack versions (A1.2). Versions live side by side (ADR-0009 clarification 4)."""

    __tablename__ = "packs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(20), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # user (built-in tb.core is virtual)
    manifest_json: Mapped[str] = mapped_column(Text, nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    dir: Mapped[str] = mapped_column(String(200), nullable=False)  # relative to <data>/packs
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    installed_at: Mapped[str] = mapped_column(String(32), nullable=False)


class LibraryAssetRow(Base):
    """Index of every resource of every installed pack version: a cache of the manifests."""

    __tablename__ = "library_assets"
    pack_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(20), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    file: Mapped[str] = mapped_column(String(200), nullable=False)  # relative path from the manifest
    mime: Mapped[str] = mapped_column(String(40), nullable=False)
    meta_json: Mapped[str] = mapped_column(Text, nullable=False)  # title, tags, context, map, license, ...


class TableSetRow(Base):
    """Free-table set: the editable draft (N3). Published versions are immutable rows below."""

    __tablename__ = "table_sets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    doc_json: Mapped[str] = mapped_column(Text, nullable=False)
    problems_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class TableSetVersionRow(Base):
    __tablename__ = "table_set_versions"
    set_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_json: Mapped[str] = mapped_column(Text, nullable=False)
    lock_json: Mapped[str] = mapped_column(Text, nullable=False)  # ContentLock pinned at publication
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class ScenarioDraftRow(Base):
    """User scenario draft (N4) — never written into the built-in scenarios folder."""

    __tablename__ = "scenario_drafts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    doc_json: Mapped[str] = mapped_column(Text, nullable=False)
    problems_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    origin: Mapped[str] = mapped_column(String(40), nullable=False, default="author")  # author|generator|ai
    blind: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # N5: content hidden from the owner
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class ScenarioVersionRow(Base):
    """Immutable published scenario version; `scenario_id` (u_...) is what adv.start loads."""

    __tablename__ = "scenario_versions"
    scenario_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    draft_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    n: Mapped[int] = mapped_column(Integer, nullable=False)
    compiled_json: Mapped[str] = mapped_column(Text, nullable=False)
    lock_json: Mapped[str] = mapped_column(Text, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)  # analysis + control playthrough
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)


class PackImportRow(Base):
    """Import journal (ADR-0009 clarification 5): staging -> verified -> installed | failed."""

    __tablename__ = "pack_imports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    pack_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    staging_dir: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def make_sessionmaker(data_dir: Path) -> sessionmaker[Session]:
    from app.storage.migrations import migrate

    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "tabletop.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):  # durability + sane concurrency for a local single-writer app
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=FULL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    migrate(engine, db_path, data_dir / "backups")
    return sessionmaker(engine, expire_on_commit=False)
