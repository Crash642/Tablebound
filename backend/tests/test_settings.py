"""Global settings on the format-2 store (ported from the G0 tests): strict writes, forgiving reads,
schema upgrades, persistence across restarts, reset never touches game data; no save settings any more."""

from conftest import LoopbackClient

from app.main import create_app


def test_settings_validate_persist_and_reset_without_touching_game_data(data_dir):
    with LoopbackClient(create_app(data_dir)) as c:
        s = c.get("/api/settings").json()
        assert s["schema"] == 1 and s["language"] == "ru" and "saves" not in s  # no autosave settings (§6.4)
        s["language"], s["audio"]["music"] = "en", 0.25
        assert c.put("/api/settings", json=s).json()["language"] == "en"
        bad = dict(s, ui_scale=9)
        r = c.put("/api/settings", json=bad)
        assert r.status_code == 422 and r.json()["error"] == {
            "code": "invalid_settings", "message": "Неверное значение настройки ui_scale", "params": {"field": "ui_scale"}}
        assert c.put("/api/settings", json=dict(s, unknown=1)).status_code == 422
        assert c.put("/api/settings", json=dict(s, schema=99)).status_code == 422
        assert c.put("/api/settings", json=dict(s, hardware=dict(s["hardware"], default_profile_id="ghost"))
                     ).status_code == 422
        r = c.post("/api/v2/library/definitions", json={"definition": {"id": "item.cup", "kind": "item", "name": "Кубок"}})
        assert r.status_code == 201, r.text
    with LoopbackClient(create_app(data_dir)) as c:
        assert c.get("/api/settings").json()["audio"]["music"] == 0.25  # survives a restart
        assert c.post("/api/settings/reset").json()["language"] == "ru"
        assert c.get("/api/v2/library/definitions/item.cup").status_code == 200  # game data untouched


def test_settings_schema_upgrade_runs_on_read(monkeypatch):
    from app.services import settings as st

    assert st.parse('{"schema": 1, "saves": {"autosave_every_min": 5}, "language": "en"}').language == "en"
    monkeypatch.setattr(st, "SCHEMA", 2)

    def v2(d):  # an imagined v2 that renamed "lang" to "language"
        lang = d.pop("lang", "")
        return {**d, "language": "en" if lang == "english" else "ru"}

    monkeypatch.setitem(st.UPGRADES, 2, v2)
    assert st.upgrade({"schema": 1, "lang": "english"}) == {"schema": 2, "language": "en"}
    assert st.parse("{broken").language == "ru"  # an unreadable document never blocks the app


def test_settings_over_lan_refused(lan_client):
    assert lan_client.get("/api/settings").status_code in (401, 403)


def test_gameplay_display_settings_are_shared_and_reach_the_play_views(data_dir):
    """D19/D22: the move highlight and projector correction are this computer's saved settings (not a hero's or a
    session's); every play view carries them so phones follow the same rule."""
    from app.api.play import service_for
    from app.play.hub import _display

    with LoopbackClient(create_app(data_dir)) as c:
        s = c.get("/api/settings").json()
        assert s["gameplay"] == {"show_moves": True, "projector_correction": False}
        s["gameplay"] = {"show_moves": False, "projector_correction": True}
        assert c.put("/api/settings", json=s).status_code == 200
        assert _display(service_for(data_dir).plays) == {"show_moves": False, "projector_correction": True}
        assert c.put("/api/settings", json=dict(s, gameplay={"show_moves": "maybe"})).status_code == 422
