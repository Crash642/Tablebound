"""C-SRV-10: the database does not grow for ever. Run once when the app opens (PlayService), after the editor tests
are purged and unsaved progress is closed. Only rows nothing can use any more are removed; a manual save, a
playthrough that has one, a started game and a recent lobby are never touched:

* pairing codes that were used or have expired (a code is single-use and short-lived);
* devices of playthroughs that are gone or no longer active and that were revoked (their token is refused anyway);
* playthroughs that left play without any save (``exited`` and no save row: nothing can continue them) after
  STALE_DAYS, with their commands, lobby, seats, devices and codes;
* lobbies that were never started, after STALE_DAYS, likewise;
* projector-table command records older than STALE_DAYS (a retry that late is not a retry).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.play.db import DeviceRow, InviteRow, LobbyRow, SeatRow
from app.storage.db import CommandRow
from app.store.db import PlaythroughCommandRow, PlaythroughRow, PlaythroughSaveRow, Store

STALE_DAYS = 30


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds")


def tidy_on_startup(store: Store, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    stale = _iso(now - timedelta(days=STALE_DAYS))
    out = {"invites": 0, "devices": 0, "playthroughs": 0, "table_commands": 0}
    with store.lock, store.sm() as db:
        out["invites"] = db.execute(delete(InviteRow).where(
            (InviteRow.used == 1) | (InviteRow.expires_at < now.isoformat(timespec="seconds")))).rowcount or 0

        saved = select(PlaythroughSaveRow.playthrough_id)
        never_started = select(LobbyRow.playthrough_id).where(LobbyRow.status == "open", LobbyRow.updated_at < stale)
        dead = set(db.scalars(select(PlaythroughRow.id).where(
            PlaythroughRow.test == 0, PlaythroughRow.id.not_in(saved), PlaythroughRow.updated_at < stale,
            (PlaythroughRow.status == "exited") | PlaythroughRow.id.in_(never_started))))
        for table, col in ((PlaythroughCommandRow, PlaythroughCommandRow.playthrough_id),
                           (SeatRow, SeatRow.playthrough_id), (LobbyRow, LobbyRow.playthrough_id),
                           (DeviceRow, DeviceRow.playthrough_id), (InviteRow, InviteRow.playthrough_id)):
            if dead:
                db.execute(delete(table).where(col.in_(dead)))
        if dead:
            db.execute(delete(PlaythroughRow).where(PlaythroughRow.id.in_(dead)))
        out["playthroughs"] = len(dead)

        live = select(PlaythroughRow.id).where(PlaythroughRow.status == "active")
        out["devices"] = db.execute(delete(DeviceRow).where(
            DeviceRow.revoked == 1, DeviceRow.playthrough_id.not_in(live))).rowcount or 0
        out["table_commands"] = db.execute(delete(CommandRow).where(CommandRow.created_at < stale)).rowcount or 0
        db.commit()
    return out
