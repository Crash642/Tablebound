"""B5.3 (A1-VOICE-02): a recording is heard only for its own line — the name of the line, its words, who says them, the
language and the right to be said aloud are compared one by one. In doubt the text stays and nobody else's voice is heard."""
from __future__ import annotations

import hashlib
import io
import json
import math
import struct
import wave

import pytest

from app.game import builtin_campaigns, stage, voices
from app.game.views import hero_view, public_view
from game.spoon_party import CID
from game.test_stage_bindings import bound, drive, edition, home, lines_of, staged, told, version  # noqa: F401

FED = "d:sp.dlg.c1.fed#many"                    # the edition itself was published with a recording of it


def tone(seconds=0.5, rate=16000, hz=440.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(math.tau * hz * i / rate))) for i in range(int(seconds * rate))))
    return out.getvalue()


@pytest.fixture
def trial(tmp_path, monkeypatch):
    """A trial package of recordings made in the test."""
    at = tmp_path / "trial"
    at.mkdir()

    def write(rows, sounds=None, **head):
        for name, data in (sounds or {}).items():
            (at / name).write_bytes(data)
        doc = {"schema": voices.PREVIEW_SCHEMA, "campaign": CID, "lines": rows} | head
        (at / "voice_preview.json").write_text(json.dumps(doc), encoding="utf-8")
        monkeypatch.setenv(voices.ENV_PREVIEW, str(at))
        stage._packs.clear()
        return stage.pack(CID)

    yield write
    stage._packs.clear()


def row(x, data, **other):
    return {"id": x.ref, "audio": "a.wav", "sha": stage.sha(x.text), "role": stage.role_of(stage.pack(CID), x), "locale": "ru",
            "scope": "open", "audio_sha": hashlib.sha256(data).hexdigest()} | other


# ------------------------------------------------------------------ who says a line

def test_every_line_of_the_edition_has_a_stable_role(edition):
    p = stage.pack(CID)
    assert not [r for r, x in lines_of(edition).items() if x.text.strip() and stage.role_of(p, x) is None]


def test_a_name_is_read_from_the_line_and_a_name_nobody_knows_proves_nobody(edition):
    p, x = stage.pack(CID), lines_of(edition)[FED]
    assert stage.role_of(p, x) == "fed"
    assert stage.role_of(p, x._replace(speaker=None, text="Ветер стих.")) == p.roles.narrator
    assert stage.role_of(p, x._replace(speaker=None, text="Дунька — Кто там?!")) == p.roles.names["Дунька"]
    assert stage.role_of(p, x._replace(speaker="Никтоша")) is None


def test_the_same_words_said_by_somebody_else_do_not_get_the_old_voice(edition):
    """The reproduction of A1-VOICE-02: until B5.3 the words alone were enough."""
    p, x = stage.pack(CID), lines_of(edition)[FED]
    assert stage.voice_of(p, x, {x.audio}) == (x.audio, "own")
    other = next(n for n, r in p.roles.names.items() if r != "fed")
    assert stage.voice_of(p, x._replace(speaker=other), {x.audio}) == (None, "other_role")
    assert stage.voice_of(p, x._replace(speaker="Никтоша"), {x.audio}) == (None, "unproven")


# ------------------------------------------------------------------ one thing is changed, the voice is gone

CHANGES = [("sha", "0" * 64, "stale"), ("role", "dun", "other_role"), ("locale", "en", "other_locale"), ("scope", "personal", "scope"),
           ("scope", "text", "scope"), ("id", "d:sp.dlg.c1.fed#start", "other_line"),
           ("role", None, "unproven"), ("locale", None, "unproven"), ("scope", None, "unproven")]


