"""CLI of the local content pipeline. Run from the repository root with the backend venv:

    python -m tools.llm models                         # registry + which model files are present
    python -m tools.llm serve start --model qwen4-35b-a3b | serve stop | serve status
    python -m tools.llm submit job.json                # one job or a list: {id, kind, params, model?, deps?}
    python -m tools.llm work [--detach] [--once] [--keep]   # process the queue (detached = keeps running in background)
    python -m tools.llm status [--json]                # counts, worker, server, failed jobs
    python -m tools.llm show <job>                     # spec, attempts, problems, result path
    python -m tools.llm cancel <job> | retry <job> | stop [--now]
    python -m tools.llm bench …                        # model comparison (tools/llm/bench.py)
    python -m tools.llm adapt …                        # staged literary adaptation (tools/llm/pipeline.py)
    python -m tools.llm mapart submit|compose …        # map backgrounds from model tile sets (tools/llm/mapart.py)
    python -m tools.llm voice [--campaign …] [--dry]   # narration voice-over, Silero aidar (tools/llm/voice.py)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

from . import jobs, runtime
from .config import MODELS, ROOT, work_dir


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["voice"]:            # its own options start with "--" (argparse REMAINDER would refuse them)
        from . import voice
        return voice.main(argv[1:])
    ap = argparse.ArgumentParser(prog="python -m tools.llm")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("models")
    s = sub.add_parser("serve")
    s.add_argument("action", choices=["start", "stop", "status"])
    s.add_argument("--model")
    s.add_argument("--ctx", type=int)
    s = sub.add_parser("submit")
    s.add_argument("file")
    s = sub.add_parser("work")
    s.add_argument("--detach", action="store_true")
    s.add_argument("--once", action="store_true")
    s.add_argument("--keep", action="store_true", help="wait for new jobs instead of exiting when the queue is empty")
    s.add_argument("--group")
    s = sub.add_parser("status")
    s.add_argument("--json", action="store_true")
    for name in ("show", "cancel", "retry"):
        s = sub.add_parser(name)
        s.add_argument("job")
    s = sub.add_parser("stop")
    s.add_argument("--now", action="store_true", help="also abort the request in flight")
    s = sub.add_parser("bench")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub.add_parser("adapt")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub.add_parser("mapart")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("voice", help="narration voice-over: --campaign, --force, --dry")   # routed before parsing
    a = ap.parse_args(argv)
    q = jobs.Queue()

    if a.cmd == "models":
        for k, m in MODELS.items():
            print(f"{k:16} {'OK ' if m.path().is_file() else '-- '} {m.title} [{m.licence}]")
    elif a.cmd == "serve":
        if a.action == "start":
            _print(runtime.start(a.model or "qwen4-35b-a3b", ctx=a.ctx))
        elif a.action == "stop":
            print("stopped" if runtime.stop() else "not running")
        else:
            _print(runtime.state() | runtime.gpu_mb() | runtime.system_ram())
    elif a.cmd == "submit":
        data = json.loads(open(a.file, encoding="utf-8").read())
        for j in data if isinstance(data, list) else [data]:
            r = q.submit(j["id"], j["kind"], j["params"], model=j.get("model"), deps=j.get("deps"),
                         priority=j.get("priority", 0), max_attempts=j.get("max_attempts", 3), group=j.get("group"))
            print(r["id"], r["status"])
    elif a.cmd == "work":
        if a.detach:
            logs = work_dir() / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            args = [sys.executable, "-X", "utf8", "-m", "tools.llm", "work"] + (["--keep"] if a.keep else []) + \
                   (["--group", a.group] if a.group else [])
            flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
            with open(logs / f"worker-{time.strftime('%Y%m%d-%H%M%S')}.log", "wb") as fh:
                p = subprocess.Popen(args, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     creationflags=flags)
            print(f"worker started, pid {p.pid}")
        else:
            n = jobs.work(q, once=a.once, idle_exit=None if a.keep else 5.0, group=a.group)
            print(f"processed {n} job(s)")
    elif a.cmd == "status":
        st = q.summary()
        if a.json:
            _print(st)
        else:
            c = st["counts"]
            w = st["worker"]
            sv = st["server"]
            print(f"jobs: {c}")
            print(f"worker: {'alive pid ' + str(w.get('pid')) + ', current ' + str(w.get('current')) if w.get('alive') else 'not running'}")
            print(f"server: {sv.get('model') + ' healthy' if sv.get('healthy') else 'not running'}")
            if st["failed"]:
                print("failed:", ", ".join(st["failed"]))
    elif a.cmd == "show":
        j = q.get(a.job)
        if j is None:
            print("no such job")
            return 1
        j["result_path"] = str(q.out(a.job) / "result.json")
        _print(j)
    elif a.cmd == "cancel":
        print(q.cancel(a.job))
    elif a.cmd == "retry":
        q.retry(a.job)
        print("requeued")
    elif a.cmd == "stop":
        (q.root / ("STOP_NOW" if a.now else "STOP")).write_text(time.strftime("%Y-%m-%dT%H:%M:%S"))
        print("stop requested")
    elif a.cmd == "bench":
        from . import bench
        return bench.main(a.rest)
    elif a.cmd == "mapart":
        from . import mapart
        return mapart.main(a.rest)
    elif a.cmd == "adapt":
        from . import pipeline
        return pipeline.main(a.rest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
