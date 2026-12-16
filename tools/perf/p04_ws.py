"""MAP-P04: WebSocket payloads of /ws/v2/playthroughs/{pid} per role on the built-in «Чёрная башня» (GM mode,
2 paired hero phones, GM remote, loopback display, GM computer), latency accepted command -> WS message,
idle / rejected / replayed traffic, reconnect, and an automatic secret scan of every public / hero / remote
payload against the GM view of the same revision.

Run (from the repo root):
    backend/.venv/Scripts/python tools/perf/p04_ws.py --out <dir>
Temporary data folder only; LAN clients are in-process (mark_lan), no sockets are opened.
"""

from __future__ import annotations

import argparse
import json
import queue
import shutil
import tempfile
import threading
import time
import traceback
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from _common import P, LoopbackClient, env_info, make_api_driver_cls, stats, write_json

CID = "black_tower"
T1, T2 = "hero_template.warrior.veteran", "hero_template.healer.field_medic"
GM_ONLY_KEYS = {"rng_seed", "rng_cursor", "hidden", "open_group", "removed", "enemy_control_requested"}
ENEMY_GM_KEYS = {"effective_stats", "attacks", "engaged", "defense"}


def wire(msg) -> int:
    return len(json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode())


class Reader:
    """Receives a WS session on a thread and timestamps every message."""

    def __init__(self, name: str, ws) -> None:
        self.name, self.ws = name, ws
        self.q: queue.Queue = queue.Queue()
        self.all: list[tuple[float, dict]] = []
        self.alive = True
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self):
        try:
            while True:
                m = self.ws.receive_json()
                ts = time.perf_counter()
                self.all.append((ts, m))
                self.q.put((ts, m))
        except Exception as e:  # noqa: BLE001 - closed
            self.alive = False
            self.q.put((time.perf_counter(), {"type": "_closed", "err": type(e).__name__}))

    def take(self, types=("view",), timeout=5.0):
        end = time.perf_counter() + timeout
        while True:
            left = end - time.perf_counter()
            if left <= 0:
                return None
            try:
                ts, m = self.q.get(timeout=left)
            except queue.Empty:
                return None
            if m.get("type") in types or m.get("type") == "_closed":
                return ts, m

    def drain(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self.q.get_nowait()[1])
            except queue.Empty:
                return out


