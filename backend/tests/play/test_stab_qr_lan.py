"""P7: a phone could not read the invitation QR. Two independent checks:
1) the QR itself — the drawn SVG is exactly the QR symbol of the invitation URL, black on white, with the full
   4-module white quiet zone, whole-pixel modules and a viewBox (the large view stretches it without cropping);
   decoded with OpenCV when it is installed (the real rendered-UI decode is a separate browser check);
2) the address inside it — Wi-Fi/Ethernet first, VPN and virtual adapters last (the root cause: the QR carried
   the VPN address), every address offered with its own QR, the page for typing the code by hand, and the LAN
   status says whether another device actually reached the computer."""

import re
import socket

import pytest
import segno

import app.services.lan as lan_mod
from app.api.play import service_for
from app.main import create_app
from app.services.lan import LanServer, classify_adapter, qr_svg
from tests.play.conftest import LoopbackClient, P, publish

URL = "http://192.168.1.189:8061/play/join#pair=ABCD2345"


def _grid(svg: str) -> list[list[int]]:
    """Rasterise segno's path (M/m moves, h runs on half-module rows) back into a module grid."""
    side = int(re.search(r'width="(\d+)"', svg).group(1)) // 8
    grid = [[0] * side for _ in range(side)]
    d = re.search(r'stroke="#000" d="([^"]+)"', svg).group(1)
    x = y = 0.0
    for cmd, a, b in re.findall(r"([Mmh])(-?[\d.]+)(?:\s(-?[\d.]+))?", d):
        if cmd == "M":
            x, y = float(a), float(b)
        elif cmd == "m":
            x, y = x + float(a), y + float(b)
        else:
            for i in range(int(float(a))):
                grid[int(y)][int(x) + i] = 1
            x += float(a)
    return grid


def test_svg_is_exactly_the_qr_with_quiet_zone_and_viewbox():
    svg = qr_svg(URL)
    qr = segno.make(URL, error="m")
    side = qr.symbol_size(scale=1, border=4)[0]
    assert f'viewBox="0 0 {side * 8} {side * 8}"' in svg and f'width="{side * 8}"' in svg
    assert 'shape-rendering="crispEdges"' in svg and 'fill="#fff"' in svg and 'stroke="#000"' in svg
    expected = [[int(bool(v)) for v in row] for row in qr.matrix_iter(scale=1, border=4)]
    grid = _grid(svg)
    assert grid == expected
    for r in range(4):  # the quiet zone stays white on every side
        assert not any(grid[r]) and not any(grid[-1 - r]) and not any(row[r] for row in grid) and not any(row[-1 - r] for row in grid)


def test_qr_decodes_back_to_the_url():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    grid = np.array(_grid(qr_svg(URL)), dtype=np.uint8)
    img = np.kron(1 - grid, np.ones((8, 8), dtype=np.uint8)) * 255
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    assert text == URL


@pytest.mark.parametrize(("name", "desc", "if_type", "kind"), [
    ("Беспроводная сеть", "Intel(R) Wi-Fi 6 AX201", 71, "wifi"),
    ("Ethernet", "Realtek PCIe GbE Family Controller", 6, "ethernet"),
    ("OpenVPN Data Channel Offload", "OpenVPN Data Channel Offload", 53, "vpn"),
    ("Подключение", "WireGuard Tunnel", 6, "vpn"),
    ("vEthernet (WSL)", "Hyper-V Virtual Ethernet Adapter", 6, "virtual"),
    ("VirtualBox Host-Only Network", "VirtualBox Host-Only Ethernet Adapter", 6, "virtual"),
    ("PPP", "WAN Miniport", 23, "vpn"),
])
def test_adapter_kinds(name, desc, if_type, kind):
    assert classify_adapter(name, desc, if_type) == kind


def test_wifi_comes_before_vpn_and_virtual(monkeypatch):
    monkeypatch.setattr(lan_mod, "_windows_adapters", lambda: [
        {"address": "10.22.12.4", "name": "OpenVPN", "kind": "vpn", "gateway": False},
        {"address": "172.20.0.1", "name": "vEthernet (WSL)", "kind": "virtual", "gateway": False},
        {"address": "169.254.3.3", "name": "Ethernet 2", "kind": "ethernet", "gateway": False},
        {"address": "192.168.1.189", "name": "Wi-Fi", "kind": "wifi", "gateway": True},
        {"address": "127.0.0.1", "name": "Loopback", "kind": "virtual", "gateway": False},
    ])
    assert lan_mod.local_ipv4() == ["192.168.1.189", "10.22.12.4", "172.20.0.1"]
    st = LanServer(app=None, host="0.0.0.0", port=8061).status()
    assert st["addresses"][0] == "192.168.1.189"
    rec = [i for i in st["interfaces"] if i["recommended"]]
    assert [i["address"] for i in rec] == ["192.168.1.189"]


def test_last_contact_only_from_another_device(monkeypatch):
    monkeypatch.setattr(lan_mod, "local_ipv4", lambda: ["192.168.1.189"])
    srv = LanServer(app=None, host="0.0.0.0", port=8061)
    srv._seen({"client": ("192.168.1.189", 5000), "headers": [(b"host", b"192.168.1.189:8061")]})
    assert srv.last_contact is None                       # this computer itself proves nothing
    srv._seen({"client": ("192.168.1.42", 5000), "headers": [(b"host", b"192.168.1.189:8061")]})
    assert srv.last_contact["from"] == "192.168.1.42" and srv.last_contact["via"] == "192.168.1.189"
    assert set(srv.last_contact) == {"from", "via", "at"}  # never a path or a token


def test_invite_offers_every_address_its_qr_and_manual_entry(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with LoopbackClient(create_app(tmp_path / "data", lan_host="127.0.0.1", lan_port=port)) as pc:
        publish(service_for(tmp_path / "data"))
        pid = pc.post(f"{P}/lobbies", json={"campaign_id": "camp.test", "version": 1, "mode": "no_gm"}).json()["playthrough_id"]
        off = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()
        assert off["alternatives"] == [] and off["manual_url"] is None
        assert pc.post("/api/lan", json={"enabled": True}).json()["enabled"] is True
        inv = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()
        base = f"http://127.0.0.1:{port}"
        alt = inv["alternatives"][0]
        assert alt["url"] == inv["urls"][0] == f"{base}/play/join#pair={inv['code']}"
        assert alt["address"] == "127.0.0.1" and alt["manual_url"] == inv["manual_url"] == f"{base}/phone"
        assert alt["qr_svg"] == inv["qr_svg"] and _grid(alt["qr_svg"]) == [
            [int(bool(v)) for v in row] for row in segno.make(alt["url"], error="m").matrix_iter(scale=1, border=4)]
        # the manual page is served by the LAN listener (code typed by hand there)
        import httpx
        assert httpx.get(inv["manual_url"], timeout=10).status_code == 200
