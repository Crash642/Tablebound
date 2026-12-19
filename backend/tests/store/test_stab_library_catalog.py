"""Stabilization D12: the Workshop catalogue over the real corpus — the tree counts every current definition, pages
with a stable order reach every definition exactly once (no 500-item cut), search and filters work over the whole
catalogue, and the timing is measured."""

import time

import pytest

from app.store import library
from app.store.db import open_store


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    if not library.CORE_DIR.is_dir():
        pytest.skip("core corpus not generated in this checkout")
    s = open_store(tmp_path_factory.mktemp("catalog"))
    yield library.Library(s)
    s.close()


def test_tree_counts_the_whole_catalogue(lib):
    tree = lib.tree()
    total = lib.search(limit=0)["total"]
    assert tree["total"] == total >= 1264
    assert sum(k["count"] for k in tree["kinds"]) == total
    for k in tree["kinds"]:
        assert sum(s["count"] for s in k["subtypes"]) <= k["count"]
        assert lib.search(kind=k["kind"], limit=0)["total"] == k["count"]
    assert any(k["unsupported"] for k in tree["kinds"])        # research/unsupported entries are counted, marked


@pytest.mark.parametrize("sort", ["name", "kind", "recent"])
def test_pages_reach_every_definition_once_in_a_stable_order(lib, sort):
    total = lib.search(limit=0)["total"]
    seen: list[str] = []
    off = 0
    t0 = time.perf_counter()
    while True:
        page = lib.search(limit=100, offset=off, sort=sort)
        assert page["total"] == total and page["offset"] == off
        if not page["items"]:
            break
        seen += [i["id"] for i in page["items"]]
        off += 100
    elapsed = time.perf_counter() - t0
    assert len(seen) == len(set(seen)) == total                  # the last page included, nothing lost or repeated
    again = [i["id"] for off2 in range(0, total, 250) for i in lib.search(limit=250, offset=off2, sort=sort)["items"]]
    assert again == seen                                         # stable order, independent of the page size
    assert elapsed < 30, f"{total} definitions paged in {elapsed:.2f}s"


def test_search_and_filters_cover_the_whole_catalogue(lib):
    total = lib.search(limit=0)["total"]
    full = [i for off in range(0, total, 1000) for i in lib.search(limit=1000, offset=off)["items"]]
    late = full[-1]                                              # beyond any first page
    hit = lib.search(q=late["name"], limit=50)["items"]
    assert late["id"] in [i["id"] for i in hit]
    kind, sub = next((i["kind"], i["subtype"]) for i in reversed(full) if i["subtype"])
    n = sum(1 for i in full if i["kind"] == kind and i["subtype"] == sub)
    assert lib.search(kind=kind, subtype=sub, limit=0)["total"] == n


def _canon(d: dict) -> str:
    import json
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def test_core_in_the_store_is_exactly_the_shipped_manifest(lib):
    """Q23: not 'at least N entries' — the seeded core is exactly the shipped corpus: the same ids, the same
    versions and the same content (canonical JSON) as content/library/core, whose files match manifest.json;
    user content is allowed beside it and is told apart."""
    import hashlib
    import json

    from app.store.library import validate_definition
    man = json.loads((library.CORE_DIR / "manifest.json").read_text(encoding="utf-8"))
    shipped = {}
    for fname, sha in man["files"].items():
        raw = (library.CORE_DIR / fname).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == sha, fname        # the files are the manifest's files
        data = json.loads(raw)
        for e in data["definitions"] if isinstance(data, dict) else data:
            shipped[e["id"]] = validate_definition(e, where=fname)
    # §131: story templates are fixtures; U33: 947 -> 780, the records left out of the package are fixtures too
    assert len(shipped) == sum(c["total"] for c in man["counts"].values()) == 780
    current = lib.all_current()
    core_now = {i: d for i, d in current.items() if i in shipped}
    assert set(core_now) == set(shipped)
    assert {i: d.get("version", 1) for i, d in core_now.items()} == {i: d.get("version", 1) for i, d in shipped.items()}
    assert [i for i in shipped if _canon(core_now[i]) != _canon(shipped[i])] == []
    from app.game.builtin_campaigns import EXTRA_CORE_DIRS, core_files
    legacy = {e["id"] for f in core_files(EXTRA_CORE_DIRS[0], extras=False) for e in json.loads(f.read_text(encoding="utf-8"))} if EXTRA_CORE_DIRS else set()
    assert set(current) - set(shipped) == legacy                   # a bare store holds nothing else (+ the suite's fixtures)
    # an owner's own entry is allowed beside the core and does not blur it
    lib.create({"id": "item.owner.lucky_coin", "kind": "item", "name": "Счастливая монетка владельца"})
    after = lib.all_current()
    assert set(after) - set(shipped) - legacy == {"item.owner.lucky_coin"}
    assert [i for i in shipped if _canon(after[i]) != _canon(shipped[i])] == []
