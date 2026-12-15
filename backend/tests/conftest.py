import uuid

import pytest
from fastapi.testclient import TestClient

from app.domain.dice import seeded_rng
from app.main import create_app
from app.services.lan import mark_lan


class LoopbackClient(TestClient):
    """Talks to the app as a browser on this machine does (Host 127.0.0.1). Starlette's
    TestClient ignores base_url for WebSockets (Host: testserver), hence the override."""

    def __init__(self, app, **kw):
        super().__init__(app, base_url="http://127.0.0.1", **kw)

    def websocket_connect(self, url, *args, **kw):
        if url.startswith("/"):
            url = "ws://127.0.0.1" + url
        return super().websocket_connect(url, *args, **kw)


def cmd(type_, payload=None, **kw):
    return {"command_id": uuid.uuid4().hex, "type": type_, "payload": payload or {}, **kw}


class Api:
    """Thin helper over a TestClient bound to the active campaign."""

    def __init__(self, client: TestClient):
        self.c = client
        self.sid = client.get("/api/active").json()["session_id"]
        self.base = f"/api/sessions/{self.sid}"

    def post(self, type_, payload=None, **kw):
        r = self.c.post(f"{self.base}/commands", json=cmd(type_, payload, **kw))
        assert r.status_code == 200, r.text
        return r.json()

    def ok(self, type_, payload=None, **kw):
        r = self.post(type_, payload, **kw)
        assert r["status"] == "committed", r
        return r

    def state(self):
        return self.c.get(f"{self.base}/state").json()

    def public(self):
        return self.c.get(f"{self.base}/public-state").json()

    def scene_by_name(self, prefix):
        return next(s for s in self.state()["scenes"].values() if s["name"].startswith(prefix))


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path


@pytest.fixture
def app(data_dir):
    return create_app(data_dir, rng=seeded_rng(42))


@pytest.fixture
def client(app):
    with LoopbackClient(app) as c:
        yield c


@pytest.fixture
def api(client):
    return Api(client)


@pytest.fixture
def lan_client(app, client):
    """Requests as if they arrived on the LAN listener (same app, marked scope)."""
    with TestClient(mark_lan(app)) as c:
        yield c


@pytest.fixture
def paired(api, lan_client):
    """A paired remote device: (headers, device_id). Pairing codes are created without
    starting a real LAN socket by calling the auth service directly."""
    code, _ = api.c.app.state.auth.create_pairing("remote")
    r = lan_client.post("/api/remote/pair", json={"code": code, "name": "Телефон теста"})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["device_id"], body["token"]


@pytest.fixture(scope="session")
def night_packs_template(tmp_path_factory):
    """Night slice: both procedural demo packs imported ONCE through the real importer; tests copy
    the resulting data dir (decoding every image again per test would only cost time)."""
    from app.library import importer
    from app.library.fixtures import build_pack

    base = tmp_path_factory.mktemp("lib_template")
    app = create_app(base / "data")
    with LoopbackClient(app):
        for w in ("fantasy", "scifi"):
            importer.import_pack(app.state.library, build_pack(base / "src", w))
    return base / "data"


@pytest.fixture
def night_app(data_dir, night_packs_template):
    """A fresh app on a copy of the template data dir (packs installed, demo campaign active)."""
    import shutil
    shutil.copytree(night_packs_template, data_dir, dirs_exist_ok=True)
    return create_app(data_dir, rng=seeded_rng(7))


@pytest.fixture
def lan_client_for():
    """(LAN-marked client, paired remote headers) for any app instance."""
    opened = []

    def make(app):
        lan = TestClient(mark_lan(app))
        lan.__enter__()
        opened.append(lan)
        code, _ = app.state.auth.create_pairing("remote")
        tok = lan.post("/api/remote/pair", json={"code": code, "name": "Телефон"}).json()["token"]
        return lan, {"Authorization": f"Bearer {tok}"}
    yield make
    for x in opened:
        x.__exit__(None, None, None)
