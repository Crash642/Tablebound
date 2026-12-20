"""D0 book menu and launch card: the picture is an explicitly assigned artistic illustration (0.3.2, owner's remark 1).

The light page of the menu used to frame the background of the scene's battle map (``sk.map.street.bg``: a green
field with dark rectangles). The rule now, in one place (``media.menu_picture``):

- the entered current scene's ``illustration``, else the campaign's ``cover``;
- an id counts only when the media store holds it as kind ``illustration`` — a map background, a missing asset or any
  other kind never does; no campaign name is ever looked at;
- otherwise None: the client shows its neutral book-style frame.

Saves written by an older build pinned a map background in their stored summary; the listing replaces it.
The last tests are the CONTRACT for whoever adds a cover to a built-in campaign (Astra): the asset id in
``campaign.json`` (``cover`` / ``scenes[].illustration``) must be an entry of the campaign's own media manifest with
``kind: "illustration"``, a distributable licence and its file next to the manifest.
"""
import json
import uuid

import pytest

from app.game.builtin_campaigns import CAMPAIGNS_DIR
from app.game.world import Campaign
from app.store import media
from app.store.campaigns import Campaigns
from app.store.db import PlaythroughSaveRow
from app.store.playthroughs import Actor, PlayCommand, Playthroughs
from app.store.transfer import DISTRIBUTABLE

from .helpers import a_campaign, fake_init, fake_reducer
from .test_store_media import entry, make_pack, png

ILLS = frozenset({"art.cover", "art.scene.b"})


def _version(cover=None, **scene_art):
    scenes = [{"id": k, "name": f"Сцена {k}", "map_id": f"m.{k}", "map_version": 1, **({"illustration": v} if v else {})}
              for k, v in scene_art.items()]
    maps = {f"m.{k}@1": {"id": f"m.{k}", "image": f"m.{k}.bg"} for k in scene_art}
    camp = {"name": "Поход", "scenes": scenes, **({"cover": cover} if cover else {})}
    return {"campaign": camp, "maps": maps, "defs": {}}


def test_the_entered_current_scene_gives_its_illustration_else_the_cover():
    v = _version(cover="art.cover", a=None, b="art.scene.b")
    assert media.menu_picture({"scene": "b", "scenes": {"a": {"entered": True}, "b": {"entered": True}}}, v, ILLS) == "art.scene.b"
    assert media.menu_picture({"scene": "a", "scenes": {"a": {"entered": True}}}, v, ILLS) == "art.cover"


def test_an_unentered_scene_never_leaks_its_illustration():
    v = _version(cover="art.cover", a=None, b="art.scene.b")
    assert media.menu_picture({"scene": "b", "scenes": {"a": {"entered": True}}}, v, ILLS) == "art.cover"


def test_a_map_background_or_an_id_of_another_kind_is_never_framed():
    # the old choice: the map's own background — not an illustration, so nothing (the neutral frame) instead
    v = _version(a=None)
    assert media.menu_picture({"scene": "a", "scenes": {"a": {"entered": True}}}, v, ILLS) is None
    # a cover that names a map background or a missing asset is refused the same way
    assert media.menu_picture({}, _version(cover="m.a.bg", a=None), ILLS) is None
    assert media.menu_picture({}, _version(cover="art.gone", a=None), ILLS) is None
    assert media.menu_picture({}, None, ILLS) is None
    assert media.menu_picture(None, _version(cover="art.cover", a=None), frozenset()) is None


def test_the_new_fields_leave_the_content_hash_of_a_campaign_without_art_unchanged():
    dumped = json.loads(Campaign.model_validate(a_campaign()).model_dump_json())
    assert "cover" not in dumped and all("illustration" not in s for s in dumped["scenes"])
    with_art = a_campaign()
    with_art["cover"] = "art.cover"
    with_art["scenes"][0]["illustration"] = "art.scene.s1"
    dumped = json.loads(Campaign.model_validate(with_art).model_dump_json())
    assert dumped["cover"] == "art.cover" and dumped["scenes"][0]["illustration"] == "art.scene.s1"


@pytest.fixture
def plays(published):
    return Playthroughs(published, reducer=fake_reducer, initializer=fake_init)


