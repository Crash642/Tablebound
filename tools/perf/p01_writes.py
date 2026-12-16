"""MAP-P01: real write transactions per accepted command, no writes on idle/read/rejected/replayed/stale,
command latency p50/p95/max, DB/WAL size before/after a series on the built-in campaign «Чёрная башня»,
revisits and loot (no duplicate rewards).

Run (from the repo root):
    backend/.venv/Scripts/python tools/perf/p01_writes.py --out <dir> [--commands 1500]
Uses a fresh temporary data folder (tempfile); never the user's data folder.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import tempfile
import time
import traceback
import uuid
from collections import Counter
from pathlib import Path

from _common import (P, LoopbackClient, WriteMeter, env_info, file_sizes, make_api_driver_cls, solo_lobby, stats,
                     table_stats, write_json)

CID = "black_tower"
TEMPLATES = ["hero_template.warrior.veteran", "hero_template.healer.field_medic", "hero_template.rogue.pickpocket",
             "hero_template.guardian.bulwark", "hero_template.ranger.sniper"]


def measure(meter: WriteMeter, fn):
    a = meter.snapshot()
    t0 = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t0
    return WriteMeter.delta(a, meter.snapshot()), dt, out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--commands", type=int, default=1500)
    ap.add_argument("--idle", type=float, default=6.0)
    ap.add_argument("--seed", type=int, default=17)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(args.seed)
    tmp = Path(tempfile.mkdtemp(prefix="tb_perf_p01_"))
    data = tmp / "data"
    report: dict = {"env": env_info(), "data_dir": "<tempfile>", "campaign": CID, "target_commands": args.commands}

    from app.api.play import service_for
    from app.main import create_app
    from game import bt_routes

    t0 = time.perf_counter()
    app = create_app(data)
    report["create_app_s"] = round(time.perf_counter() - t0, 3)
    try:
        with LoopbackClient(app) as pc:
            svc = service_for(data)
            assert svc is not None and svc.store is app.state.store
            db_path = svc.store.path
            meter = WriteMeter(svc.store.engine, db_path)
            report["sizes_fresh_store"] = file_sizes(data)

            # ---------------------------------------------------------------- idle, no clients
            d, _, _ = measure(meter, lambda: time.sleep(args.idle))
            report["idle_no_clients"] = {"seconds": args.idle, **d}

            # ---------------------------------------------------------------- lobby + start cost
            d, dt, pid0 = measure(meter, lambda: solo_lobby(pc, CID, TEMPLATES[:1]))
            report["lobby_create_to_start"] = {**d, "ms": round(dt * 1000, 1),
                                               "note": "lobby/seat/hero/ready/start = several REST calls"}

            # ---------------------------------------------------------------- idle with WS (pc + display)
            with pc.websocket_connect(f"/ws/v2/playthroughs/{pid0}") as ws_pc, \
                    pc.websocket_connect(f"/ws/v2/playthroughs/{pid0}") as ws_disp:
                ws_pc.send_json({"type": "auth", "token": None, "as": "pc"})
                ws_disp.send_json({"type": "auth", "token": None, "as": "display"})
                for ws in (ws_pc, ws_disp):
                    while ws.receive_json()["type"] != "view":
                        pass
                a = meter.snapshot()
                time.sleep(args.idle)                    # the per-connection watcher polls every 1.5 s
                extra = []
                for ws in (ws_pc, ws_disp):              # pings / resyncs must not write either
                    for _ in range(20):
                        ws.send_json({"type": "ping"})
                        while (m := ws.receive_json())["type"] != "pong":
                            extra.append(m["type"])
                    ws.send_json({"type": "resync"})
                    while (m := ws.receive_json())["type"] != "view":
                        extra.append(m["type"])
                report["idle_ws_pc_display"] = {"seconds": args.idle, "pings": 40, "resyncs": 2, "other_msgs": extra,
                                                **WriteMeter.delta(a, meter.snapshot())}

            # ---------------------------------------------------------------- reads
            def reads():
                for _ in range(50):
                    assert pc.get(f"{P}/{pid0}/view").status_code == 200
                for url in (f"{P}/{pid0}/lobby", "/api/v2/saves", "/api/v2/playthroughs", "/api/v2/catalog",
                            f"{P}/{pid0}/devices"):
                    for _ in range(5):
                        pc.get(url)
            d, dt, _ = measure(meter, reads)
            report["reads"] = {"requests": 75, **d, "total_ms": round(dt * 1000, 1)}
            view_ms = []
            for _ in range(100):
                t = time.perf_counter()
                pc.get(f"{P}/{pid0}/view")
                view_ms.append((time.perf_counter() - t) * 1000)
            report["get_view_ms_solo_1hero"] = stats(view_ms)

            # ---------------------------------------------------------------- rejected / replay / stale / no-op
            info, st = svc.plays.load(pid0)
            rev = info["revision"]
            bad = []
            for i in range(20):
                body = {"command_id": uuid.uuid4().hex, "type": "move", "expected_revision": rev,
                        "payload": {"hero": "h1", "x": 999, "y": 999}}
                d, dt, r = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json=body))
                bad.append({"status": r.json().get("status"), "code": (r.json().get("error") or {}).get("code"),
                            "ms": dt * 1000, **d})
            report["rejected_engine"] = {
                "n": len(bad), "statuses": dict(Counter(b["status"] for b in bad)),
                "codes": dict(Counter(b["code"] for b in bad)),
                "write_tx_total": sum(b["write_tx"] for b in bad), "write_stmts_total": sum(b["write_stmts"] for b in bad),
                "bytes_total": sum(b["tx_bytes"] for b in bad), "data_version_delta": sum(b["data_version"] for b in bad),
                "revision_after": svc.plays.load(pid0)[0]["revision"], "revision_before": rev,
                "ms": stats([b["ms"] for b in bad])}
            # a policy refusal (403 before the store) and a pydantic-invalid body (422)
            d1, _, r1 = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json={
                "command_id": uuid.uuid4().hex, "type": "start", "expected_revision": rev, "payload": {}}))
            d2, _, r2 = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json={"type": "move"}))
            report["refused_before_store"] = {"start_via_commands": {"http": r1.status_code, **d1},
                                              "invalid_body": {"http": r2.status_code, **d2}}
            # replay of the same rejected command id
            body = {"command_id": "replay-" + uuid.uuid4().hex[:8], "type": "move", "expected_revision": rev,
                    "payload": {"hero": "h1", "x": 999, "y": 999}}
            pc.post(f"{P}/{pid0}/commands", json=body)
            d, _, r = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json=body))
            report["replay_of_rejected"] = {"replayed": r.json().get("replayed"), **d}
            # stale revision
            d, _, r = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json={
                "command_id": uuid.uuid4().hex, "type": "end_turn", "expected_revision": rev + 50,
                "payload": {"hero": "h1"}}))
            report["stale_revision"] = {"http": r.status_code, "code": (r.json().get("error") or {}).get("code"), **d}
            # close the opening pause (if any) for real first, so the next ack is a genuine no-op
            info, st = svc.plays.load(pid0)
            report["opening_pause"] = st.get("pause")
            guard = 0
            while st.get("pause") and guard < 10:
                guard += 1
                who_ = (st["pause"].get("awaiting") or [None])[0]
                pc.post(f"{P}/{pid0}/commands", json={"command_id": uuid.uuid4().hex, "type": "ack",
                                                      "expected_revision": info["revision"],
                                                      "payload": {"hero": None if who_ == "gm" else who_,
                                                                  "accept": True}})
                info, st = svc.plays.load(pid0)
            rev = info["revision"]
            # ack without an open pause = a "no-op" request
            d, _, r = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json={
                "command_id": uuid.uuid4().hex, "type": "ack", "expected_revision": rev,
                "payload": {"hero": "h1", "accept": True}}))
            report["noop_ack_without_pause"] = {"http": r.status_code, "status": r.json().get("status"),
                                                "code": (r.json().get("error") or {}).get("code"), **d}
            # accepted command then its replay (same id, same payload)
            rev = svc.plays.load(pid0)[0]["revision"]
            body = {"command_id": "acc-" + uuid.uuid4().hex[:8], "type": "end_turn", "expected_revision": rev,
                    "payload": {"hero": "h1"}}
            d_a, _, r_a = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json=body))
            d_r, _, r_r = measure(meter, lambda: pc.post(f"{P}/{pid0}/commands", json=body))
            report["accepted_then_replay"] = {"first": {"status": r_a.json().get("status"), **d_a},
                                              "replay": {"replayed": r_r.json().get("replayed"), **d_r}}

            # ---------------------------------------------------------------- series of real routes
            ApiDriver = make_api_driver_cls()
            runs = []
            all_recs: list[dict] = []
            sizes_before = file_sizes(data)
            tstats_before = table_stats(db_path)
            report["sizes_before_series"] = sizes_before

            def factory(version, heroes, *, mode="solo", seed=1, **kw):
                pid = solo_lobby(pc, CID, [h["template_id"] for h in heroes], mode=mode)
                return ApiDriver(pc, svc, pid, meter)

            bt_routes.Driver = factory
            created: list = []

            def tracked(version, heroes, **kw):
                d_ = factory(version, heroes, **kw)
                created.append(d_)
                return d_
            bt_routes.Driver = tracked

            def revisit_route(_version, *, seed, heroes):
                """well -> archive (loot) -> hatch -> hall -> hatch -> archive again: no second reward."""
                d_ = tracked(None, heroes)
                h = heroes[0]["id"]
                d_.travel(h, "well", bt_routes.YARD_WELL)
                bt_routes._archive_loot(d_, h, lever=True)
                inv1 = sorted(d_.hero(h).inventory)
                len1 = d_.state_len
                d_.travel(h, "hatch", bt_routes.ARCHIVE_TRAPDOOR)
                assert d_.pt.scene == "hall"
                d_.travel(h, "hatch", bt_routes.HALL_TRAPDOOR)
                assert d_.pt.scene == "archive", d_.pt.scene
                len_rev1 = d_.state_len
                o = d_.obj("shelf_chart")
                d_.goto(h, (o.x, o.y), near=True)
                again = [d_.try_act(h, {"type": "take_item", "hero": h, "object": "shelf_chart"}),
                         d_.try_act(h, {"type": "interact", "hero": h, "object": "shelf_chart", "action": "search"}),
                         d_.try_act(h, {"type": "interact", "hero": h, "object": "crank", "action": "take"})]
                d_.travel(h, "hatch", bt_routes.ARCHIVE_TRAPDOOR)
                d_.travel(h, "hatch", bt_routes.HALL_TRAPDOOR)
                len_rev2 = d_.state_len
                d_.travel(h, "hatch", bt_routes.ARCHIVE_TRAPDOOR)
                d_.travel(h, "hatch", bt_routes.HALL_TRAPDOOR)
                len_rev3 = d_.state_len
                inv2 = sorted(d_.hero(h).inventory)
                d_.revisit = {"inventory_after_loot": inv1, "inventory_after_3_revisits": inv2,
                              "second_take_ok": [a.ok for a in again],
                              "second_take_rejections": [a.rejection for a in again],
                              "state_len_after_loot": len1, "state_len_archive_revisit_1_2_3": [len_rev1, len_rev2, len_rev3],
                              "revisits_to_archive": 3,
                              "item_counts": dict(Counter(inv2))}
                return d_

            routes = [("revisit", revisit_route), ("fight", bt_routes.fight_route), ("sneak", bt_routes.sneak_route)]
            i = 0
            t_series = time.perf_counter()
            while sum(len(d_.records) for d_ in created) < args.commands and i < 60:
                name, fn = routes[i % len(routes)]
                n_heroes = 1 if (i // len(routes)) % 2 == 0 else 2
                heroes = [{"id": f"h{k + 1}", "template_id": TEMPLATES[(i + k) % len(TEMPLATES)]}
                          for k in range(n_heroes)]
                if name == "revisit":
                    heroes = heroes[:1]
                if name == "fight" and n_heroes == 1:
                    heroes[0]["template_id"] = "hero_template.warrior.veteran"
                before = len(created)
                err = None
                try:
                    fn(None, seed=rnd.randrange(1 << 30), heroes=heroes)
                except Exception as e:  # noqa: BLE001 - real dice: a route may get stuck / the hero may die
                    err = f"{type(e).__name__}: {str(e)[:160]}"
                d_ = created[-1] if len(created) > before else None
                if d_ is not None:
                    runs.append({"route": name, "heroes": len(heroes), "commands": len(d_.records),
                                 "committed": sum(r["status"] == "committed" for r in d_.records),
                                 "outcome": d_.pt.outcome, "scene": d_.pt.scene, "error": err,
                                 "revisit": getattr(d_, "revisit", None),
                                 "max_state_len": max((r["state_len"] for r in d_.records), default=0),
                                 "scene_changes": sum(r["scene_changed"] for r in d_.records)})
                    all_recs.extend(d_.records)
                i += 1
            report["series_wall_s"] = round(time.perf_counter() - t_series, 1)
            report["runs"] = runs
            sizes_after = file_sizes(data)
            report["sizes_after_series"] = sizes_after
            report["tables_before_series"] = tstats_before
            report["tables_after_series"] = table_stats(db_path)

            com = [r for r in all_recs if r["status"] == "committed"]
            rej = [r for r in all_recs if r["status"] != "committed"]
            report["series"] = {
                "commands": len(all_recs), "committed": len(com), "rejected": len(rej),
                "status_counts": dict(Counter(r["status"] for r in all_recs)),
                "types": dict(Counter(r["type"] for r in all_recs)),
                "committed_write_tx_per_cmd": dict(Counter(r["write_tx"] for r in com)),
                "committed_write_stmts_per_cmd": dict(Counter(r["write_stmts"] for r in com)),
                "committed_data_version_delta": dict(Counter(r["data_version"] for r in com)),
                "rejected_write_tx_per_cmd": dict(Counter(r["write_tx"] for r in rej)),
                "committed_tx_bytes": stats([r["tx_bytes"] for r in com], nd=0),
                "rejected_tx_bytes": stats([r["tx_bytes"] for r in rej], nd=0),
                "committed_ms": stats([r["ms"] for r in com]),
                "rejected_ms": stats([r["ms"] for r in rej]),
                "committed_ms_by_type": {t: stats([r["ms"] for r in com if r["type"] == t])
                                         for t in sorted({r["type"] for r in com})},
                "state_len": stats([r["state_len"] for r in all_recs], nd=0),
                "resp_bytes": stats([r["resp_bytes"] for r in all_recs], nd=0),
                "scene_changes": sum(r["scene_changed"] for r in all_recs),
                "wal_growth_bytes": sizes_after["db_wal"] - sizes_before["db_wal"],
                "db_growth_bytes": sizes_after["db"] - sizes_before["db"],
            }
            # slowest commands (with types) for the summary
            report["slowest10"] = sorted(({"type": r["type"], "status": r["status"], "ms": round(r["ms"], 1),
                                           "state_len": r["state_len"]} for r in all_recs),
                                         key=lambda x: -x["ms"])[:10]

            # ---------------------------------------------------------------- save-and-finish cost
            target = next((d_ for d_ in created if d_.pt.outcome is None and d_.pt.pending is None
                           and d_.pt.pause is None), None)
            if target is not None:
                d, dt, r = measure(meter, lambda: pc.post(f"{P}/{target.pid}/save-and-finish", json={}))
                report["save_and_finish"] = {"http": r.status_code, "ms": round(dt * 1000, 1), **d}
                d, dt, r = measure(meter, lambda: pc.post(f"{P}/{target.pid}/resume", json={}))
                report["resume"] = {"http": r.status_code, "ms": round(dt * 1000, 1), **d}
            # writes before any save in the whole series: the live state is written on every accepted command
            report["saves_rows_after_series_before_manual_save"] = report["tables_after_series"]["playthrough_saves"]
            meter.close()
            write_json(out / "p01_records.json", all_recs)
        report["sizes_after_shutdown"] = file_sizes(data)
    except Exception:
        report["fatal"] = traceback.format_exc()
        raise
    finally:
        write_json(out / "p01_writes.json", report)
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: report[k] for k in ("series", "idle_no_clients", "idle_ws_pc_display", "reads",
                                             "rejected_engine") if k in report}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
