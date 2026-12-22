"""0.3.3 W16 — a package damaged on its way (a broken download, a bad stick): the archive opens, one member cannot be
unpacked. The import answered with a server error; the person has to hear that the file is damaged."""

import io
import zipfile

import pytest

from app.store.db import open_store
from app.store.errors import Invalid
from app.store.library import Library
from app.store.maps import Maps
from app.store.transfer import Exporter, read_package

from .helpers import a_map, item


@pytest.fixture
def package(tmp_path):
    s = open_store(tmp_path / "src", seed=False)
    Library(s).create(item("item.key", "Ржавый ключ"))
    Maps(s).create(a_map(objects=[{"id": "d1", "ref": "item.key", "cell": {"x": 2, "y": 0}}]))
    yield Exporter(s).export_map("map.hall")[0]
    s.close()


@pytest.mark.parametrize("member", ["manifest.json", "data/map.json", "definitions/item.key.json"])
def test_a_damaged_member_is_named_as_a_damaged_file(package, member):
    info = zipfile.ZipFile(io.BytesIO(package)).getinfo(member)
    at = info.header_offset + 30 + len(member) + 8                 # inside the compressed bytes of that member
    broken = package[:at] + bytes(b ^ 0x5A for b in package[at:at + 24]) + package[at + 24:]
    assert zipfile.is_zipfile(io.BytesIO(broken))
    with pytest.raises(Invalid) as e:
        read_package(broken)
    assert e.value.code == "damaged_package" and "ещё раз" in e.value.message and e.value.params["member"] == member


def test_the_whole_package_is_still_read(package):
    assert read_package(package).manifest.kind == "map"
