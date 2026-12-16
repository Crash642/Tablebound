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
from app.storage.db import DeviceRow, HeroSeatRow, PairingCodeRow, utcnow

PAIR_TTL = 600
PAIRABLE_ROLES = ("remote",)  # hero phones pair through create_hero_invite (follow-up E3)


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

    # --- follow-up E3: hero phones ------------------------------------------------------------
    def create_hero_invite(self, session_id: str, hero_id: str, host: bool = False) -> tuple[str, str]:
        """One-time code for ONE hero of ONE campaign (+ optional host capability)."""
        code = secrets.token_urlsafe(16)
        expires = (datetime.now(timezone.utc) + timedelta(seconds=PAIR_TTL)).isoformat(timespec="seconds")
        with self._sm() as db:
            db.add(PairingCodeRow(code_hash=_h(code), role="hero", expires_at=expires, used=0))
            db.add(HeroSeatRow(code_hash=_h(code), device_id=None, session_id=session_id, hero_id=hero_id,
                               host=int(host), created_at=utcnow(), revoked=0))
            db.commit()
        return code, expires

    def pair_hero(self, code: str, name: str) -> tuple[str, str, list[str]] | None:
        """(device_id, token, replaced device ids) or None. Consuming the code, creating the device
        and binding the seat are one transaction; an older phone of the same hero is revoked (a lost
        phone never blocks the seat; the newer invitation wins). The host flag is NOT inherited."""
        h = _h(code)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._sm() as db:
            consumed = db.execute(
                update(PairingCodeRow)
                .where(PairingCodeRow.code_hash == h, PairingCodeRow.role == "hero", PairingCodeRow.used == 0,
                       PairingCodeRow.expires_at >= now)
                .values(used=1))
            seat = db.get(HeroSeatRow, h)
            if consumed.rowcount != 1 or seat is None:
                db.rollback()
                return None
            replaced = []
            for old in db.scalars(select(HeroSeatRow).where(
                    HeroSeatRow.session_id == seat.session_id, HeroSeatRow.hero_id == seat.hero_id,
                    HeroSeatRow.device_id.is_not(None), HeroSeatRow.revoked == 0)).all():
                old.revoked = 1
                dev = db.get(DeviceRow, old.device_id)
                if dev is not None:
                    dev.revoked = 1
                replaced.append(old.device_id)
            token = secrets.token_urlsafe(32)
            device_id = secrets.token_hex(6)
            db.add(DeviceRow(id=device_id, name=(name.strip() or "Телефон героя")[:60], role="hero",
                             token_hash=_h(token), created_at=utcnow(), revoked=0))
            seat.device_id = device_id
            db.commit()
            return device_id, token, replaced

    def set_host(self, device_id: str, on: bool) -> bool:
        """Explicit trusted action (the PC): grant or revoke the host capability of one hero phone."""
        with self._sm() as db:
            seat = db.scalar(select(HeroSeatRow).where(HeroSeatRow.device_id == device_id, HeroSeatRow.revoked == 0))
            if seat is None:
                return False
            seat.host = int(on)
            db.commit()
            return True

    def seats(self, session_id: str) -> list[dict]:
        with self._sm() as db:
            return [{"device_id": r.device_id, "hero_id": r.hero_id, "host": bool(r.host)}
                    for r in db.scalars(select(HeroSeatRow).where(
                        HeroSeatRow.session_id == session_id, HeroSeatRow.device_id.is_not(None),
                        HeroSeatRow.revoked == 0))]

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
            seat = None
            if row.role == "hero":
                seat = db.scalar(select(HeroSeatRow).where(HeroSeatRow.device_id == row.id, HeroSeatRow.revoked == 0))
                if seat is None:
                    return None
            db.commit()
            if seat is not None:
                return Principal("hero", row.id, seat.session_id, seat.hero_id, bool(seat.host))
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
            for seat in db.scalars(select(HeroSeatRow).where(HeroSeatRow.device_id == device_id)).all():
                seat.revoked = 1
            db.commit()
            return True
