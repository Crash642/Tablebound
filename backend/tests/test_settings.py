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
        assert s["gameplay"] == {"show_moves": True, "projector_correction": False, "grid_contrast": 75, "figure_highlight_s": 10,
                                 "event_hide_grid": False, "projector_text": True, "dice_look": "bone"}
        s["gameplay"] = {"show_moves": False, "projector_correction": True, "grid_contrast": 40, "figure_highlight_s": 5, "projector_text": False,
                         "dice_look": "wood"}
        assert c.put("/api/settings", json=s).status_code == 200
        assert _display(service_for(data_dir).plays) == {
            "show_moves": False, "projector_correction": True, "grid_contrast": 40, "figure_highlight_s": 5,
            "event_hide_grid": False, "projector_text": False, "dice_look": "wood", "language": "ru"}        # C-FTS-17: phones follow the computer's language
        assert c.put("/api/settings", json=dict(s, gameplay={"show_moves": "maybe"})).status_code == 422
        assert c.put("/api/settings", json=dict(s, gameplay={"dice_look": "glass"})).status_code == 422


def test_d2_grid_contrast_and_highlight_time_bounds_defaults_and_old_documents(data_dir):
    """D1/D2 settings: grid contrast 10–100 % (default 75, the grid can never be switched off), the physical-figure
    highlight 3/5/10/15/30 s (default 10), a voice volume beside music/effects. A document stored by an older
    build (without these fields) reads with the defaults and keeps every value it had: no migration step."""
    from app.services import settings as st

    old = '{"schema": 1, "language": "en", "audio": {"master": 0.5, "music": 0.3, "ambience": 0.6, "sfx": 0.8, "muted": false},' \
          ' "gameplay": {"show_moves": false, "projector_correction": false}}'
    s = st.parse(old)
    assert (s.language, s.audio.music, s.gameplay.show_moves) == ("en", 0.3, False)
    assert (s.gameplay.grid_contrast, s.gameplay.figure_highlight_s, s.gameplay.projector_text, s.audio.voice) == (75, 10, True, 0.8)
    with LoopbackClient(create_app(data_dir)) as c:
        base = c.get("/api/settings").json()
        for bad in ({"grid_contrast": 0}, {"grid_contrast": 9}, {"grid_contrast": 101}, {"figure_highlight_s": 4},
                    {"figure_highlight_s": 0}, {"figure_highlight_s": 60}):
            r = c.put("/api/settings", json=dict(base, gameplay=dict(base["gameplay"], **bad)))
            assert r.status_code == 422, bad
        assert c.put("/api/settings", json=dict(base, audio=dict(base["audio"], voice=1.5))).status_code == 422
        for ok in (10, 100):
            assert c.put("/api/settings", json=dict(base, gameplay=dict(base["gameplay"], grid_contrast=ok))).status_code == 200
        r = c.put("/api/settings", json=dict(base, gameplay=dict(base["gameplay"], grid_contrast=30, figure_highlight_s=15),
                                             audio=dict(base["audio"], voice=0.4)))
        assert r.status_code == 200, r.text
    with LoopbackClient(create_app(data_dir)) as c:   # persists across a restart
        s2 = c.get("/api/settings").json()
        assert (s2["gameplay"]["grid_contrast"], s2["gameplay"]["figure_highlight_s"], s2["audio"]["voice"]) == (30, 15, 0.4)