def _saved(plays) -> str:
    pid = plays.create("camp.one", 1, "gm")["id"]
    plays.apply(pid, PlayCommand(command_id=uuid.uuid4().hex, type="inc", expected_revision=0, payload={"by": 1}), Actor("gm"))
    plays.save_and_finish(pid)
    return pid


def test_an_older_save_that_pinned_a_map_background_is_listed_without_it(plays, published):
    pid = _saved(plays)
    with published.sm() as db:                      # the D0 build stored the map background id in the summary
        row = db.get(PlaythroughSaveRow, pid)
        summary = json.loads(row.summary_json)
        summary["image"] = "map.hall.bg"
        row.summary_json = json.dumps(summary, ensure_ascii=False)
        db.commit()
    listed = next(s for s in plays.list_saves() if s["playthrough_id"] == pid)
    assert listed["image"] is None


def test_an_imported_illustration_set_as_cover_reaches_the_save_and_the_launch_card(plays, published, tmp_path):
    art, bg = png(8, 6), png(8, 6, b"\x00\x80\x00")
    media.import_pack(published, make_pack(tmp_path / "pack", {"a/cover.png": art, "a/bg.png": bg}, [
        entry("art.camp.cover", "a/cover.png", art, kind="illustration"), entry("map.hall.bg", "a/bg.png", bg, kind="map")]))
    camps = Campaigns(published)
    data = a_campaign()
    data["cover"] = "art.camp.cover"
    camps.update("camp.one", data)
    camps.publish("camp.one")                       # version 2 carries the cover
    pid = plays.create("camp.one", 2, "gm")["id"]
    plays.apply(pid, PlayCommand(command_id=uuid.uuid4().hex, type="inc", expected_revision=0, payload={"by": 1}), Actor("gm"))
    plays.save_and_finish(pid)
    listed = next(s for s in plays.list_saves() if s["playthrough_id"] == pid)
    assert listed["image"] == "art.camp.cover"
    card = next(c for c in camps.launch_catalog() if c["campaign_id"] == "camp.one")
    assert card["cover"] == "art.camp.cover"
    # the same cover named by a map background id would not be framed
    data["cover"] = "map.hall.bg"
    camps.update("camp.one", data)
    camps.publish("camp.one")
    card = next(c for c in camps.launch_catalog() if c["campaign_id"] == "camp.one")
    assert card["cover"] is None


def _builtin():
    for d in sorted(p for p in CAMPAIGNS_DIR.iterdir() if (p / "campaign.json").is_file()):
        camp = json.loads((d / "campaign.json").read_text(encoding="utf-8"))
        man = d / "media" / "asset_manifest.json"
        assets = {e["id"]: e for e in json.loads(man.read_text(encoding="utf-8"))["assets"]} if man.is_file() else {}
        yield d, camp, assets


@pytest.mark.parametrize("d,camp,assets", list(_builtin()), ids=lambda x: x.name if hasattr(x, "name") else "")
def test_contract_a_builtin_cover_is_an_illustration_of_its_own_manifest(d, camp, assets):
    """CONTRACT for a built-in campaign's menu art. Today no built-in campaign declares one (the menu shows the
    neutral frame); a cover added later must satisfy every line here."""
    named = [("cover", camp.get("cover"))] + [(f"scene {s.get('id')}", s.get("illustration")) for s in camp.get("scenes") or []]
    for where, aid in named:
        if aid is None:
            continue
        e = assets.get(aid)
        assert e is not None, f"{d.name} {where}: {aid} is not in {d.name}/media/asset_manifest.json"
        assert e["kind"] == "illustration", f"{d.name} {where}: {aid} is kind {e['kind']!r}, the menu frames only 'illustration'"
        assert (d / "media" / e["file"]).is_file(), f"{d.name} {where}: file {e['file']} missing"
        lic = (e.get("license") or {}).get("id") if isinstance(e.get("license"), dict) else e.get("license")
        assert str(lic or "").lower() in DISTRIBUTABLE, f"{d.name} {where}: licence {lic!r} not distributable"
    # and no map background ever stands in for one
    maps_bg = {i for i, e in assets.items() if e.get("kind") == "map"}
    assert not {aid for _, aid in named if aid} & maps_bg
