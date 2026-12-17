"""Night task §6: a short PIN typed on a hero phone, next to the QR's one-time code (never instead of it).

Six digits, five minutes, one use, bound to its invitation (playthrough and role); hero invitations only — a GM
remote is never paired by a PIN. Five wrong PINs within ten minutes void every PIN in play while the QR and the long
code keep working. The PIN never reaches the logs."""

from __future__ import annotations

import logging
import threading

from app.play import principal

from .conftest import P


def _invite(env, pid, role="hero"):
    r = env.pc.post(f"{P}/{pid}/invitations", json={"role": role})
    assert r.status_code == 200, r.text
    return r.json()


def _pair(env, code):
    return env.lan.post(f"{P}/pair", json={"code": code, "name": "Телефон"})


def test_a_pin_pairs_a_hero_phone_once_and_only_into_its_playthrough(env, caplog):
    pid = env.lobby("no_gm")
    inv = _invite(env, pid)
    assert len(inv["pin"]) == 6 and inv["pin"].isdigit() and inv["pin_minutes"] == 5
    with caplog.at_level(logging.DEBUG):
        ok = _pair(env, f"{inv['pin'][:3]} {inv['pin'][3:]}")              # typed with a space, as it is shown
    assert ok.status_code == 200, ok.text
    b = ok.json()
    assert b["playthrough_id"] == pid and b["role"] == "hero"
    assert inv["pin"] not in caplog.text and inv["code"] not in caplog.text
    again = _pair(env, inv["pin"])                                            # one use
    assert again.status_code == 403 and again.json()["error"]["code"] == "bad_pin"
    assert _pair(env, inv["code"]).status_code == 403                         # its code went with it


def test_a_gm_remote_invitation_has_no_pin(env):
    pid = env.lobby("gm")
    inv = _invite(env, pid, "gm_remote")
    assert inv["pin"] is None
    assert _pair(env, inv["code"]).status_code == 200                         # the QR / long code still pairs


def test_an_expired_pin_is_refused_and_the_qr_still_works(env, monkeypatch):
    pid = env.lobby("no_gm")
    inv = _invite(env, pid)
    clock = principal.time.monotonic() + principal.PIN_TTL + 1
    monkeypatch.setattr(principal.time, "monotonic", lambda: clock)
    r = _pair(env, inv["pin"])
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_pin"
    assert _pair(env, inv["code"]).status_code == 200


def test_five_wrong_pins_void_every_pin_in_play(env):
    pid = env.lobby("no_gm", hero_count=2)
    a, b = _invite(env, pid), _invite(env, pid)
    wrong = next(f"{n:06d}" for n in range(10 ** 6) if f"{n:06d}" not in (a["pin"], b["pin"]))
    for _ in range(principal.PIN_FAILS):
        r = _pair(env, wrong)
        assert r.status_code == 403 and r.json()["error"]["code"] == "bad_pin"
    for inv in (a, b):                                                        # the guesser got nothing...
        assert _pair(env, inv["pin"]).status_code == 403
    assert _pair(env, a["code"]).status_code == 200                           # ...the QR codes still pair
    c = _invite(env, pid)                                                     # a new invitation has a new PIN
    assert _pair(env, c["pin"]).status_code == 200


def test_one_pin_typed_on_two_phones_at_once_pairs_one(env):
    pid = env.lobby("no_gm")
    inv = _invite(env, pid)
    codes: list[int] = []
    gate = threading.Barrier(2)

    def go():
        gate.wait()
        codes.append(_pair(env, inv["pin"]).status_code)

    ts = [threading.Thread(target=go) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(codes) == [200, 403]
