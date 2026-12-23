"""0.3.2 §5: the shipped-content inventory (tools/content/inventory.py) — every shipped media file is reached by a
campaign (maps name their backgrounds, voices are bound to a current text by sha256), and the archive of unused files
restores byte-exact (manifest + sha256 + trial restore) before anything would be removed."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tool():
    spec = importlib.util.spec_from_file_location("inventory", ROOT / "tools" / "content" / "inventory.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_shipped_content_has_no_unreached_media_and_every_campaign_is_traced():
    rep = _tool().inventory()
    assert set(rep["campaigns"]) == {"witches_spoon", "shadow_kingdom"}
    assert rep["candidates"] == []
    for cid in rep["campaigns"]:
        c, m = rep["campaigns"][cid], rep["media"][cid]
        assert c["own_definitions_unreached"] == [] and c["maps_unused"] == []
        assert m["maps"] == c["maps"]                      # every map has its background in use
        assert m["voice_current"] > 0


def test_media_kept_for_saves_of_the_previous_edition_is_named_and_not_used_by_the_current_one():
    """0.3.3: the second edition of the Spoon does without 118 files of the first. They stay for the parties that go on
    with it, by name: nothing else may lie in the pack unused, and nothing the current edition needs may hide here."""
    inv = _tool()
    story = inv.load_all()["campaigns"]["witches_spoon"]
    media = story["dir"] / "media"
    kept = inv.previous_media(media)
    refs = set(inv.strings([story["campaign"], story["maps"], story["defs"]]))
    listed = {a["id"] for a in inv.read(media / "asset_manifest.json")["assets"]}
    assert len(kept) == 118 and kept <= listed and not kept & refs
    assert inv.inventory()["media"]["witches_spoon"]["previous"] == 118


def test_spoon_board_sprites_have_a_reference():
    inv = _tool()
    story = inv.load_all()["campaigns"]["witches_spoon"]
    refs = set(inv.strings([story["campaign"], story["maps"], story["defs"]]))
    assets = inv.read(story["dir"] / "media" / "asset_manifest.json")["assets"]
    kept = inv.previous_media(story["dir"] / "media")
    assert not [a["id"] for a in assets if a["kind"] == "sprite" and a["id"] not in refs | kept]


def test_archive_and_trial_restore_are_byte_exact(tmp_path, monkeypatch):
    inv = _tool()
    fake_root = tmp_path / "repo"
    f = fake_root / "backend" / "content" / "campaigns" / "x" / "media" / "old.voice.ogg"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"OggS old voice bytes")
    monkeypatch.setattr(inv, "ROOT", fake_root)
    rel = f.relative_to(fake_root).as_posix()
    rep = {"candidates": [{"path": rel, "bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "reason": "test", "campaign": "x"}]}
    z = inv.make_archive(rep, tmp_path / "out")
    manifest = json.loads((tmp_path / "out" / "archive_manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"][0]["path"] == rel
    into = tmp_path / "restored"
    assert inv.restore(z, into) == []
    assert (into / rel).read_bytes() == f.read_bytes()
    # a tampered archive is caught by the hash check
    bad = tmp_path / "bad.zip"
    import zipfile
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(bad, "w") as dst:
        dst.writestr("archive_manifest.json", src.read("archive_manifest.json"))
        dst.writestr(rel, b"changed")
    assert inv.restore(bad, tmp_path / "r2") == [f"hash mismatch {rel}"]