@pytest.mark.parametrize("name, value, why", CHANGES)
def test_a_binding_with_one_thing_changed_is_refused(edition, staged, name, value, why):
    ref = "d:sp.dlg.c1.fed#start"
    x = lines_of(edition)[FED if name == "id" else ref]
    good = bound(edition, **{x.ref: "sp.v.new"})
    assert stage.voice_of(staged(voice=good), x._replace(audio=None), {"sp.v.new"}) == ("sp.v.new", "bound")
    good[x.ref][name] = value
    p = staged(voice=good)
    assert stage.voice_of(p, x._replace(audio=None), {"sp.v.new"}) == (None, why)
    d = drive(None)
    key = next(k for k, y in stage.lines(edition).items() if y.ref == x.ref)
    d.pt.pause.data = {"key": key, "scene": "fair", "text_id": x.text_id, "text": x.text, "ref": x.ref, "play": "n1"}
    v = told(d.ctx, d.pt, edition, {"sp.v.new"})["pause"]
    assert v["text"] == x.text and v["audio"] is None


@pytest.mark.parametrize("name, value, why", [("speaker", "dun", "other_role"), ("speaker", None, "unproven"), ("text_sha", "0" * 64, "stale"),
                                              ("locale", "en", "other_locale"), ("scope", "personal", "scope")])
def test_the_old_index_with_one_thing_changed_is_refused(edition, home, name, value, why):
    p, x = home("whole"), lines_of(edition)[FED]
    assert stage.voice_of(p, x, {x.audio}) == (x.audio, "own")
    p.index[x.audio][name] = value
    assert stage.voice_of(p, x, {x.audio}) == (None, why)


def test_the_old_index_without_roles_beside_it_proves_nobody(edition, home):
    p, x = home("whole"), lines_of(edition)[FED]
    p.roles = None
    assert stage.voice_of(p, x, {x.audio}) == (None, "unproven")


def test_what_the_old_index_still_proves_goes_on_sounding(edition):
    p, ls = stage.pack(CID), lines_of(edition)
    own = {r: stage.voice_of(p, x, None) for r, x in ls.items() if x.audio}
    assert own and {how for _, how in own.values()} == {"own"}


# ------------------------------------------------------------------ the sound itself

def test_the_build_notices_another_take_under_the_same_name(edition, tmp_path):
    folder = builtin_campaigns.CAMPAIGNS_DIR / CID
    man = json.loads((folder / "media" / "asset_manifest.json").read_text(encoding="utf-8"))["assets"]
    a = next(a for a in man if a["id"].startswith("sp.v."))
    ref = "d:sp.dlg.c1.fed#start"

    def check(audio_sha):
        e = bound(edition, **{ref: a["id"]})[ref] | ({"audio_sha": audio_sha} if audio_sha else {})
        (tmp_path / "stage.json").write_text(json.dumps({"schema": stage.STAGE_SCHEMA, "campaign": CID, "voice": {ref: e}}), encoding="utf-8")
        return stage.verify(folder, tmp_path)

    assert "other_sound" not in check(a["sha256"])["voice"]
    for wrong in ("0" * 64, None):
        r = check(wrong)
        assert not r["ok"] and r["voice"]["other_sound"] == [ref]


def test_a_trial_recording_sounds_only_while_its_package_is_named(edition, trial, monkeypatch):
    x, wav = lines_of(edition)[FED], tone()
    p = trial([row(x, wav)], {"a.wav": wav})
    aid = voices.PREVIEW_ID + hashlib.sha256(wav).hexdigest()[:16]
    assert not p.problems and p.preview.files.keys() == {aid} and p.preview.seconds[aid] == pytest.approx(0.5)
    assert stage.voice_of(p, x, set()) == (aid, "preview")
    monkeypatch.delenv(voices.ENV_PREVIEW)
    p = stage.pack(CID)
    assert p.preview is None and stage.voice_of(p, x, {x.audio}) == (x.audio, "own")


@pytest.mark.parametrize("name, value, why", CHANGES)
def test_a_trial_recording_with_one_thing_changed_is_refused(edition, trial, name, value, why):
    x, wav = lines_of(edition)[FED if name == "id" else "d:sp.dlg.c1.fed#start"], tone()
    p = trial([row(x, wav, **{name: value})], {"a.wav": wav})
    assert stage.voice_of(p, x, set())[0] is None
    if name != "id":
        assert stage._refused(p, x, p.preview.voice[x.ref]) == why
    else:                                       # it is another line's: this one simply has none
        assert x.ref not in p.preview.voice


def cut(b):
    return b[:-200]


