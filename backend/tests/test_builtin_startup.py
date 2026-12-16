"""A clean data folder starts with the built-in campaigns published (app.store.db -> builtin_campaigns),
and a broken built-in folder never blocks startup."""

from conftest import LoopbackClient

from app.main import create_app


def test_clean_data_folder_lists_black_tower(tmp_path):
    with LoopbackClient(create_app(tmp_path / "data")) as c:
        r = c.get("/api/v2/catalog")
        assert r.status_code == 200, r.text
        blob = r.text
        assert "black_tower" in blob, blob[:500]
    with LoopbackClient(create_app(tmp_path / "data")) as c:  # second start: nothing installed twice
        assert c.get("/api/v2/catalog").text.count('"black_tower"') == blob.count('"black_tower"')


def test_failing_builtin_install_is_logged_not_fatal(tmp_path, monkeypatch, caplog):
    import app.game.builtin_campaigns as bc

    def boom(*a, **kw):
        raise RuntimeError("broken built-in folder")

    monkeypatch.setattr(bc, "install_builtin", boom)
    app = create_app(tmp_path / "data")
    with LoopbackClient(app) as c:
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/v2/catalog").status_code == 200
    assert app.state.store.builtin_report == {"error": "RuntimeError"}
    assert "built-in campaigns not installed" in caplog.text
