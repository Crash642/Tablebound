"""Export / import packages (A08): round trip, licences, conflicts, unsafe archives, no partial import."""

import hashlib
import io
import json
import zipfile

import pytest
from PIL import Image
from sqlalchemy import event

from app.services import assets as asset_svc
from app.store.campaigns import Campaigns
from app.store.db import AssetMetaRow, open_store
from app.store.errors import Conflict, Invalid
from app.store.library import Library
from app.store.maps import Maps
from app.store.transfer import Exporter, Importer, read_package

from .helpers import a_campaign, a_map, door, group, item


def png(color=(200, 10, 10)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "PNG")
    return buf.getvalue()


def add_media(store, data: bytes, license: str | None) -> str:
    row = asset_svc.store(store.sm, store.assets_dir, "x.png", data)
    if license is not None:
        with store.sm() as db:
            db.add(AssetMetaRow(asset_id=row.id, license=license, author="автор", attribution=""))
            db.commit()
    return row.id


@pytest.fixture
def src(tmp_path):
    s = open_store(tmp_path / "src", seed=False)
    good = add_media(s, png(), "cc0")
    unknown = add_media(s, png((1, 2, 3)), None)
    lib = Library(s)
    lib.create(item("item.key", "Ржавый ключ", media={"icon": good}))
    lib.create(group("group.keys", "Ключи от подвала", ["item.key"]))
    lib.create(door("obj.door", "Дверь подвала", "group.keys"))
    lib.create(item("item.unused", "Не нужен"))
    Maps(s).create(a_map(objects=[{"id": "d1", "ref": "obj.door", "cell": {"x": 2, "y": 0}}], image=unknown))
    Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": "item.key", "cell": {"x": 1, "y": 0}}]))
    s.good, s.unknown = good, unknown
    yield s
    s.close()


@pytest.fixture
def dst(tmp_path):
    s = open_store(tmp_path / "dst", seed=False)
    yield s
    s.close()


def test_map_round_trip_with_mask_and_dependencies(src, dst):
    data, warnings = Exporter(src).export_map("map.hall")
    assert [w["code"] for w in warnings] == ["media_license_unknown"]      # unknown licence excluded
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert f"media/{src.good}.png" in names and not any(src.unknown in n for n in names)
    assert "definitions/item.unused.json" not in names                  # only what is referenced
    res = Importer(dst).import_package(data)
    assert set(res["definitions"]) == {"obj.door", "group.keys", "item.key"}
    m = Maps(dst).get("map.hall")["map"]
    assert m["blocked"] == ["....", ".#..", "...."] and m["points"][0]["id"] == "in"
    assert (dst.assets_dir / f"{src.good}.png").read_bytes() == (src.assets_dir / f"{src.good}.png").read_bytes()
    again = Importer(dst).import_package(data)                          # identical content -> reused, no dupes
    assert again["definitions"] == [] and set(again["reused_definitions"]) == {"obj.door", "group.keys", "item.key"}


def test_campaign_round_trip(src, dst):
    data, _ = Exporter(src).export_campaign("camp.one")
    man = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("manifest.json"))
    assert man["kind"] == "campaign" and man["audience"] == "author"
    res = Importer(dst).import_package(data)
    assert res["campaign"] == "camp.one" and res["maps"] == ["map.hall@1"]
    assert Campaigns(dst).get("camp.one")["missing_refs"] == []


def test_name_conflict_reported_before_commit_then_resolved(src, dst):
    Library(dst).create(item("item.mine", "РЖАВЫЙ КЛЮЧ"))
    data, _ = Exporter(src).export_campaign("camp.one")
    with pytest.raises(Conflict) as e:
        Importer(dst).import_package(data)
    c = e.value.params["conflicts"]
    assert c[0]["entry"] == "definition:item.key" and c[0]["existing"]["id"] == "item.mine"
    assert Library(dst).search()["total"] == 1 and Maps(dst).list() == [] and Campaigns(dst).list() == []
    assert not dst.assets_dir.exists() or not list(dst.assets_dir.iterdir())
    res = Importer(dst).import_package(data, resolutions={"definition:item.key": {"action": "rename",
                                                                                   "name": "Ключ из Руин"}})
    assert Library(dst).get("item.key")["name"] == "Ключ из Руин" and res["campaign"] == "camp.one"


