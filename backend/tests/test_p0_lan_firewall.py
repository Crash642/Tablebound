"""P0-LAN: a phone could not open the page of the installed app. Reproduced from a second network client: the
packaged executable had no inbound firewall rule on a Wi-Fi marked "Public" (default inbound Block), while the
LAN self-check — made from this computer, never filtered — said every address answers. The status must now
say that the firewall blocks other devices, and the GM gets a targeted, explicit way to allow this program."""

import socket

import httpx
import pytest

from app.main import create_app
from app.services.firewall import Firewall, evaluate
from tests.conftest import LoopbackClient

PROFILES_ON = [{"name": n, "enabled": "True", "inbound": "Block"} for n in ("Domain", "Private", "Public")]


@pytest.mark.parametrize("networks, rules, state", [
    # the owner's machine: Public Wi-Fi, no rule for the program -> phones time out
    (["Public"], [], "no_rule"),
    # Windows' first-run prompt ticks "Private" only: still blocked on a Public network
    (["Public"], [{"action": "Allow", "profile": "Private"}], "no_rule"),
    (["Private"], [{"action": "Allow", "profile": "Private"}], "allowed"),
    (["Public"], [{"action": "Allow", "profile": "Private, Public"}], "allowed"),
    (["Public", "Private"], [{"action": "Allow", "profile": "Any"}], "allowed"),
    # a Block rule (a dismissed prompt) wins over any Allow
    (["Private"], [{"action": "Allow", "profile": "Any"}, {"action": "Block", "profile": "Private"}], "blocked"),
    ([], [], "unknown"),
])
def test_firewall_decision(networks, rules, state):
    assert evaluate({"networks": networks, "profiles": PROFILES_ON, "rules": rules})["state"] == state


def test_firewall_off_or_allowing_by_default_is_not_a_block():
    off = [{"name": "Public", "enabled": "False", "inbound": "Block"}]
    assert evaluate({"networks": ["Public"], "profiles": off, "rules": []})["state"] == "off"
    allow = [{"name": "Private", "enabled": "True", "inbound": "Allow"}]
    assert evaluate({"networks": ["Private"], "profiles": allow, "rules": []})["state"] == "off"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_lan_status_says_the_firewall_blocks_phones_although_the_self_check_answers(data_dir, monkeypatch):
    import app.services.lan as lan_mod
    monkeypatch.setattr(lan_mod, "local_ipv4", lambda: ["127.0.0.1"])     # the self-check reaches this machine
    seen: list[str] = []

    def probe(prog: str):
        seen.append(prog)
        return {"networks": ["Public"], "profiles": PROFILES_ON, "rules": []}

    port = _free_port()
    with LoopbackClient(create_app(data_dir, lan_host="0.0.0.0", lan_port=port, firewall=Firewall(probe, prog="C:/x/Tablebound.exe"))) as c:
        off = c.get("/api/lan").json()
        assert off["firewall"] is None and seen == []           # nothing is probed while LAN is off
        on = c.post("/api/lan", json={"enabled": True}).json()
        assert on["checks"] and all(ch["ok"] for ch in on["checks"])          # "answers" from this computer...
        assert "firewall_blocked" in on["diagnostics"]                       # ...but phones are blocked
        assert "network_public" in on["diagnostics"]
        assert on["firewall"] == {"state": "no_rule", "network": "public"} and seen == ["C:/x/Tablebound.exe"]
        c.post("/api/lan", json={"enabled": False})


def test_allowed_program_has_no_firewall_diagnosis(data_dir, monkeypatch):
    import app.services.lan as lan_mod
    monkeypatch.setattr(lan_mod, "local_ipv4", lambda: ["127.0.0.1"])
    fw = Firewall(lambda p: {"networks": ["Private"], "profiles": PROFILES_ON, "rules": [{"action": "Allow", "profile": "Any"}]})
    with LoopbackClient(create_app(data_dir, lan_host="0.0.0.0", lan_port=_free_port(), firewall=fw)) as c:
        on = c.post("/api/lan", json={"enabled": True}).json()
        assert not {"firewall_blocked", "network_public"} & set(on["diagnostics"])
        c.post("/api/lan", json={"enabled": False})


def test_allow_action_is_gm_only_and_never_reachable_from_the_lan(data_dir, monkeypatch):
    calls: list[str] = []
    state = {"rules": []}
    fw = Firewall(lambda p: {"networks": ["Public"], "profiles": PROFILES_ON, "rules": state["rules"]})

    def fake_allow():
        calls.append("allow")
        state["rules"] = [{"action": "Allow", "profile": "Any"}]
        return "done"

    monkeypatch.setattr(fw, "allow", fake_allow)
    port = _free_port()
    with LoopbackClient(create_app(data_dir, lan_host="127.0.0.1", lan_port=port, firewall=fw)) as c:
        c.post("/api/lan", json={"enabled": True})
        lan = f"http://127.0.0.1:{port}"
        assert httpx.post(f"{lan}/api/lan/firewall").status_code == 401        # a phone can never trigger it
        assert calls == []
        r = c.post("/api/lan/firewall")
        assert r.status_code == 200 and r.json()["result"] == "done" and calls == ["allow"]
        c.post("/api/lan", json={"enabled": False})


def test_allow_rule_is_narrow():
    """The command the UAC prompt runs: our executable only, inbound TCP, local subnet; the firewall stays on."""
    import app.services.firewall as fwm
    captured = {}
    fw = Firewall(lambda p: None, prog=r"C:\Program Files\Tablebound\Tablebound.exe")
    orig = fwm._shell_runas
    try:
        fwm._shell_runas = lambda exe, params: captured.update(exe=exe, params=params) or "cancelled"
        if fwm.os.name != "nt":
            pytest.skip("Windows only")
        assert fw.allow() == "cancelled"
    finally:
        fwm._shell_runas = orig
    p = captured["params"]
    assert captured["exe"] == "cmd.exe"
    assert 'program="C:\\Program Files\\Tablebound\\Tablebound.exe"' in p
    assert "dir=in action=allow" in p and "protocol=TCP" in p and "remoteip=localsubnet" in p
    assert "set allprofiles state off" not in p and "localport=any" not in p
    assert p.count("delete rule") == 1 and 'dir=in program="' in p                 # only OUR program's rules



def test_c_srv_08_the_rule_names_the_process_that_listens(monkeypatch, tmp_path):
    """C-SRV-08: from a venv the rule names the base interpreter (the venv's python.exe only launches it); the frozen
    app and a plain interpreter name themselves."""
    import sys

    from app.services import firewall

    base, venv = tmp_path / "base" / "python.exe", tmp_path / "venv" / "Scripts" / "python.exe"
    for f in (base, venv):
        f.parent.mkdir(parents=True)
        f.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(venv))
    monkeypatch.setattr(sys, "_base_executable", str(base), raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "base"))
    assert firewall.program() == str(base)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert firewall.program() == str(venv)                  # the frozen app: itself
    monkeypatch.delattr(sys, "frozen")
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "venv"))
    assert firewall.program() == str(venv)                  # not a venv: itself