@pytest.mark.parametrize("spoil", [cut, lambda b: b[:20], lambda b: b"", lambda b: b[:44], lambda b: b"OggS" + b[4:]])
def test_a_damaged_wav_is_silent_and_the_others_are_heard(edition, trial, spoil):
    ls, wav, good = lines_of(edition), tone(), tone(hz=330.0)
    x, y, bad = ls["d:sp.dlg.c1.fed#start"], ls[FED], spoil(wav)
    p = trial([row(x, bad), row(y, good, audio="b.wav")], {"a.wav": bad, "b.wav": good})      # even when its fingerprint agrees
    assert len(p.problems) == 1 and stage.voice_of(p, x, set())[0] is None and stage.voice_of(p, y, set())[1] == "preview"


def test_a_trial_file_that_was_swapped_doubled_or_lies_outside_is_not_taken(edition, trial, tmp_path):
    x, wav = lines_of(edition)[FED], tone()
    (tmp_path / "out.wav").write_bytes(wav)
    for rows in ([row(x, tone(hz=99.0))], [row(x, wav), row(x, wav)], [row(x, wav, audio="../out.wav")], [row(x, wav, audio="gone.wav")],
                 [row(x, wav, audio_sha=None)]):
        p = trial(rows, {"a.wav": wav})
        assert p.problems and not p.preview.voice and not p.preview.files
    assert trial([row(x, wav)], {"a.wav": wav}, campaign="other").problems


# ------------------------------------------------------------------ what is not for the room

def test_a_talk_kept_to_one_hero_gives_no_other_screen_a_recording_or_its_address(version, edition, staged):
    ref = "d:sp.dlg.c1.fed#start"
    staged(voice=bound(edition, **{ref: "sp.v.new"}))
    for private in (False, True):
        d = drive(version, 2)
        d.settle()
        fed = next(c for c in d.pt.characters.values() if c.ref == "sp.npc.c1.fed")
        d.goto("a", fed.pos.cell(), near=True)
        d.act("a", {"type": "dialogue_start", "hero": "a", "npc": fed.id})
        d.dialogue()["private"] = private                       # nobody in this story talks in private at the start: set by hand
        raw = json.loads(d.pt.model_dump_json())
        for v, role in ((public_view(d.pt, d.ctx), "public"), (hero_view(d.pt, d.ctx, "b"), "hero")):
            assert ("sp.v.new" in json.dumps(stage.dress(v, raw, edition, role, {"sp.v.new"}))) is not private


def test_a_personal_line_is_never_open_whatever_is_written_beside_it(edition, staged):
    x = next(y for r, y in lines_of(edition).items() if r[:2] == "a:")
    p = staged(voice=bound(edition, **{x.ref: "sp.v.new"}))
    assert stage.voice_of(p, x, {"sp.v.new"})[0] is None


def test_a_trial_sound_is_given_to_this_computer_only_and_only_while_it_is_the_approved_one(edition, trial, monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import media as api_media
    from app.store import media

    monkeypatch.setattr(media, "ensure_tables", lambda store: None)
    app = FastAPI()
    app.include_router(api_media.build_router(None, lambda r: None, play_principal=lambda r: object()))

    async def phone(scope, receive, send):
        scope["tabletop_lan"] = True
        await app(scope, receive, send)

    x, wav = lines_of(edition)[FED], tone()
    aid = next(iter(trial([row(x, wav)], {"a.wav": wav}).preview.files))
    url = f"/api/v2/media/{aid}"
    r = TestClient(app).get(url)
    assert r.status_code == 200 and r.content == wav and r.headers["content-type"] == "audio/wav" and r.headers["cache-control"] == "no-store"
    assert TestClient(phone).get(url).status_code == 404                          # a phone never speaks
    (tmp_path / "trial" / "a.wav").write_bytes(tone(hz=99.0))
    assert TestClient(app).get(url).status_code == 404                            # swapped while the game runs
    (tmp_path / "trial" / "a.wav").write_bytes(wav)
    monkeypatch.delenv(voices.ENV_PREVIEW)
    assert TestClient(app).get(url).status_code == 404                            # the flag is off: nothing is there