def walk(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield path, k, v
            yield from walk(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk(v, f"{path}[{i}]")


def scalar_values(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from scalar_values(v)
    elif isinstance(x, list):
        for v in x:
            yield from scalar_values(v)
    else:
        yield x


def secret_scan(role: str, msg: dict, gm_view: dict, full_state: dict, own_hero: str | None) -> list[str]:
    """Problems in a non-GM payload. gm_view/full_state belong to the same revision."""
    bad: list[str] = []
    view = msg.get("view") or {}
    if "state" in view:
        bad.append("top-level 'state' (full dump) in view")
    for path, k, v in walk(msg):
        if k in GM_ONLY_KEYS and not (role == "remote" and path.startswith(".view.remote")):
            bad.append(f"gm-only key {k} at {path}")
        if k == "inventory" and not (own_hero and (path.startswith(".view.me") or path.startswith(".view.mine"))):
            bad.append(f"inventory outside own hero block at {path}")
    for e in view.get("enemies", []) + view.get("npcs", []):
        for k in ENEMY_GM_KEYS & set(e):
            bad.append(f"gm-only enemy field {k} on {e.get('id')}")
    # hidden / unexplored things the GM sees but the table does not
    gm_hidden = {o["id"] for o in gm_view.get("objects", []) if o.get("hidden") and not o.get("removed")}
    gm_hidden |= {c["id"] for c in gm_view.get("enemies", []) + gm_view.get("npcs", []) if c.get("hidden")}
    pub_ids = {o["id"] for o in view.get("objects", [])} | {c["id"] for c in view.get("enemies", []) + view.get("npcs", [])}
    gm_ids = {o["id"] for o in gm_view.get("objects", [])} | {c["id"] for c in gm_view.get("enemies", []) + gm_view.get("npcs", [])}
    for i in sorted(pub_ids & gm_hidden):
        bad.append(f"hidden entity {i} listed")
    removed = {o["id"] for o in gm_view.get("objects", []) if o.get("removed")}
    dead = {c["id"] for c in gm_view.get("enemies", []) + gm_view.get("npcs", []) if not c.get("alive", True)}
    secret_ids = ((gm_ids - pub_ids) | gm_hidden) - removed - dead
    for path, k, v in walk(msg):
        if isinstance(v, str) and v in secret_ids:
            bad.append(f"id of an entity not shown to this role appears as a value: {v} at {path}.{k}")
    # closed containers must not reveal their contents
    gm_obj = {o["id"]: o for o in gm_view.get("objects", [])}
    for o in view.get("objects", []):
        g = gm_obj.get(o["id"]) or {}
        if "contents" in o and g.get("state") not in (None, "open") and g.get("contents"):
            bad.append(f"contents of closed container {o['id']}")
    # RNG seed value
    seed = full_state.get("rng_seed")
    if seed and any(isinstance(v, int) and v == seed for v in scalar_values(msg)):
        bad.append("rng_seed value present")
    # logs: only 'all' and own hero
    allowed = {"all"} | ({f"hero:{own_hero}"} if own_hero else set())
    for lst in (msg.get("log") or [], view.get("logs") or []):
        for e in lst:
            if (e or {}).get("audience", "all") not in allowed:
                bad.append(f"log audience {e.get('audience')} kind {e.get('kind')}")
    # other heroes' private data
    if own_hero:
        if view.get("viewer") not in (own_hero, None):
            bad.append(f"viewer {view.get('viewer')} != {own_hero}")
        if set((view.get("mine") or {})) - {own_hero}:
            bad.append(f"mine has other heroes {set(view['mine'])}")
        if set(view.get("legal_moves_by_hero") or {}) - {own_hero}:
            bad.append("legal moves of another hero")
    # secret quests of others
    for q in view.get("quests", []):
        if q.get("secret") and own_hero is None:
            bad.append(f"secret quest {q.get('id')} in public view")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--idle", type=float, default=6.0)
    ap.add_argument("--routes", type=int, default=2)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="tb_perf_p04_"))
    data = tmp / "data"
    rep: dict = {"env": env_info(), "data_dir": "<tempfile>", "campaign": CID, "mode": "gm"}

    from app.api.play import service_for
    from app.main import create_app
    from app.services.lan import mark_lan
    from game import bt_routes
    ApiDriver = make_api_driver_cls()

    app = create_app(data)
    try:
        with LoopbackClient(app) as pc, TestClient(mark_lan(app)) as lan:
            svc = service_for(data)
            secrets_found: dict[str, list] = defaultdict(list)
            sizes: dict[str, list[int]] = defaultdict(list)
            lat: dict[str, list[float]] = defaultdict(list)
            post_ms: list[float] = []
            dup_views: Counter = Counter()
            pos_control = {"n": 0, "flagged": 0, "examples": []}
            skipped: Counter = Counter()
            route_results = []
            initial: dict = {}
            rest_view: dict = {}

            def setup():
                r = pc.post(f"{P}/lobbies", json={"campaign_id": CID, "version": 1, "mode": "gm"})
                pid = r.json()["playthrough_id"]
                cur = r.json()["settings"] | {"hero_count": 2}
                assert pc.put(f"{P}/{pid}/lobby/settings", json=cur).status_code == 200
                devs = {}
                for seat, tpl in (("h1", T1), ("h2", T2)):
                    code = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
                    b = lan.post(f"{P}/pair", json={"code": code, "name": seat}).json()
                    hd = {"Authorization": f"Bearer {b['token']}"}
                    assert lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=hd).status_code == 200
                    r = lan.put(f"{P}/{pid}/seats/{seat}/hero", headers=hd, json={"template_id": tpl, "name": seat.upper()})
                    assert r.status_code == 200, r.text
                    assert lan.post(f"{P}/{pid}/seats/{seat}/ready", headers=hd, json={"ready": True}).status_code == 200
                    devs[seat] = (hd, b["token"])
                code = pc.post(f"{P}/{pid}/invitations", json={"role": "gm_remote"}).json()["code"]
                b = lan.post(f"{P}/pair", json={"code": code, "name": "remote"}).json()
                devs["remote"] = ({"Authorization": f"Bearer {b['token']}"}, b["token"])
                return pid, devs

            def connect(pid, role, devs):
                if role in ("pc", "display"):
                    ws = pc.websocket_connect(f"/ws/v2/playthroughs/{pid}")
                    ws.__enter__()
                    ws.send_json({"type": "auth", "token": None, "as": role})
                else:
                    ws = lan.websocket_connect(f"/ws/v2/playthroughs/{pid}")
                    ws.__enter__()
                    ws.send_json({"type": "auth", "token": devs[role][1]})
                return ws

            for ri in range(args.routes):
                pid, devs = setup()
                r = pc.post(f"{P}/{pid}/start")
                assert r.status_code == 200, r.text
                roles = ["pc", "display", "h1", "h2", "remote"]
                readers: dict[str, Reader] = {}
                for role in roles:
                    t0 = time.perf_counter()
                    ws = connect(pid, role, devs)
                    rd = Reader(role, ws)
                    got = rd.take(("view",), timeout=10)
                    first = [m for _, m in rd.all]
                    if ri == 0:
                        initial[role] = {"ms_to_view": round((got[0] - t0) * 1000, 1) if got else None,
                                         "messages": [m["type"] for m in first],
                                         "bytes": {m["type"]: wire(m) for m in first},
                                         "total_bytes": sum(wire(m) for m in first)}
                    readers[role] = rd
                time.sleep(0.3)
                for rd in readers.values():
                    rd.drain()
                if ri == 0:
                    for role, hd in (("pc", {}), ("h1", devs["h1"][0]), ("remote", devs["remote"][0])):
                        c = pc if role == "pc" else lan
                        rv = c.get(f"{P}/{pid}/view", headers=hd)
                        rest_view[role] = {"http": rv.status_code, "bytes": len(rv.content)}

                    # ---- idle traffic
                    t_idle = time.perf_counter()
                    time.sleep(args.idle)
                    rep["idle"] = {"seconds": args.idle,
                                   "messages": {k: [m["type"] for m in rd.drain()] for k, rd in readers.items()}}

                # ---- drive a real route; heroes' commands from their phones, GM acks from the PC
                hero_hdr = {"h1": devs["h1"][0], "h2": devs["h2"][0]}
                last_rev = {role: svc.plays.load(pid)[0]["revision"] for role in readers}
                if ri == 0:
                    # ---- replay (duplicate) of an ACCEPTED command (the opening pause ack): answered, no push
                    info, st = svc.plays.load(pid)
                    who = ((st.get("pause") or {}).get("awaiting") or [None])[0]
                    if who is not None:
                        dup = {"command_id": uuid.uuid4().hex, "type": "ack", "expected_revision": info["revision"],
                               "payload": {"hero": None if who == "gm" else who, "accept": True}}
                    else:
                        dup = {"command_id": uuid.uuid4().hex, "type": "end_turn", "expected_revision": info["revision"],
                               "payload": {"hero": st["turn"]["active"]}}
                        who = st["turn"]["active"]
                    c, hd = (lan, hero_hdr[who]) if who in hero_hdr else (pc, {})
                    r1 = c.post(f"{P}/{pid}/commands", json=dup, headers=hd).json()
                    time.sleep(0.3)
                    first_push = {k: [m["type"] for m in rd.drain()] for k, rd in readers.items()}
                    r2 = c.post(f"{P}/{pid}/commands", json=dup, headers=hd).json()
                    time.sleep(0.3)
                    rep["duplicate_command"] = {"type": dup["type"], "first": r1.get("status"), "pushes_after_first": first_push,
                                                "replayed": r2.get("replayed"),
                                                "pushes_after_replay": {k: [m["type"] for m in rd.drain()]
                                                                        for k, rd in readers.items()}}
                    last_rev = {role: svc.plays.load(pid)[0]["revision"] for role in readers}


                class PhoneDriver(ApiDriver):
                    def try_(self, cmd):
                        hero = cmd.get("hero")
                        self.client, self.headers = (lan, hero_hdr[hero]) if hero in hero_hdr else (pc, {})
                        t_post = time.perf_counter()
                        res = super().try_(cmd)
                        rec = self.records[-1]
                        post_ms.append(rec["ms"])
                        if rec["status"] == "committed":
                            info, st = svc.plays.load(self.pid)
                            got = {}
                            for role, rd in readers.items():
                                while True:
                                    x = rd.take(("view",), timeout=5)
                                    if x is None or x[1].get("type") == "_closed":
                                        break
                                    mrev = x[1].get("revision", -1)
                                    if mrev <= last_rev[role]:
                                        dup_views[role] += 1           # same revision pushed again
                                        continue
                                    last_rev[role] = mrev
                                    if mrev < info["revision"]:
                                        skipped[role] += 1
                                        continue
                                    break
                                got[role] = x
                                if x is None or x[1].get("type") == "_closed":
                                    secrets_found["_missing_view"].append({"role": role, "rev": info["revision"]})
                                    got[role] = None
                                    continue
                                ts, m = x
                                lat[role].append((ts - t_post) * 1000)
                                sizes[role].append(wire(m))
                            gmv = (got.get("pc") or (0, {}))[1].get("view") or {}
                            if got.get("pc") and pos_control["n"] < 20:   # the scanner must flag a GM payload
                                pos_control["n"] += 1
                                probs = secret_scan("display", got["pc"][1], gmv, st, None)
                                pos_control["flagged"] += bool(probs)
                                pos_control["examples"] = sorted(set(pos_control["examples"]) | {p.split(" at ")[0] for p in probs})[:12]
                            for role in ("display", "h1", "h2", "remote"):
                                if got.get(role):
                                    m = got[role][1]
                                    own = role if role in ("h1", "h2") else None
                                    for b in secret_scan(role, m, gmv, st, own):
                                        if len(secrets_found[role]) < 50:
                                            secrets_found[role].append({"rev": m.get("revision"), "problem": b})
                        else:
                            time.sleep(0.05)
                            extra = {role: [m["type"] for m in rd.drain()] for role, rd in readers.items()}
                            extra = {k: v for k, v in extra.items() if v}
                            if extra:
                                secrets_found["_traffic_after_rejected"].append(extra)
                        return res

                holder: list = []

                def factory(version, heroes, *, mode="solo", seed=1, **kw):
                    holder.append(PhoneDriver(pc, svc, pid))
                    return holder[-1]
                bt_routes.Driver = factory
                err = None
                d = None
                try:
                    route = bt_routes.fight_route if ri % 2 == 0 else bt_routes.sneak_route
                    d = route(None, seed=ri, heroes=[{"id": "h1", "template_id": T1}, {"id": "h2", "template_id": T2}],
                              mode="gm")
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:200]}"
                    d = holder[-1] if holder else None
                route_results.append({"route": "fight" if ri % 2 == 0 else "sneak", "error": err,
                                      "outcome": d.pt.outcome if d else None,
                                      "commands": len(d.records) if d else 0})

                if ri == 0:
                    # ---- drop + reconnect of hero h1 while the game moves on
                    readers["h1"].ws.__exit__(None, None, None)
                    time.sleep(0.2)
                    info, st = svc.plays.load(pid)
                    if st["outcome"] is None:
                        w = st["turn"]["active"]
                        c, hd = (lan, hero_hdr[w]) if w in hero_hdr else (pc, {})
                        c.post(f"{P}/{pid}/commands", headers=hd, json={
                            "command_id": uuid.uuid4().hex, "type": "end_turn",
                            "expected_revision": info["revision"], "payload": {"hero": w}})
                    t0 = time.perf_counter()
                    ws = connect(pid, "h1", devs)
                    rd = Reader("h1", ws)
                    got = rd.take(("view",), timeout=10)
                    msgs = [m for _, m in rd.all]
                    rep["reconnect_h1"] = {"ms_to_view": round((got[0] - t0) * 1000, 1) if got else None,
                                           "messages": [m["type"] for m in msgs],
                                           "bytes": sum(wire(m) for m in msgs),
                                           "hello_seat": next((m.get("seat_id") for m in msgs if m["type"] == "hello"), None),
                                           "view_viewer": (got[1].get("view") or {}).get("viewer") if got else None,
                                           "revision_matches": got and got[1]["revision"] == svc.plays.load(pid)[0]["revision"]}
                    readers["h1"] = rd
                for rd in readers.values():
                    try:
                        rd.ws.__exit__(None, None, None)
                    except Exception:  # noqa: BLE001
                        pass

            rep["routes"] = route_results
            rep["initial_connect"] = initial
            rep["rest_view_bytes"] = rest_view
            rep["incremental_view_bytes"] = {k: stats(v, nd=0) for k, v in sizes.items()}
            rep["latency_post_start_to_ws_view_ms"] = {k: stats(v) for k, v in lat.items()}
            rep["post_command_ms_with_5_ws"] = stats(post_ms)
            rep["duplicate_view_pushes_same_revision"] = dict(dup_views)
            rep["secret_scan_positive_control_gm_view_as_public"] = pos_control
            rep["skipped_intermediate_revisions"] = dict(skipped)
            rep["secret_scan"] = {k: v for k, v in secrets_found.items()}
            rep["secret_scan_counts"] = {k: len(v) for k, v in secrets_found.items()}
            rep["views_scanned"] = {k: len(v) for k, v in sizes.items()}
    except Exception:
        rep["fatal"] = traceback.format_exc()
        raise
    finally:
        write_json(out / "p04_ws.json", rep)
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: rep.get(k) for k in ("routes", "incremental_view_bytes", "latency_post_start_to_ws_view_ms",
                                              "secret_scan_counts", "views_scanned")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
