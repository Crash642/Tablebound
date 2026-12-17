"""Library definitions: uniqueness (A03), where-used / safe delete / clone (A04), filters, names."""

import threading

import pytest
from .helpers import door, enemy, group, item
from sqlalchemy import select

from app.store.db import DefinitionRow
from app.store.errors import Conflict, Invalid
from app.store.library import Library
from app.store.maps import Maps


@pytest.fixture
def lib(store):
    return Library(store)


@pytest.mark.parametrize("variant", [
    "скелет-лучник", "СКЕЛЕТ-ЛУЧНИК", "  Скелет-лучник  ", "Скелет — лучник", "Скелет – лучник",
    "Скелет -лучник", "Скелет‑лучник", "Ｓкелет-лучник".replace("Ｓ", "С"),  # NFKC + casefold
])
def test_name_variants_conflict(lib, variant):
    lib.create(enemy("enemy.a", "Скелет-лучник"))
    with pytest.raises(Conflict) as e:
        lib.create(enemy("enemy.b", variant))
    assert e.value.code == "name_taken"
    assert e.value.params["existing"]["id"] == "enemy.a"


def test_yo_and_whitespace_and_fullwidth(lib):
    lib.create(item("item.honey", "Ёлочный   мёд"))
    for v in ("елочный мед", "ЁЛОЧНЫЙ\tМЁД", "Ёлочный мёд"):
        with pytest.raises(Conflict):
            lib.create(item("item.x", v))
    lib.create(item("item.fw", "ＡＢＣ"))   # fullwidth -> abc under NFKC
    with pytest.raises(Conflict):
        lib.create(item("item.y", "abc"))


def test_same_id_refused_and_invalid_definition_refused(lib):
    lib.create(item("item.a", "Свеча"))
    with pytest.raises(Conflict) as e:
        lib.create(item("item.a", "Другая свеча"))
    assert e.value.code == "id_exists"
    with pytest.raises(Invalid):
        lib.create({"id": "item.b", "kind": "item", "name": "x", "power": 9000})   # unknown field
    with pytest.raises(Invalid):
        lib.create({"id": "item.c", "kind": "sword", "name": "Меч"})              # unknown kind


def test_rename_is_new_version_keeps_refs_and_checks_uniqueness(store, lib):
    lib.create(item("item.key", "Ржавый ключ"))
    lib.create(group("group.keys", "Ключи", ["item.key"]))
    lib.create(item("item.other", "Медный ключ"))
    Maps(store).create({"id": "map.a", "name": "Карта", "objects": [{"id": "k", "ref": "item.key"}]})
    r = lib.rename("item.key", "Старый ключ")
    assert r["version"] == 2 and r["name"] == "Старый ключ"
    assert lib.get("item.key", 1)["name"] == "Ржавый ключ"          # old version kept, superseded
    assert lib.get("item.key", 1)["superseded"] is True
    used = lib.where_used("item.key")                                 # references are by id
    assert [d["id"] for d in used["definitions"]] == ["group.keys"] and used["maps"][0]["id"] == "map.a"
    with pytest.raises(Conflict):
        lib.rename("item.key", "медный КЛЮЧ")
    lib.create(item("item.new", "Ржавый ключ"))                       # the old name is free again
    assert len(lib.search(q="ключ")["items"]) == 4                    # versions are not listed twice


def test_stale_version_update_refused(lib):
    lib.create(item("item.a", "Свеча"))
    lib.update("item.a", item("item.a", "Свеча", description="v2"), expected_version=1)
    with pytest.raises(Conflict) as e:
        lib.update("item.a", item("item.a", "Свеча", description="v3"), expected_version=1)
    assert e.value.code == "stale_version"


def test_clone_new_id_and_meaningful_unique_name(lib):
    lib.create(enemy("enemy.sa", "Скелет-лучник"))
    c1 = lib.clone("enemy.sa")
    c2 = lib.clone("enemy.sa")
    assert c1["id"] != "enemy.sa" and c1["id"].startswith("enemy.sa.c")
    assert c1["name"] == "Скелет-лучник северный" and c2["name"] == "Скелет-лучник южный"
    assert not any(ch.isdigit() for ch in c1["name"] + c2["name"])
    with pytest.raises(Conflict):
        lib.clone("enemy.sa", name="скелет-лучник")


