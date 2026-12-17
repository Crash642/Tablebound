"""Shared helpers for TABLEBOUND balance research (model-only, stdlib only).

Every experiment writes a manifest (id, git SHA, seeds, n, command, python) next to its raw
JSONL/CSV output. RNG is always an explicit ``random.Random`` seeded from a string key, so
results never depend on execution order, wall clock or process count.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import random
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# TB_BALANCE_OUT overrides the (git-ignored) output folder; default keeps the night-1 location.
OUT_DIR = Path(os.environ.get("TB_BALANCE_OUT") or (REPO / ".night-development" / "2026-12-17" / "research"))


def out_dir() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUT_DIR


def git_sha() -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", "tools/balance"],
            cwd=REPO, capture_output=True, text=True, check=True,
        ).stdout.strip()
        return sha + ("+dirty-tools" if dirty else "")
    except Exception:  # pragma: no cover - git missing
        return "unknown"


def rng_for(experiment: str, seed: int, replica: int = 0) -> random.Random:
    """Independent RNG per (experiment, seed, replica). String seeding is stable across runs."""
    key = f"{experiment}:{seed}:{replica}".encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def quantile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return float("nan")
    idx = q * (len(sorted_values) - 1)
    lo, hi = math.floor(idx), math.ceil(idx)
    if lo == hi:
        return float(sorted_values[lo])
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (idx - lo)


def bootstrap_quantile_ci(values: list[float], q: float, rng: random.Random,
                          reps: int = 200) -> tuple[float, float]:
    n = len(values)
    if n == 0:
        return (float("nan"), float("nan"))
    ests = []
    for _ in range(reps):
        sample = sorted(values[rng.randrange(n)] for _ in range(n))
        ests.append(quantile(sample, q))
    ests.sort()
    return (quantile(ests, 0.025), quantile(ests, 0.975))


def manifest(experiment: str, *, seeds, n, params: dict | None = None, notes: str = "") -> dict:
    return {
        "experiment": experiment,
        "label": "MODEL-ONLY (candidate model, not the real engine)",
        "git_sha": git_sha(),
        "command": " ".join([Path(sys.executable).name] + [Path(sys.argv[0]).as_posix()] + sys.argv[1:]),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "seeds": seeds,
        "n": n,
        "params": params or {},
        "notes": notes,
    }


def write_jsonl(name: str, rows) -> Path:
    path = out_dir() / name
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def write_csv(name: str, rows: list[dict]) -> Path:
    path = out_dir() / name
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def write_json(name: str, obj) -> Path:
    path = out_dir() / name
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                    encoding="utf-8")
    return path


def write_md(name: str, text: str) -> Path:
    path = out_dir() / name
    path.write_text(text, encoding="utf-8")
    return path


def md_table(headers: list[str], rows: list[list]) -> str:
    def fmt(v):
        if isinstance(v, float):
            return f"{v:.3f}" if abs(v) < 10 else f"{v:.1f}"
        return str(v)
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        lines.append("| " + " | ".join(fmt(v) for v in r) + " |")
    return "\n".join(lines)


def pct(p: float) -> str:
    return f"{100 * p:.1f}%"
