"""B5.4: the command that puts the sound in, on a computer where a virus scanner still holds what has just been written."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

from app.game import soundpack

TOOL = Path(__file__).resolve().parents[3] / "tools" / "scene" / "witches_audio.py"


@pytest.fixture
def tool(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("witches_audio_tool", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "STEP", .01)
    monkeypatch.setattr(m, "FLOOR", 0)

    def look(src, accepted):
        b = src.name.encode() * 40
        s = hashlib.sha256(b).hexdigest()
        return {"schema": soundpack.SCHEMA, "id": src.name, "campaign": "c", "files": {s[:12]: {"sha": s, "bytes": len(b), "from": "x"}}, "accepted": None}
    monkeypatch.setattr(m, "look", look)
    m.root = tmp_path / "sound"
    return m


class Src:
    zip = None

    def __init__(self, name):
        self.name = name

    def read(self, _):
        return self.name.encode() * 40


def held(monkeypatch, times, what):
    """``what`` is refused by the system so many times, as while another program reads the files."""
    left = [times]
    for owner, name in ((Path, "rename"), (os, "replace")):
        real = getattr(owner, name)

        def fake(a, b, *more, _real=real):
            if what in str(b) and left[0]:
                left[0] -= 1
                raise PermissionError(13, "Отказано в доступе", str(a))
            return _real(a, b, *more)
        monkeypatch.setattr(owner, name, fake)
    return left


def test_a_folder_that_is_held_for_a_moment_is_put_in_all_the_same(tool, monkeypatch):
    left = held(monkeypatch, 5, "a22-one")
    assert tool.install(Src("a22-one"), tool.root, None) == "a22-one"
    assert left == [0]
    assert [p.name for p in (tool.root / "packs").iterdir()] == ["a22-one"]
    assert soundpack.pointer(tool.root)["pack"] == "a22-one"


@pytest.mark.parametrize("what", ["a22-two", "active.json"])
def test_one_that_is_never_let_go_is_a_refusal_and_the_old_version_stays(tool, monkeypatch, what):
    tool.install(Src("a22-one"), tool.root, None)
    was = (tool.root / "active.json").read_bytes()
    monkeypatch.setattr(tool, "PATIENCE", .05)
    held(monkeypatch, 10**6, what)
    with pytest.raises(tool.Refused, match="держит другая программа"):
        tool.install(Src("a22-two"), tool.root, None)
    assert (tool.root / "active.json").read_bytes() == was
    assert json.loads(was)["pack"] == "a22-one"
    assert not [p for p in tool.root.rglob("*") if p.name.startswith(".") or f".{os.getpid()}" in p.name]
    assert soundpack.problems(tool.root / "packs" / "a22-one") == []


def test_an_archive_cut_in_half_is_told_in_words(tool, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"PK\x03\x04 and nothing more")
    with pytest.raises(tool.Refused, match="архив не читается целиком"):
        tool.Source(bad)