def test_suggest_name(lib):
    assert lib.suggest_name("enemy", "skeleton", "archer") == "Скелет-лучник"
    lib.create(enemy("enemy.sa", "Скелет-лучник"))
    assert lib.suggest_name("enemy", "skeleton", "archer") == "Скелет-лучник северный"
    assert lib.suggest_name("enemy", "goblin", "guard") == "Гоблин-страж"
    assert lib.suggest_name("weapon", "melee", prop="poison") == "Отравленный клинок"
    assert lib.suggest_name("consumable", prop="healing") == "Целебное зелье"
    assert lib.suggest_name("world_object", "door", prop="locked") == "Запертая дверь"
    lib.create(item("item.d", "Запертая дверь"))
    assert lib.suggest_name("world_object", "door", prop="locked") == "Запертая дверь северная"


def test_delete_in_use_refused_then_allowed(store, lib):
    lib.create(item("item.key", "Ключ"))
    lib.create(group("group.keys", "Ключи", ["item.key"]))
    lib.create(door("obj.door", "Дверь", "group.keys"))
    with pytest.raises(Conflict) as e:
        lib.delete("item.key")
    assert e.value.code == "in_use" and e.value.params["used_by"]["definitions"][0]["id"] == "group.keys"
    with pytest.raises(Conflict):
        lib.delete("group.keys")          # used by the door
    lib.delete("obj.door")
    lib.delete("group.keys")
    lib.delete("item.key")
    assert lib.search()["total"] == 0


def test_where_used_campaign_draft(store, lib):
    from .helpers import a_campaign, a_map

    from app.store.campaigns import Campaigns

    lib.create(item("item.gem", "Самоцвет"))
    Maps(store).create(a_map())
    Campaigns(store).create(a_campaign(placements=[{"id": "g", "ref": "item.gem"}]))
    used = lib.where_used("item.gem")
    assert used["campaigns"] == [{"id": "camp.one", "name": "Башня"}]
    with pytest.raises(Conflict):
        lib.delete("item.gem")


def test_tags_do_not_create_links(lib):
    lib.create(item("item.key", "Ключ"))
    lib.create(item("item.note", "Записка", tags=["item.key"], description="item.key"))
    assert lib.where_used("item.key")["in_use"] is False


def test_batch_all_or_nothing(lib):
    lib.create(item("item.a", "Свеча"))
    batch = [item("item.b", "Факел"), item("item.c", "СВЕЧА")]
    with pytest.raises(Conflict) as e:
        lib.batch_import(batch)
    assert e.value.params["conflicts"][0]["existing"]["id"] == "item.a"
    assert lib.search()["total"] == 1                  # nothing of the batch was written
    with pytest.raises(Conflict) as e:
        lib.batch_import([item("item.b", "Факел"), item("item.d", "факел ")])
    assert e.value.params["conflicts"][0]["code"] == "duplicate_name_in_batch"
    with pytest.raises(Invalid):
        lib.batch_import([item("item.b", "Факел"), {"id": "bad", "kind": "item"}])
    assert lib.search()["total"] == 1
    assert lib.batch_import(batch[:1])["imported"] == 1


def test_filters(lib):
    lib.create(enemy("enemy.a", "Скелет-лучник", tags=["undead"], sets=["crypt"], status="research_candidate"))
    lib.create(enemy("enemy.b", "Гоблин-налётчик", subtype="goblin", role="skirmisher", setting="steampunk"))
    lib.create(item("item.a", "Свеча", sets=["crypt", "village"]))
    assert {i["id"] for i in lib.search(kind="enemy")["items"]} == {"enemy.a", "enemy.b"}
    assert [i["id"] for i in lib.search(subtype="goblin")["items"]] == ["enemy.b"]
    assert [i["id"] for i in lib.search(status="research_candidate")["items"]] == ["enemy.a"]
    assert [i["id"] for i in lib.search(tags=["undead"])["items"]] == ["enemy.a"]
    assert {i["id"] for i in lib.search(sets=["crypt"])["items"]} == {"enemy.a", "item.a"}
    assert [i["id"] for i in lib.search(setting="steampunk")["items"]] == ["enemy.b"]
    assert [i["id"] for i in lib.search(q="НАЛЕТ")["items"]] == ["enemy.b"]     # ё/е + case


