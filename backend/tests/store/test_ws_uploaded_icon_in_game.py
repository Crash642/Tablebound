"""0.3.2 §5 complaint «медиа прикреплено, но не видно»: the Workshop attaches an image uploaded from a local file
(POST /api/assets, a sha256 id in the `assets` table), but the game's role view named only icons of the imported media
pack and dropped every other id — so the uploaded icon never reached the game. The view now keeps an uploaded image
the store really has (row + file on disk) and still drops ids it does not have (no request for a missing file)."""
from __future__ import annotations

import hashlib

from app.storage.db import AssetRow


def _upload(store, data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    adir = store.data_dir / "assets"
    adir.mkdir(parents=True, exist_ok=True)
    (adir / f"{sha}.png").write_bytes(data)
    with store.sm() as db:
        db.add(AssetRow(id=sha, filename="icon.png", mime="image/png", width=4, height=4, size_bytes=len(data),
                        rel_path=f"{sha}.png", created_at="2026-12-20T00:00:00Z"))
        db.commit()
    return sha


def test_an_uploaded_workshop_icon_reaches_the_game_view(store):
    from app.store.playthroughs import Audience, Playthroughs

    up = _upload(store, b"\x89PNG fake icon bytes")
    gone = hashlib.sha256(b"never uploaded").hexdigest()
    no_file = _upload(store, b"file deleted later")
    (store.data_dir / "assets" / f"{no_file}.png").unlink()

    def fake_viewer(state, version, aud):
        return {"names": {"a": {"name": "A", "icon": up}, "b": {"name": "B", "icon": gone},
                          "c": {"name": "C", "icon": no_file}, "d": {"name": "D", "icon": "icon.item.not_in_pack"}}}

    names = Playthroughs(store, viewer=fake_viewer).role_view({}, {}, Audience("public"))["names"]
    assert names["a"]["icon"] == up            # attached and uploaded: the game shows it
    assert names["b"]["icon"] is None          # an id the store never had: the client draws its own icon
    assert names["c"]["icon"] is None          # the row is there but the file is gone: no broken request
    assert names["d"]["icon"] is None          # a pack id without the pack: unchanged behaviour
