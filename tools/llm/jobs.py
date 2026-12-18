"""File-based job queue and the background worker.

Work folder layout (outside the repository, see config.work_dir):
    queue/<job>.json      job spec + status + attempts (the only state; atomic replace on every change)
    out/<job>/            raw answers of every attempt and the accepted result.json
    cancel/<job>          cancel request for a running job
    STOP                  ask the worker to stop after the current request
    worker.json           pid, heartbeat, current job
    events.jsonl          one line per state change (observable long runs)

Guarantees:
  * a job id is unique; re-submitting the same spec is a no-op, a different spec under the same id is refused;
  * `done` jobs are never generated again (resume continues with what is left);
  * a job found `running` without a live worker goes back to `pending` (crash / interruption recovery);
  * a failed attempt is retried with the validator's findings; after `max_attempts` the job is `failed`.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import traceback

import httpx
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import client, runtime
from .config import DEFAULT_MODEL, work_dir

STATUSES = ("pending", "running", "done", "failed", "cancelled")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _spec_hash(spec: dict) -> str:
    keep = {k: spec.get(k) for k in ("kind", "model", "params", "deps")}
    return hashlib.sha256(json.dumps(keep, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


class Queue:
    def __init__(self, root: Path | None = None):
        self.root = root or work_dir()
        self.qdir = self.root / "queue"
        self.qdir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ jobs
    def path(self, jid: str) -> Path:
        return self.qdir / f"{jid}.json"

    def out(self, jid: str) -> Path:
        return self.root / "out" / jid

    def get(self, jid: str) -> dict | None:
        p = self.path(jid)
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    def put(self, job: dict) -> None:
        job["updated"] = _now()
        _atomic(self.path(job["id"]), job)

    def all(self) -> list[dict]:
        jobs = []
        for p in sorted(self.qdir.glob("*.json")):
            try:
                jobs.append(json.loads(p.read_text(encoding="utf-8")))
            except ValueError:
                continue
        return sorted(jobs, key=lambda j: (j.get("priority", 0) * -1, j["created"], j["id"]))

    def submit(self, jid: str, kind: str, params: dict, *, model: str | None = None, deps: list[str] | None = None,
               priority: int = 0, max_attempts: int = 3, group: str | None = None) -> dict:
        spec = {"id": jid, "kind": kind, "model": model, "params": params, "deps": deps or [], "priority": priority,
                "max_attempts": max_attempts, "group": group}
        h = _spec_hash(spec)
        old = self.get(jid)
        if old is not None:
            if old.get("hash") != h:
                raise ValueError(f"job {jid} already exists with a different spec")
            return old
        job = spec | {"hash": h, "status": "pending", "attempts": [], "created": _now()}
        self.put(job)
        self.event(jid, "submitted")
        return job

    def cancel(self, jid: str) -> str:
        job = self.get(jid)
        if job is None:
            raise KeyError(jid)
        if job["status"] == "pending":
            job["status"] = "cancelled"
            self.put(job)
            self.event(jid, "cancelled")
        elif job["status"] == "running":
            (self.root / "cancel").mkdir(exist_ok=True)
            (self.root / "cancel" / jid).write_text(_now())
        return job["status"]

    def retry(self, jid: str) -> None:
        job = self.get(jid)
        if job and job["status"] in ("failed", "cancelled"):
            job["status"] = "pending"
            job["attempts_before_retry"] = len(job["attempts"])
            self.put(job)
            self.event(jid, "requeued")

    def event(self, jid: str | None, what: str, **data: Any) -> None:
        line = json.dumps({"t": _now(), "job": jid, "event": what, **data}, ensure_ascii=False)
        with open(self.root / "events.jsonl", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def summary(self) -> dict:
        jobs = self.all()
        counts = {s: sum(1 for j in jobs if j["status"] == s) for s in STATUSES}
        w = self.worker()
        return {"counts": counts, "worker": w, "server": runtime.state(),
                "running": [j["id"] for j in jobs if j["status"] == "running"],
                "failed": [j["id"] for j in jobs if j["status"] == "failed"]}

    # ------------------------------------------------------------------ worker state
    def worker(self) -> dict:
        p = self.root / "worker.json"
        if not p.is_file():
            return {}
        w = json.loads(p.read_text(encoding="utf-8"))
        w["alive"] = runtime._alive(w.get("pid"))
        return w

    def recover(self) -> list[str]:
        """Jobs left `running` by a dead worker go back to `pending` (their finished attempts are kept)."""
        if self.worker().get("alive") and self.worker().get("pid") != os.getpid():
            return []
        back = []
        for j in self.all():
            if j["status"] == "running":
                j["status"] = "pending"
                self.put(j)
                self.event(j["id"], "recovered")
                back.append(j["id"])
        return back

    def next_ready(self, prefer_model: str | None, group: str | None = None) -> dict | None:
        jobs = self.all()
        status = {j["id"]: j["status"] for j in jobs}
        ready = []
        for j in jobs:
            if j["status"] != "pending":
                continue
            if any(status.get(d) in ("failed", "cancelled") for d in j["deps"]):
                j["status"] = "cancelled"
                j["error"] = "a dependency failed"
                self.put(j)
                self.event(j["id"], "cancelled", reason="dependency")
                continue
            if all(status.get(d) == "done" for d in j["deps"]) and (group is None or j.get("group") == group):
                ready.append(j)
        if not ready:
            return None
        same = [j for j in ready if (j.get("model") or DEFAULT_MODEL) == prefer_model]
        return (same or ready)[0]


# ---------------------------------------------------------------------- handlers

@dataclass
class Request:
    messages: list[dict]
    schema: dict | None = None
    temperature: float = 0.6
    max_tokens: int = 4096
    think: bool = False
    timeout: float = 600


class Handler:
    """A task kind: `request` builds the prompt (with feedback of the previous attempt), `accept` validates."""
    llm = True

    def request(self, job: dict, q: Queue, feedback: dict | None) -> Request:
        raise NotImplementedError

    def accept(self, job: dict, q: Queue, answer: client.Answer) -> tuple[Any, list[dict]]:
        """(result, problems). The result is stored only when no problem has level 'error'."""
        raise NotImplementedError

    def run(self, job: dict, q: Queue) -> tuple[Any, list[dict]]:          # non-LLM steps (import, render, playtest)
        raise NotImplementedError

    def on_done(self, job: dict, q: Queue, result: Any) -> None:
        pass


HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[type], type]:
    def deco(cls: type) -> type:
        HANDLERS[kind] = cls()
        return cls
    return deco


def repair_messages(base: list[dict], previous: str, problems: list[dict]) -> list[dict]:
    lines = "\n".join(f"- {p['where']}: {p['message']}" for p in problems if p["level"] == "error")
    return base + [
        {"role": "assistant", "content": previous},
        {"role": "user", "content": "Проверка нашла ошибки:\n" + lines + "\nИсправь только перечисленное, всё остальное "
                                    "оставь как было. Верни полный исправленный ответ в том же формате."},
    ]


def _cancel_flag(q: Queue, jid: str) -> Path:
    return q.root / "cancel" / jid


def process(job: dict, q: Queue) -> dict:
    """Run one job to done/failed/cancelled (attempts with feedback). Returns the updated job."""
    from . import tasks  # noqa: F401  (registers the handlers)

    h = HANDLERS[job["kind"]]
    job["status"] = "running"
    job["started"] = job.get("started") or _now()
    q.put(job)
    q.event(job["id"], "running", attempt=len(job["attempts"]) + 1)
    out = q.out(job["id"])
    out.mkdir(parents=True, exist_ok=True)
    flag = _cancel_flag(q, job["id"])
    cancelled = lambda: flag.exists() or (q.root / "STOP_NOW").exists()  # noqa: E731
    feedback = None
    if job["attempts"] and job["attempts"][-1].get("problems"):
        last = job["attempts"][-1]
        prev = (out / f"attempt-{last['n']}.txt")
        if prev.is_file():
            feedback = {"previous": prev.read_text(encoding="utf-8"), "problems": last["problems"]}
    start_n = len(job["attempts"]) - job.get("attempts_before_retry", 0)
    while start_n < job["max_attempts"]:
        n = len(job["attempts"]) + 1
        start_n += 1
        att: dict = {"n": n, "started": _now()}
        t0 = time.time()
        try:
            if h.llm:
                model = job.get("model") or DEFAULT_MODEL
                runtime.start(model)
                req = h.request(job, q, feedback)
                msgs = req.messages if feedback is None else repair_messages(req.messages, feedback["previous"], feedback["problems"])
                ans = client.chat(msgs, schema=req.schema, temperature=req.temperature, max_tokens=req.max_tokens,
                                  think=req.think, timeout=req.timeout, cancelled=cancelled)
                (out / f"attempt-{n}.txt").write_text(ans.content, encoding="utf-8")
                if ans.reasoning:
                    (out / f"attempt-{n}.reasoning.txt").write_text(ans.reasoning, encoding="utf-8")
                att["metrics"] = ans.metrics() | {"model": model, "repair": feedback is not None}
                att["resources"] = runtime.gpu_mb() | {"server_rss_mb": runtime.state().get("rss_mb"),
                                                       "worker_rss_mb": runtime.rss_mb(os.getpid())}
                if ans.finish == "length":
                    result, problems = None, [{"level": "error", "code": "truncated", "where": "answer",
                                               "message": "ответ оборвался: уложись в меньший объём"}]
                else:
                    try:
                        result, problems = h.accept(job, q, ans)
                    except ValueError as e:
                        result, problems = None, [{"level": "error", "code": "parse", "where": "answer",
                                                   "message": f"ответ не разобран: {str(e)[:200]}"}]
                feedback = {"previous": ans.content, "problems": problems}
            else:
                result, problems = h.run(job, q)
        except client.Cancelled:
            by_user = flag.exists()                  # `cancel <id>` ends the job; `stop --now` only interrupts it
            flag.unlink(missing_ok=True)
            att["wall_s"] = round(time.time() - t0, 2)
            att["outcome"] = "cancelled" if by_user else "interrupted"
            job["attempts"].append(att)
            job["attempts_before_retry"] = job.get("attempts_before_retry", 0) + (0 if by_user else 1)
            job["status"] = "cancelled" if by_user else "pending"
            q.put(job)
            q.event(job["id"], "cancelled" if by_user else "interrupted")
            return job
        except (TimeoutError, RuntimeError, OSError, httpx.HTTPError) as e:   # server crash / timeout: retried, restarted
            result, problems = None, [{"level": "error", "code": "runtime", "where": "server", "message": str(e)[:300]}]
            feedback = None
            if h.llm and not runtime.state().get("healthy"):
                runtime.stop()
        except Exception as e:                                   # a bug in a handler: fail the job, keep the worker
            result, problems = None, [{"level": "error", "code": "crash", "where": "handler",
                                       "message": f"{type(e).__name__}: {e}"[:300]}]
            (out / f"attempt-{n}.traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
            att["problems"] = problems
            att["wall_s"] = round(time.time() - t0, 2)
            job["attempts"].append(att)
            job["status"] = "failed"
            job["error"] = problems[0]["message"]
            q.put(job)
            q.event(job["id"], "failed", reason="crash")
            return job
        att["wall_s"] = round(time.time() - t0, 2)
        att["problems"] = problems
        errs = [p for p in problems if p["level"] == "error"]
        att["accepted"] = not errs
        job["attempts"].append(att)
        q.put(job)
        q.event(job["id"], "attempt", n=n, accepted=not errs, errors=len(errs), **(att.get("metrics") or {}))
        if not errs:
            _atomic(out / "result.json", result)
            job["status"] = "done"
            job["finished"] = _now()
            job["first_try"] = n == 1 + job.get("attempts_before_retry", 0)
            q.put(job)
            h.on_done(job, q, result)
            q.event(job["id"], "done", attempts=n)
            return job
    job["status"] = "failed"
    job["error"] = "validation failed after all attempts"
    q.put(job)
    q.event(job["id"], "failed")
    return job


def result(q: Queue, jid: str) -> Any:
    p = q.out(jid) / "result.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def work(q: Queue | None = None, *, once: bool = False, idle_exit: float | None = 5.0, group: str | None = None) -> int:
    """The worker loop. Stops on the STOP file, when the queue is empty (`idle_exit` seconds) or after one job."""
    q = q or Queue()
    w = q.worker()
    if w.get("alive") and w.get("pid") != os.getpid():
        raise RuntimeError(f"another worker is running (pid {w['pid']})")
    (q.root / "STOP").unlink(missing_ok=True)
    (q.root / "STOP_NOW").unlink(missing_ok=True)
    info = {"pid": os.getpid(), "started": _now(), "heartbeat": _now(), "current": None, "done": 0}
    _atomic(q.root / "worker.json", info)
    q.recover()
    q.event(None, "worker_start", pid=os.getpid())
    idle_since = time.time()
    done = 0
    try:
        while True:
            if (q.root / "STOP").exists() or (q.root / "STOP_NOW").exists():
                q.event(None, "worker_stop", reason="STOP file")
                break
            cur = runtime.state().get("model") if runtime.state().get("alive") else None
            job = q.next_ready(cur, group)
            if job is None:
                if idle_exit is not None and time.time() - idle_since > idle_exit:
                    break
                time.sleep(1.0)
                continue
            info.update(current=job["id"], heartbeat=_now())
            _atomic(q.root / "worker.json", info)
            process(job, q)
            done += 1
            info.update(current=None, heartbeat=_now(), done=done)
            _atomic(q.root / "worker.json", info)
            idle_since = time.time()
            if once:
                break
    finally:
        info.update(current=None, heartbeat=_now(), stopped=_now())
        _atomic(q.root / "worker.json", info)
        q.event(None, "worker_exit", done=done)
    return done
