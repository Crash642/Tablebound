"""ORM models of the kept infrastructure tables (ADR-0012 §4). They live in the format-2 file
`tablebound2.db` (app.store.db copies this metadata into the store and creates the tables there);
the prototype `tabletop.db` is never opened by the app any more (app.store.legacy only reports it).

  app_settings         global settings document (services.settings)
  assets               uploaded map images (files in <data>/assets, only metadata here; services.assets)
  projection_profiles  calibration profiles of the physical table (services.hardware)
  devices, pairing_codes  LAN device pairing, token / code hashes only (services.auth, ADR-0005)
  table_sessions, table_commands  the projection/display table session (services.commands): calibration,
                       blackout and test pattern for /display and the Settings → Projector page, with the
                       same idempotency/revision discipline as before (ADR-0002). No world, story or saves.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    """The table session (projection/display state)."""

    __tablename__ = "table_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state_json: Mapped[str] = mapped_column(Text, nullable=False)


class CommandRow(Base):
    """Applied (or rejected) table commands; (session_id, command_id) makes retries idempotent."""

    __tablename__ = "table_commands"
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


class ProjectionProfileRow(Base):
    """Saved calibration profiles per physical table."""

    __tablename__ = "projection_profiles"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    profile_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class DeviceRow(Base):
    """Paired LAN devices. Only a hash of the token is stored."""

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


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
