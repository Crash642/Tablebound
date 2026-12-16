"""Tables of the play layer, on the format-2 store engine (tablebound2.db) with their own metadata.

play_lobbies     one row per (non-test) playthrough created through the lobby: step-1 settings, status
                 (open | started), its own revision (lobby edits never touch the playthrough revision)
play_seats       hero seats of a lobby: who claimed it (device id or "pc"), the hero draft and ready flag.
                 class_id is set only by a valid confirmed hero -> class limits count these rows
play_devices     paired hero / gm_remote devices: sha256 of the token only, bound to one playthrough
                 (and, for a hero, to one seat once claimed); revoked devices never resolve
play_invites     one-time pairing codes (sha256 only), role + playthrough, TTL, consumed by one UPDATE

create_all() is called when the play router is built (idempotent, new tables only).
"""

from __future__ import annotations

from sqlalchemy import Integer, String, Text, UniqueConstraint
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class PlayBase(DeclarativeBase):
    pass


class LobbyRow(PlayBase):
    __tablename__ = "play_lobbies"
    playthrough_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    settings_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)          # open | started
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class SeatRow(PlayBase):
    __tablename__ = "play_seats"
    playthrough_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seat_id: Mapped[str] = mapped_column(String(16), primary_key=True)       # h1..h8 = engine hero id
    position: Mapped[int] = mapped_column(Integer, nullable=False)           # fixed lobby order
    owner: Mapped[str | None] = mapped_column(String(80), nullable=True)     # device:<id> | pc | None
    hero_json: Mapped[str | None] = mapped_column(Text, nullable=True)       # confirmed hero draft
    class_id: Mapped[str | None] = mapped_column(String(96), nullable=True)  # class of the confirmed hero
    ready: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DeviceRow(PlayBase):
    __tablename__ = "play_devices"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    playthrough_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)            # hero | gm_remote
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    seat_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (UniqueConstraint("playthrough_id", "seat_id", name="uq_play_device_seat"),)


class InviteRow(PlayBase):
    __tablename__ = "play_invites"
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    playthrough_id: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[str] = mapped_column(String(32), nullable=False)
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


def create_all(engine: Engine) -> None:
    PlayBase.metadata.create_all(engine)