def test_same_id_different_content_never_overwritten(src, dst):
    Library(dst).create(item("item.key", "Мой ключ", description="моя версия"))
    data, _ = Exporter(src).export_map("map.hall")
    with pytest.raises(Conflict) as e:
        Importer(dst).import_package(data)
    assert e.value.params["conflicts"][0]["code"] == "id_exists_different"
    assert Library(dst).get("item.key")["definition"]["description"] == "моя версия"
    Importer(dst).import_package(data, resolutions={"definition:item.key": {"action": "use_existing"}})
    assert Library(dst).get("item.key")["definition"]["description"] == "моя версия"


def test_dry_run_writes_nothing(src, dst):
    data, _ = Exporter(src).export_map("map.hall")
    r = Importer(dst).import_package(data, dry_run=True)
    assert r["dry_run"] and Library(dst).search()["total"] == 0 and Maps(dst).list() == []


def test_mid_failure_no_partial_import(src, dst):
    data, _ = Exporter(src).export_campaign("camp.one")

    def boom(session):
        raise OSError("power cut (injected)")
    event.listen(dst.sm, "before_commit", boom)
    try:
        with pytest.raises(OSError):
            Importer(dst).import_package(data)
    finally:
        event.remove(dst.sm, "before_commit", boom)
    assert Library(dst).search()["total"] == 0 and Maps(dst).list() == [] and Campaigns(dst).list() == []
    assert not list(dst.assets_dir.glob("*.png"))                      # media written by it removed


# ------------------------------------------------------------------ hostile archives

def _pkg(members: dict[str, bytes], manifest: dict | None = None, raw_manifest: bool = False) -> bytes:
    files = [{"path": p, "sha256": hashlib.sha256(b).hexdigest(), "size": len(b), "role": "data"}
             for p, b in members.items()]
    man = manifest or {"format": "tablebound-package", "format_version": 1, "kind": "map", "root_id": "map.hall",
                       "name": "Зал", "created_at": "x", "files": files}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p, b in members.items():
            zf.writestr(p, b)
        zf.writestr("manifest.json", json.dumps(man))
    return buf.getvalue()


MAP = json.dumps(a_map()).encode()


@pytest.mark.parametrize("name", ["../evil.json", "/abs.json", "C:/x.json", "data\\..\\..\\x.json", "data/../../x.json",
                                  "data/./x.json", "other/x.json"])
def test_traversal_and_absolute_paths_refused(name, dst):
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP, name: b"{}"}))
    assert e.value.code in ("unsafe_path", "unexpected_member")


def test_symlink_refused(dst):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("data/link.json")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")
        zf.writestr("data/map.json", MAP)
    with pytest.raises(Invalid) as e:
        read_package(buf.getvalue())
    assert e.value.code == "unsafe_path"


def test_zip_bomb_refused():
    bomb = b"\0" * (20 * 1024 * 1024)            # compresses ~1000:1
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP, "data/pad.json": bomb}))
    assert e.value.code == "compression_ratio"


def test_oversize_member_refused(monkeypatch):
    from app.store import transfer

    monkeypatch.setattr(transfer, "MAX_MEMBER_BYTES", 1000)
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP, "data/big.json": b"x" * 2000}))
    assert e.value.code == "member_too_large"


