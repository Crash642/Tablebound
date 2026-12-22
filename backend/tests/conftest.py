import shutil
import uuid

import pytest
from fastapi.testclient import TestClient

from pathlib import Path

from app.game import builtin_campaigns
from app.main import create_app

# the regression campaigns are test fixtures, never shipped: the suite installs them next to the product ones
builtin_campaigns.EXTRA_DIRS[:] = [Path(__file__).resolve().parent / "fixtures" / "campaigns"]
builtin_campaigns.EXTRA_CORE_DIRS[:] = [Path(__file__).resolve().parent / "fixtures" / "library" / "core"]
from app.services.lan import mark_lan


def _memoised_publication_checks() -> None:
    """Every app a test starts publishes the same shipped campaigns, and the reachability search of one large story takes
    many seconds. The check is a pure function: within this process an identical input (campaign, maps, whole
    catalogue, ruleset, options — compared by hash of their full content) returns the issues it already gave."""
    import hashlib

    from app.game import publish

    real, seen = publish.validate_campaign, {}

    def validate(campaign, maps, catalog, ruleset=None, **kw):
        h = hashlib.sha256(campaign.model_dump_json().encode())
        for k in sorted(maps):
            h.update(k.encode() + maps[k].model_dump_json().encode())
        for k in sorted(catalog.defs):
            h.update(catalog.defs[k].model_dump_json().encode())
        h.update((ruleset.model_dump_json() if ruleset is not None else "-").encode() + repr(sorted(kw.items())).encode())
        key = h.hexdigest()
        if key not in seen:
            seen[key] = real(campaign, maps, catalog, ruleset, **kw)
        return [i.model_copy() for i in seen[key]]

    publish.validate_campaign = validate


_memoised_publication_checks()


@pytest.fixture(scope="session")
def installed(tmp_path_factory):
    """A data folder right after the first start (core library, built-in campaigns, their media), made once per run.
    A test that needs an ordinary installed app starts on its own copy; the first start itself, an upgrade and an
    empty folder have their own tests, which build theirs."""
    from app.store.db import open_store

    d = tmp_path_factory.mktemp("installed") / "data"
    open_store(d, builtin=True).close()
    return d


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
    """Thin helper over a TestClient bound to the projection table session."""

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


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path


@pytest.fixture
def app(data_dir, installed):
    shutil.copytree(installed, data_dir, dirs_exist_ok=True)
    return create_app(data_dir)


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


