"""Device pairing for LAN clients (ADR-0005).

- The GM creates a one-time pairing code (QR), valid PAIR_TTL seconds.
- The phone exchanges it for a long-lived random device token (stored on the phone).
- The server stores only sha256 hashes of codes and tokens; revoking a device
  invalidates its token immediately (live WebSockets are closed by the hub).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.services.commands import Principal
from app.storage.db import DeviceRow, PairingCodeRow, utcnow

PAIR_TTL = 600
PAIRABLE_ROLES = ("remote",)  # "player" arrives with G1/M3


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


class AuthService:
    def __init__(self, sm: sessionmaker[Session]):
        self._sm = sm

    def create_pairing(self, role: str = "remote") -> tuple[str, str]:
        if role not in PAIRABLE_ROLES:
            raise ValueError(role)
        code = secrets.token_urlsafe(16)
        expires = (datetime.now(timezone.utc) + timedelta(seconds=PAIR_TTL)).isoformat(timespec="seconds")
        with self._sm() as db:
            db.add(PairingCodeRow(code_hash=_h(code), role=role, expires_at=expires, used=0))
            db.commit()
        return code, expires

    def pair(self, code: str, name: str) -> tuple[str, str] | None:
        """Returns (device_id, token) or None for an unknown/expired/used code.

        The code is consumed by one conditional UPDATE (used=0 and not expired) and the
        device is created in the same transaction, so concurrent requests with one QR
        code yield exactly one device (audit А-08).
        """
        h = _h(code)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._sm() as db:
            consumed = db.execute(
                update(PairingCodeRow)
                .where(PairingCodeRow.code_hash == h, PairingCodeRow.used == 0, PairingCodeRow.expires_at >= now)
                .values(used=1))
            if consumed.rowcount != 1:
                db.rollback()
                return None
            role = db.get(PairingCodeRow, h).role
            token = secrets.token_urlsafe(32)
            device_id = secrets.token_hex(6)
            db.add(DeviceRow(id=device_id, name=(name.strip() or "Телефон")[:60], role=role,
                             token_hash=_h(token), created_at=utcnow(), revoked=0))
            db.commit()
            return device_id, token

    def is_active(self, device_id: str | None) -> bool:
        if device_id is None:
            return True
        with self._sm() as db:
            row = db.get(DeviceRow, device_id)
            return row is not None and not row.revoked

    def resolve(self, token: str | None) -> Principal | None:
        if not token or len(token) > 200:
            return None
        with self._sm() as db:
            row = db.scalar(select(DeviceRow).where(DeviceRow.token_hash == _h(token)))
            if row is None or row.revoked:
                return None
            row.last_seen_at = utcnow()
            db.commit()
            return Principal(row.role, row.id)  # type: ignore[arg-type]

    def devices(self) -> list[dict]:
        with self._sm() as db:
            return [{"id": d.id, "name": d.name, "role": d.role, "created_at": d.created_at,
                     "last_seen_at": d.last_seen_at, "revoked": bool(d.revoked)}
                    for d in db.scalars(select(DeviceRow).order_by(DeviceRow.created_at))]

    def revoke(self, device_id: str) -> bool:
        with self._sm() as db:
            row = db.get(DeviceRow, device_id)
            if row is None:
                return False
            row.revoked = 1
            db.commit()
            return True