def test_header_lies_about_size_refused():
    """A member whose real decompressed size exceeds the manifest is cut off while reading."""
    real = b"[" + b"1," * 5000 + b"1]"
    files = [{"path": "data/map.json", "sha256": hashlib.sha256(MAP).hexdigest(), "size": len(MAP), "role": "data"}]
    files.append({"path": "data/x.json", "sha256": hashlib.sha256(real).hexdigest(), "size": 10, "role": "data"})
    man = {"format": "tablebound-package", "format_version": 1, "kind": "map", "root_id": "map.hall", "name": "Зал",
           "created_at": "x", "files": files}
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP, "data/x.json": real}, manifest=man))
    assert e.value.code == "size_mismatch"


def test_duplicate_and_unlisted_and_hash_mismatch():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("data/map.json", MAP)
        zf.writestr("DATA/MAP.json", MAP)
    with pytest.raises(Invalid) as e:
        read_package(buf.getvalue())
    assert e.value.code in ("duplicate_member", "unexpected_member")
    files = [{"path": "data/map.json", "sha256": "0" * 64, "size": len(MAP), "role": "data"}]
    man = {"format": "tablebound-package", "format_version": 1, "kind": "map", "root_id": "map.hall", "name": "Зал",
           "created_at": "x", "files": files}
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP}, manifest=man))
    assert e.value.code == "hash_mismatch"
    files[0]["sha256"] = hashlib.sha256(MAP).hexdigest()
    with pytest.raises(Invalid) as e:
        read_package(_pkg({"data/map.json": MAP, "definitions/extra.json": b"{}"}, manifest=man))
    assert e.value.code == "unlisted_member"


def test_bad_media_content_and_licence_refused(src, dst):
    data, _ = Exporter(src).export_map("map.hall")
    zin = zipfile.ZipFile(io.BytesIO(data))
    man = json.loads(zin.read("manifest.json"))
    media = next(f for f in man["files"] if f["role"] == "media")
    # 1) licence stripped -> refused
    man2 = json.loads(json.dumps(man))
    next(f for f in man2["files"] if f["role"] == "media")["license"] = "unknown"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in zin.namelist():
            z.writestr(n, json.dumps(man2) if n == "manifest.json" else zin.read(n))
    with pytest.raises(Invalid) as e:
        Importer(dst).import_package(out.getvalue())
    assert e.value.code == "media_license"
    # 2) not an image but with a matching hash -> refused
    fake = b"MZ not an image"
    sha = hashlib.sha256(fake).hexdigest()
    man3 = json.loads(json.dumps(man))
    m3 = next(f for f in man3["files"] if f["role"] == "media")
    m3.update(path=f"media/{sha}.png", sha256=sha, asset_id=sha, size=len(fake))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in zin.namelist():
            if n == media["path"]:
                z.writestr(f"media/{sha}.png", fake)
            else:
                z.writestr(n, json.dumps(man3) if n == "manifest.json" else zin.read(n))
    with pytest.raises(Invalid) as e:
        Importer(dst).import_package(out.getvalue())
    assert e.value.code == "bad_media"
    assert Library(dst).search()["total"] == 0


def test_not_a_zip_and_invalid_definition_refused(src, dst):
    with pytest.raises(Invalid):
        read_package(b"definitely not a zip")
    data, _ = Exporter(src).export_map("map.hall")
    zin = zipfile.ZipFile(io.BytesIO(data))
    man = json.loads(zin.read("manifest.json"))
    bad = json.dumps({"id": "item.key", "kind": "item", "name": "Ключ", "mana": 5}).encode()
    for f in man["files"]:
        if f["path"] == "definitions/item.key.json":
            f.update(sha256=hashlib.sha256(bad).hexdigest(), size=len(bad))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in zin.namelist():
            z.writestr(n, json.dumps(man) if n == "manifest.json" else (bad if n == "definitions/item.key.json"
                                                                       else zin.read(n)))
    with pytest.raises(Invalid) as e:
        Importer(dst).import_package(out.getvalue())
    assert e.value.code == "invalid_definition"
