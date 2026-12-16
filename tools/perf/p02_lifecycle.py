"""MAP-P02: lifecycle «открыть/взять -> перейти -> вернуться -> сохранить и завершить -> рестарт -> продолжить»
on the built-in «Чёрная башня» through the real play API, snapshot immutability, exit without saving,
an emulated write failure during save-and-finish and a hard process kill (os._exit) after a save.

Run (from the repo root):
    backend/.venv/Scripts/python tools/perf/p02_lifecycle.py --out <dir>
Only a temporary data folder (tempfile) is used. "Restart" = the app is shut down (lifespan exit closes the
store) and a NEW create_app() opens the same folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from contextlib import closing
from pathlib import Path

from _common import P, LoopbackClient, env_info, file_sizes, make_api_driver_cls, solo_lobby, write_json

CID = "black_tower"
HERO = "hero_template.warrior.veteran"


def h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def raw_save_row(db: Path, pid: str) -> dict | None:
    uri = "file:" + db.resolve().as_posix() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as c:
        r = c.execute("SELECT revision, saved_at, state_json FROM playthrough_saves WHERE playthrough_id=?",
                      (pid,)).fetchone()
        n = c.execute("SELECT count(*) FROM playthrough_saves WHERE playthrough_id=?", (pid,)).fetchone()[0]
        live = c.execute("SELECT revision, status, length(state_json) FROM playthroughs WHERE id=?", (pid,)).fetchone()
        ic = c.execute("PRAGMA integrity_check").fetchone()[0]
    if r is None:
        return {"rows": n, "live": live, "integrity": ic}
    return {"rows": n, "revision": r[0], "saved_at": r[1], "sha": hashlib.sha256(r[2].encode()).hexdigest()[:16],
            "live": live, "integrity": ic}


def cmd(pc, pid, type_, **payload):
    rev = pc.get(f"{P}/{pid}/view").json()["revision"]
    return pc.post(f"{P}/{pid}/commands", json={"command_id": uuid.uuid4().hex, "type": type_,
                                                "expected_revision": rev, "payload": payload}).json()


def child(data: Path, pid: str, outfile: Path) -> None:
    """Separate process: resume, play, save, play more, then die without any cleanup."""
    from app.api.play import service_for
    from app.main import create_app
    from game import bt_routes
    app = create_app(data)
    pc = LoopbackClient(app)
    pc.__enter__()
    svc = service_for(data)
    r = pc.post(f"{P}/{pid}/resume", json={"discard_unsaved": True})
    assert r.status_code == 200, r.text
    d = make_api_driver_cls()(pc, svc, pid)
    def hop():
        d.travel("h1", "hatch", bt_routes.HALL_TRAPDOOR if d.pt.scene == "hall" else bt_routes.ARCHIVE_TRAPDOOR)
    hop()                                                     # hall <-> archive
    d.settle()
    s = pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert s.status_code == 200, s.text
    saved = svc.plays.get_save(pid)
    r = pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200, r.text
    d._reload()
    hop()                                                     # unsaved progress after the save
    info, st = svc.plays.load(pid)
    outfile.write_text(json.dumps({"save_sha": h(saved["state"]), "save_revision": saved["revision"],
                                   "live_revision": info["revision"], "live_sha": h(st),
                                   "live_scene": st["scene"]}), encoding="utf-8")
    os._exit(9)                                               # crash: no lifespan exit, no engine dispose


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--child", nargs=3)
    args = ap.parse_args()
    if args.child:
        child(Path(args.child[0]), args.child[1], Path(args.child[2]))
        return
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="tb_perf_p02_"))
    data = tmp / "data"
    rep: dict = {"env": env_info(), "data_dir": "<tempfile>", "checks": {}}
    checks = rep["checks"]

    def check(name: str, ok: bool, detail=None):
        checks[name] = {"ok": bool(ok), "detail": detail}

    from app.api.play import service_for
    from app.main import create_app
    from game import bt_routes
    ApiDriver = make_api_driver_cls()
    try:
        # ===================================================== run 1: take -> transition -> return -> save
        app = create_app(data)
        with LoopbackClient(app) as pc:
            svc = service_for(data)
            db = svc.store.path
            pid = solo_lobby(pc, CID, [HERO])
            d = ApiDriver(pc, svc, pid)
            d.settle()
            d.travel("h1", "well", bt_routes.YARD_WELL)                 # yard -> archive
            bt_routes._archive_loot(d, "h1", lever=True)                # open / take
            inv_loot = sorted(d.hero("h1").inventory)
            d.travel("h1", "hatch", bt_routes.ARCHIVE_TRAPDOOR)         # -> hall
            d.travel("h1", "hatch", bt_routes.HALL_TRAPDOOR)            # return -> archive
            d.settle()
            check("route_reached_archive_again", d.pt.scene == "archive", d.pt.scene)
            check("loot_not_duplicated_on_return", sorted(d.hero("h1").inventory) == inv_loot,
                  {"after_loot": inv_loot, "after_return": sorted(d.hero("h1").inventory)})
            rep["run1_commands"] = d.commands
            check("no_save_before_manual_save", pc.get("/api/v2/saves").json() == [] and
                  svc.plays.get_save(pid) is None)
            raw = raw_save_row(db, pid)
            rep["db_before_save"] = raw
            check("live_state_persisted_before_save (as is: per-command write of the live row)",
                  raw["live"] is not None and raw["live"][0] == d.rev, raw["live"])
            r = pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": d.rev})
            check("save_and_finish_200", r.status_code == 200, r.text[:300])
            S1 = svc.plays.get_save(pid)
            S1_sha = h(S1["state"])
            rep["S1"] = {"revision": S1["revision"], "sha": S1_sha, "raw": raw_save_row(db, pid)}
            late = cmd(pc, pid, "end_turn", hero="h1")
            check("commands_refused_after_finish", late.get("error", {}).get("code") == "playthrough_finished", late)
        rep["sizes_after_shutdown_1"] = file_sizes(data)

        # ===================================================== restart 1: continue exactly S1
        app = create_app(data)
        with LoopbackClient(app) as pc:
            svc = service_for(data)
            saves = pc.get("/api/v2/saves").json()
            check("restart_lists_one_save", len(saves) == 1 and saves[0]["playthrough_id"] == pid,
                  [{k: s[k] for k in ("playthrough_id", "status", "unsaved_progress")} for s in saves])
            check("save_list_public_no_rng", "rng" not in json.dumps(saves))
            r = pc.post(f"{P}/{pid}/resume", json={})
            check("resume_200", r.status_code == 200, r.text[:200])
            info, st = svc.plays.load(pid)
            check("resumed_state_equals_S1", h(st) == S1_sha, {"live": h(st), "S1": S1_sha})
            check("resume_new_revision", info["revision"] > S1["revision"], [info["revision"], S1["revision"]])
            d = ApiDriver(pc, svc, pid)
            d.travel("h1", "hatch", bt_routes.ARCHIVE_TRAPDOOR)         # continue: archive -> hall
            check("continue_after_restart_ok", d.pt.scene == "hall", d.pt.scene)
            check("S1_immutable_after_commands", h(svc.plays.get_save(pid)["state"]) == S1_sha)
            ex = pc.post(f"{P}/{pid}/exit").json()
            check("exit_without_save_reports_not_saved", ex.get("saved") is False, ex)
            check("S1_immutable_after_exit", h(svc.plays.get_save(pid)["state"]) == S1_sha)
            # a second, independent playthrough with its own save
            pid2 = solo_lobby(pc, CID, ["hero_template.rogue.pickpocket"])
            d2 = ApiDriver(pc, svc, pid2)
            d2.settle()
            d2.goto("h1", (3, 8))
            r = pc.post(f"{P}/{pid2}/save-and-finish", json={})
            check("second_playthrough_saved", r.status_code == 200, r.text[:200])
            check("S1_untouched_by_second_playthrough", h(svc.plays.get_save(pid)["state"]) == S1_sha)

        # ===================================================== restart 2: unsaved progress, discard, S2, write failure
        app = create_app(data)
        with LoopbackClient(app, raise_server_exceptions=False) as pc:
            svc = service_for(data)
            saves = {s["playthrough_id"]: s for s in pc.get("/api/v2/saves").json()}
            check("restart2_two_saves_one_per_playthrough", set(saves) == {pid, pid2}, list(saves))
            check("restart2_unsaved_progress_flag", saves[pid]["unsaved_progress"] is True, saves[pid]["unsaved_progress"])
            r = pc.post(f"{P}/{pid}/resume", json={})
            check("resume_refused_with_unsaved_progress", r.status_code == 409 and
                  r.json()["error"]["code"] == "unsaved_progress", r.text[:200])
            r = pc.post(f"{P}/{pid}/resume", json={"discard_unsaved": True})
            info, st = svc.plays.load(pid)
            check("resume_discard_restores_S1", r.status_code == 200 and h(st) == S1_sha)
            d = ApiDriver(pc, svc, pid)
            d.travel("h1", "hatch", bt_routes.ARCHIVE_TRAPDOOR)
            r = pc.post(f"{P}/{pid}/save-and-finish", json={})
            S2 = svc.plays.get_save(pid)
            S2_sha = h(S2["state"])
            check("second_manual_save_replaces_first", r.status_code == 200 and S2_sha != S1_sha and
                  raw_save_row(svc.store.path, pid)["rows"] == 1, {"S2": S2_sha})
            pc.post(f"{P}/{pid}/resume", json={})
            d._reload()
            d.travel("h1", "hatch", bt_routes.HALL_TRAPDOOR)            # progress after S2
            rev_before_fail = svc.plays.load(pid)[0]["revision"]

            # ---- emulated write failure on the save transaction (disk I/O error at the INSERT/UPDATE)
            from sqlalchemy import event

            def boom(conn, cursor, statement, parameters, context, executemany):
                if "playthrough_saves" in statement and statement.lstrip().upper().startswith(("INSERT", "UPDATE")):
                    raise sqlite3.OperationalError("disk I/O error (emulated)")
            event.listen(svc.store.engine, "before_cursor_execute", boom)
            try:
                r = pc.post(f"{P}/{pid}/save-and-finish", json={})
            finally:
                event.remove(svc.store.engine, "before_cursor_execute", boom)
            info, st = svc.plays.load(pid)
            rep["write_failure_response"] = {"http": r.status_code, "body": r.text[:300]}
            check("write_failure_answers_error", r.status_code >= 500 or r.status_code == 409, r.status_code)
            check("write_failure_keeps_last_manual_save_S2", h(svc.plays.get_save(pid)["state"]) == S2_sha)
            check("write_failure_playthrough_still_active", info["status"] == "active" and
                  info["revision"] == rev_before_fail, {"status": info["status"], "rev": info["revision"]})
            r = pc.post(f"{P}/{pid}/save-and-finish", json={})
            check("save_works_again_after_failure", r.status_code == 200, r.text[:200])
            S3 = svc.plays.get_save(pid)
            S3_sha = h(S3["state"])
            check("S3_is_live_state_at_save", h(st) == S3_sha)
        rep["sizes_after_shutdown_3"] = file_sizes(data)

        # ===================================================== hard kill after a save (separate process)
        res_file = tmp / "child.json"
        t0 = time.perf_counter()
        cp = subprocess.run([sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--child", str(data), pid,
                             str(res_file)], capture_output=True, text=True, timeout=600,
                            cwd=str(Path(__file__).resolve().parent))
        rep["child"] = {"returncode": cp.returncode, "stderr_tail": cp.stderr[-800:], "s": round(time.perf_counter() - t0, 1)}
        check("child_killed_with_os_exit_9", cp.returncode == 9, cp.returncode)
        cres = json.loads(res_file.read_text(encoding="utf-8"))
        rep["child_result"] = cres
        rep["sizes_after_kill_before_reopen"] = file_sizes(data)
        app = create_app(data)
        with LoopbackClient(app) as pc:
            svc = service_for(data)
            raw = raw_save_row(svc.store.path, pid)
            rep["after_kill_raw"] = raw
            check("after_kill_integrity_ok", raw["integrity"] == "ok", raw["integrity"])
            save = svc.plays.get_save(pid)
            check("after_kill_last_manual_save_intact", h(save["state"]) == cres["save_sha"] and
                  save["revision"] == cres["save_revision"])
            info, st = svc.plays.load(pid)
            check("after_kill_committed_live_commands_durable (as is)", info["revision"] == cres["live_revision"]
                  and h(st) == cres["live_sha"], {"rev": info["revision"], "child": cres["live_revision"]})
            r = pc.post(f"{P}/{pid}/resume", json={})
            check("after_kill_resume_requires_discard", r.status_code == 409, r.status_code)
            r = pc.post(f"{P}/{pid}/resume", json={"discard_unsaved": True})
            info, st = svc.plays.load(pid)
            check("after_kill_resume_restores_last_save", r.status_code == 200 and h(st) == cres["save_sha"])
            check("other_playthrough_save_untouched", svc.plays.get_save(pid2) is not None)
    except Exception:
        rep["fatal"] = traceback.format_exc()
        raise
    finally:
        rep["passed"] = sum(c["ok"] for c in checks.values())
        rep["failed"] = [k for k, c in checks.items() if not c["ok"]]
        write_json(out / "p02_lifecycle.json", rep)
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"passed": rep["passed"], "total": len(checks), "failed": rep["failed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
