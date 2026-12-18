"""llama-server lifecycle: one model at a time, loopback only, observable (state file + log + resource samples).

The server runs detached, so the author (or Claude) can keep working while a queue is processed; ``state()`` tells
whether it is alive and which model it serves. Offload is chosen by llama.cpp's own ``--fit`` (dense layers or MoE
experts that do not fit the GPU stay on the CPU), so a weaker machine gets a slower but working setup without tuning.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import httpx

from .config import HOST, MODELS, PORT, Model, runtime_dir, work_dir


def _state_file() -> Path:
    return work_dir() / "server.json"


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259                                         # STILL_ACTIVE


def rss_mb(pid: int) -> float | None:
    """Working set of a process in MiB (Windows), None when unavailable."""
    if sys.platform != "win32":
        return None

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]
    h = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x0010, False, pid)
    if not h:
        return None
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    ctypes.windll.kernel32.CloseHandle(h)
    return round(pmc.WorkingSetSize / 2**20, 1) if ok else None


def gpu_mb() -> dict:
    """Total used VRAM and the share of each compute process (nvidia-smi), {} without an NVIDIA GPU."""
    try:
        total = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        used, cap, util = (float(x) for x in total.strip().splitlines()[0].split(","))
        return {"vram_used_mb": used, "vram_total_mb": cap, "gpu_util": util}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


def system_ram() -> dict:
    if sys.platform != "win32":
        return {}

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    ms = MS()
    ms.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return {"ram_total_mb": round(ms.ullTotalPhys / 2**20), "ram_avail_mb": round(ms.ullAvailPhys / 2**20)}


def served_model(port: int) -> str | None:
    """The model file the server on `port` actually serves (/v1/models), None when nothing answers."""
    try:
        r = httpx.get(f"http://{HOST}:{port}/v1/models", timeout=3)
        data = r.json().get("data") or [{}]
        return str(data[0].get("id") or "")
    except (httpx.HTTPError, ValueError):
        return None


def _serves(port: int, m: Model) -> bool:
    got = served_model(port)
    return bool(got) and Path(got.replace("\\", "/")).name.lower() in (Path(m.file).name.lower(), Path(m.file).stem.lower())


def _ours_on_port(port: int) -> list[int]:
    """llama-server processes of OUR runtime folder listening on `port` that no state file knows about (Windows):
    e.g. left by a worker killed hard. Two servers on one port answer at random — they must not survive."""
    if sys.platform != "win32":
        return []
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout
    pids = []
    exe = str(runtime_dir()).lower()
    for line in out.splitlines():
        pid, _, cmd = line.partition("\t")
        low = cmd.lower()
        if exe in low and f"--port {port}" in low and pid.strip().isdigit():
            pids.append(int(pid))
    return pids


def state() -> dict:
    """{} when no server was started; otherwise the state file plus `alive`, `healthy` and current resources."""
    f = _state_file()
    if not f.is_file():
        return {}
    st = json.loads(f.read_text(encoding="utf-8"))
    st["alive"] = _alive(st.get("pid"))
    st["healthy"] = False
    if st["alive"]:
        try:
            ok = httpx.get(f"http://{HOST}:{st['port']}/health", timeout=3).status_code == 200
            st["healthy"] = ok and st.get("model") in MODELS and _serves(st["port"], MODELS[st["model"]])
        except httpx.HTTPError:
            pass
        st["rss_mb"] = rss_mb(st["pid"])
    return st


def base_url() -> str:
    st = state()
    if not st.get("healthy"):
        raise RuntimeError("llama-server is not running: python -m tools.llm serve --model <key>")
    return f"http://{HOST}:{st['port']}"


def command(m: Model, port: int = PORT, ctx: int | None = None) -> list[str]:
    exe = runtime_dir() / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
    n_ctx = ctx or m.ctx
    return [str(exe), "-m", str(m.path()), "--host", HOST, "--port", str(port), "-c", str(n_ctx),
            "--fit", "on", "--fit-ctx", str(n_ctx), "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
            "-np", "1", "--jinja", "--metrics", "--no-webui", *m.args]


def start(key: str, *, ctx: int | None = None, port: int = PORT, timeout: float = 900) -> dict:
    """Start (or keep) the server for model `key`; another running model is stopped first. Waits until healthy."""
    m = MODELS[key]
    if not m.path().is_file():
        raise FileNotFoundError(f"model file missing: {m.file}")
    st = state()
    if st.get("healthy") and st.get("model") == key and (ctx is None or st.get("ctx") == (ctx or m.ctx)):
        return st
    if st.get("alive"):
        stop()
    stray = _ours_on_port(port)
    for pid in stray:                                   # our own server nobody tracks: stop it before loading another
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    if stray:
        time.sleep(1.0)
    if served_model(port) is not None:
        raise RuntimeError(f"port {port} is taken by another program; set TABLEBOUND_LLM_PORT to a free port")
    wd = work_dir()
    (wd / "logs").mkdir(parents=True, exist_ok=True)
    log = wd / "logs" / f"server-{key}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    cmd = command(m, port, ctx)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
    with open(log, "wb") as fh:
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=flags, cwd=str(runtime_dir()))
    t0 = time.time()
    info = {"pid": proc.pid, "model": key, "port": port, "ctx": ctx or m.ctx, "log": str(log), "started": t0,
            "args": cmd[1:]}
    _state_file().write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    while time.time() - t0 < timeout:
        if not _alive(proc.pid):
            raise RuntimeError(f"llama-server exited during load, see {log}")
        try:
            if httpx.get(f"http://{HOST}:{port}/health", timeout=3).status_code == 200 and _serves(port, m):
                info["load_s"] = round(time.time() - t0, 1)
                _state_file().write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
                return state()
        except httpx.HTTPError:
            pass
        time.sleep(1.0)
    stop()
    raise TimeoutError(f"llama-server did not become healthy in {timeout}s")


def stop() -> bool:
    st = state()
    pid = st.get("pid")
    if not st.get("alive"):
        _state_file().unlink(missing_ok=True)
        return False
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        os.kill(pid, 15)
    for _ in range(50):
        if not _alive(pid):
            break
        time.sleep(0.2)
    _state_file().unlink(missing_ok=True)
    for other in _ours_on_port(st.get("port", PORT)):       # never leave a second server on the port
        subprocess.run(["taskkill", "/PID", str(other), "/T", "/F"], capture_output=True)
    return True


def fit_report(log: str | Path) -> dict:
    """What --fit decided (layers / experts on the CPU), parsed from the server log."""
    out: dict = {}
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        low = line.lower()
        if "offloaded" in low and "layers to gpu" in low:
            out["offload"] = line.split(":", 1)[-1].strip()
        if "fit" in low and ("moe" in low or "n_cpu_moe" in low or "setting" in low):
            out.setdefault("fit", []).append(line.strip()[-160:])
        if "cuda0 model buffer size" in low or "cpu_mapped model buffer size" in low or "cpu model buffer size" in low:
            out.setdefault("buffers", []).append(line.strip()[-90:])
        if "n_ctx" in low and "=" in low and "n_ctx_train" not in low and "ctx" not in out:
            out["ctx"] = line.strip()[-60:]
    return out