def test_concurrent_create_race_two_threads(store):
    """Two writers with the same normalized name at the same moment: exactly one wins, the other gets a
    Conflict naming the winner. Run with the in-process pre-check AND with the store lock bypassed so the
    partial unique index alone has to decide."""
    for bypass in (False, True):
        lib = Library(store)
        if bypass:
            class NoLock:
                def __enter__(self): return self
                def __exit__(self, *a): return False
            lib.store = type(store)(data_dir=store.data_dir, engine=store.engine, sm=store.sm, created=False,
                                    lock=NoLock())
            lib._name_conflict = lambda db, name, except_id=None: None   # only the index may decide  # noqa: E731
            orig_translate = Library._translate
            lib._translate = lambda db, rows: orig_translate(Library(store), db, rows)  # noqa: E731
        barrier = threading.Barrier(2)
        results: list = []

        def go(i, lib=lib, bypass=bypass):
            barrier.wait()
            try:
                results.append(lib.create(item(f"item.race{int(bypass)}{i}", "Гонка " + ("Б" if bypass else "А")
                                               if i == 0 else "гонка " + ("б" if bypass else "а"))))
            except Conflict as e:
                results.append(e)

        ts = [threading.Thread(target=go, args=(i,)) for i in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        ok = [r for r in results if isinstance(r, dict)]
        bad = [r for r in results if isinstance(r, Conflict)]
        assert len(ok) == 1 and len(bad) == 1, results
        assert bad[0].params["existing"]["id"] == ok[0]["id"]
    with store.sm() as db:
        names = db.scalars(select(DefinitionRow.norm_name).where(DefinitionRow.superseded == 0)).all()
    assert len(names) == len(set(names)) == 2


def test_seed_core_absent_partial_and_conflicts(store, tmp_path):
    import json

    lib = Library(store)
    assert lib.seed_core(tmp_path / "nope")["dir_present"] is False
    core = tmp_path / "core"
    core.mkdir()
    (core / "a.json").write_text(json.dumps([item("item.c1", "Свеча"), {"id": "bad", "kind": "item"}]),
                                 encoding="utf-8")
    (core / "b.json").write_text(json.dumps({"definitions": [item("item.c2", "Факел")]}), encoding="utf-8")
    (core / "c.json").write_text("{broken", encoding="utf-8")
    lib.create(item("item.mine", "факел"))
    r = lib.seed_core(core)
    assert r["imported"] == 1 and len(r["invalid"]) == 2 and r["conflicts"][0]["existing"]["id"] == "item.mine"
    r2 = lib.seed_core(core)                     # rerun: only missing entries, nothing duplicated
    assert r2["imported"] == 0 and r2["skipped"][0]["id"] == "item.c1"


def test_seed_core_upgrades_untouched_builtin_but_never_an_owner_edit(store, tmp_path):
    """Stabilization D13: a corrected corpus entry (version 2) replaces the seeded version 1 of an untouched built-in
    definition (version 1 stays for pinned campaign versions); an entry the owner edited is never overwritten."""
    import json

    lib = Library(store)
    core = tmp_path / "core"
    core.mkdir()
    a, b = item("item.u1", "Старая свеча"), item("item.u2", "Старый факел")
    for d in (a, b):
        d["origin"] = "builtin"
    (core / "a.json").write_text(json.dumps([a, b]), encoding="utf-8")
    assert lib.seed_core(core)["imported"] == 2
    edited = lib.get("item.u2")["definition"]
    lib.update("item.u2", dict(edited, description="правка владельца"), expected_version=1)
    (core / "a.json").write_text(json.dumps([dict(a, version=2, description="исправлено"),
                                             dict(b, version=2, description="исправлено")]), encoding="utf-8")
    r = lib.seed_core(core)
    assert r["upgraded"] == ["item.u1"] and r["imported"] == 0
    assert lib.get("item.u1")["version"] == 2 and lib.get("item.u1")["definition"]["description"] == "исправлено"
    assert lib.get("item.u1", 1)["superseded"] is True
    assert lib.get("item.u2")["definition"]["description"] == "правка владельца"
    assert lib.seed_core(core)["upgraded"] == []          # idempotent
