"""P0-LAN: does Windows Defender Firewall let a phone reach THIS program, and a targeted way to allow it.

Root cause of the owner's failed phone connection (reproduced from a second network client): the packaged
`Tablebound.exe` had no inbound rule, the Wi-Fi was a *Public* network whose default inbound action is Block,
and the LAN self-check connects from this computer to its own address — traffic the firewall never filters —
so the app said "answers" while every phone timed out.

`probe()` reads (never changes) the active network categories, the firewall profiles and the enabled inbound
rules bound to our own executable. `allow()` adds ONE rule after an explicit click and the Windows UAC prompt:
inbound, TCP, our executable only, remote addresses limited to the local subnet. It never turns the firewall
off, never opens a port for other programs and never accepts traffic from outside the local network.
Off Windows (or when the probe cannot run) the state is "unknown" and the UI keeps the manual hint.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from typing import Callable

RULE_NAME = "Tablebound LAN (phones, local subnet)"
_CACHE_S = 20.0
_PS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
$p = $env:TB_FW_PROGRAM
$net = @(Get-NetConnectionProfile | ForEach-Object { [string]$_.NetworkCategory })
$prof = @(Get-NetFirewallProfile | ForEach-Object { @{ name = [string]$_.Name; enabled = [string]$_.Enabled; inbound = [string]$_.DefaultInboundAction } })
$rules = @(Get-NetFirewallApplicationFilter -Program $p | Get-NetFirewallRule | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' } | ForEach-Object { @{ action = [string]$_.Action; profile = [string]$_.Profile } })
@{ networks = $net; profiles = $prof; rules = $rules } | ConvertTo-Json -Depth 4 -Compress
"""

# NetworkCategory -> firewall profile name
_CATEGORY = {"public": "Public", "private": "Private", "domainauthenticated": "Domain"}


def program() -> str:
    """The executable the firewall sees for our listener (the frozen app, or python.exe from the repo).

    C-SRV-08: in a venv on Windows ``.venv\\Scripts\\python.exe`` is only a launcher — the socket is opened by the base
    interpreter it starts, so the rule (and the probe) must name that one. A rule on it allows the base Python as a
    whole: a developer run only; the installed app is the frozen Tablebound.exe."""
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    base = getattr(sys, "_base_executable", None)
    if sys.prefix != sys.base_prefix and base and os.path.exists(base):
        return os.path.abspath(base)
    return os.path.abspath(sys.executable)


def evaluate(raw: dict) -> dict:
    """Pure decision from the probe data (unit-tested): state, the network kind to explain, and why.

    state: allowed  — an enabled Allow rule covers every active profile and no Block rule does
           blocked  — a Block rule for our program covers an active profile (Block always wins)
           no_rule  — the firewall is on with default Block for an active profile and nothing allows us
           off      — the firewall is off (or allows inbound by default) for every active profile
           unknown  — no data (not Windows, the probe failed, no active network)"""
    nets = [str(n).lower() for n in raw.get("networks") or []]
    active = sorted({_CATEGORY.get(n, "Public") for n in nets})
    if not active:
        return {"state": "unknown", "network": None}
    profiles = {str(p.get("name")): p for p in raw.get("profiles") or []}
    network = "public" if "Public" in active else ("private" if "Private" in active else "domain")

    def covers(rule_profile: str, name: str) -> bool:
        rp = rule_profile.replace(" ", "").lower()
        return rp in ("any", "") or name.lower() in rp.split(",")

    guarded = [n for n in active
               if str(profiles.get(n, {}).get("enabled", "True")).lower() == "true"
               and str(profiles.get(n, {}).get("inbound", "Block")).lower() in ("block", "notconfigured")]
    rules = raw.get("rules") or []
    if any(str(r.get("action")).lower() == "block" and any(covers(str(r.get("profile", "")), n) for n in active) for r in rules):
        return {"state": "blocked", "network": network}
    if not guarded:
        return {"state": "off", "network": network}
    if all(any(str(r.get("action")).lower() == "allow" and covers(str(r.get("profile", "")), n) for r in rules) for n in guarded):
        return {"state": "allowed", "network": network}
    return {"state": "no_rule", "network": network}


def _run_probe(prog: str) -> dict | None:
    if os.name != "nt" or os.environ.get("TABLETOP_FIREWALL_PROBE", "on") == "off":
        return None
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                           capture_output=True, timeout=15, env=dict(os.environ, TB_FW_PROGRAM=prog),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not r.stdout.strip():
            return None
        return json.loads(r.stdout.decode("utf-8", errors="replace"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


class Firewall:
    """Cached probe (about a second of PowerShell) + the explicit allow action; thread-safe."""

    def __init__(self, runner: Callable[[str], dict | None] = _run_probe, prog: str | None = None):
        self._runner, self.program = runner, prog or program()
        self._lock = threading.Lock()
        self._at = 0.0
        self._value: dict = {"state": "unknown", "network": None}

    def status(self, fresh: bool = False) -> dict:
        with self._lock:
            if fresh or time.monotonic() - self._at > _CACHE_S:
                raw = self._runner(self.program)
                self._value = evaluate(raw) if raw is not None else {"state": "unknown", "network": None}
                self._at = time.monotonic()
            return dict(self._value)

    def allow(self) -> str:
        """Ask Windows (UAC) to replace our program's inbound rules by one local-subnet TCP allow rule.
        Returns done | cancelled | failed | unsupported. Blocking: call it in a worker thread."""
        if os.name != "nt":
            return "unsupported"
        prog = self.program
        # 1) drop OUR program's inbound rules (a Block left by a dismissed Windows prompt would win over any Allow)
        # 2) one Allow rule: this executable, TCP, local subnet, every profile (a home Wi-Fi is often "Public")
        cmd = (f'netsh advfirewall firewall delete rule name=all dir=in program="{prog}" & '
               f'netsh advfirewall firewall add rule name="{RULE_NAME}" dir=in action=allow program="{prog}" '
               f'protocol=TCP remoteip=localsubnet profile=any enable=yes')
        code = _shell_runas("cmd.exe", f'/c {cmd}')
        with self._lock:
            self._at = 0.0                       # re-read on the next status
        if code == "cancelled":
            return "cancelled"
        st = self.status(fresh=True)
        return "done" if st["state"] in ("allowed", "off") else ("failed" if code != "done" else "done")


def _shell_runas(exe: str, params: str) -> str:
    """ShellExecuteEx with the "runas" verb (the UAC prompt), waits for the elevated process to finish."""
    import ctypes
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040 | 0x00000400      # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", exe, params, 0
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return "cancelled" if ctypes.GetLastError() == 1223 else "failed"     # ERROR_CANCELLED: UAC refused
    if sei.hProcess:
        ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 60_000)
        rc = wintypes.DWORD()
        ctypes.windll.kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(rc))
        ctypes.windll.kernel32.CloseHandle(sei.hProcess)
        return "done" if rc.value == 0 else "failed"
    return "done"
