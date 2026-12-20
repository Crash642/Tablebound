"""tools/llm without a model: generated-content checks, the SVG allow-list, the file queue (idempotent submit,
dependencies, crash recovery, attempts with feedback) and the adaptation plan checks."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.game.builtin_campaigns import core_catalog, core_definitions, load_builtin  # noqa: E402
from tools.llm import checks, jobs, pipeline, svg  # noqa: E402

AXE = next(d for d in core_definitions() if d["id"] == "weapon.axe.base")


def _axe(**attack) -> dict:
    d = copy.deepcopy(AXE)
    d.update(id="t.weapon.axe", name="Топор лесоруба", origin="ai", status="supported")
    d["attack"].update(attack)
    return d


def codes(probs) -> set[str]:
    return {p.code for p in checks.errors(probs)}


def test_hand_written_campaign_content_passes_the_generated_content_checks():
    b = load_builtin("millers_letter")
    _, probs = checks.check_definitions(b.defs, core_catalog())
    # the only finding is a real gap of the older content (NPCs written before flavor became mandatory)
    assert codes(probs) <= {"no_flavor"}, [p.as_dict() for p in checks.errors(probs)]


def test_checks_reject_what_a_model_typically_gets_wrong():
    cat = core_catalog()
    assert not codes(checks.check_definitions([_axe()], cat, prefix="t.")[1])
    assert "balance" in codes(checks.check_definitions([_axe(damage=15)], cat)[1])
    assert "id_prefix" in codes(checks.check_definitions([_axe()], cat, prefix="x.")[1])
    assert "id_exists" in codes(checks.check_definitions([dict(_axe(), id="weapon.axe.base")], cat)[1])
    assert "name_taken" in codes(checks.check_definitions([dict(_axe(), name="Боевой топор")], cat)[1])
    bad = _axe(on_hit=[{"effect": "effect.made.up", "chance": 1.0}])
    assert codes(checks.check_definitions([bad], cat)[1]) & {"unknown_ref", "schema"}
    assert "flavor_numbers" in codes(checks.check_definitions([dict(_axe(), flavor="Топор на 5 урона.")], cat)[1])
    latin = checks.text_problems("x", "name", "Старый axe of doom")
    assert latin and latin[0].level == "error"


def test_svg_allow_list():
    ok = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="20" fill="#8b5a2b"/></svg>'
    assert svg.check(ok, view_box="0 0 24 24")[1] == []
    for bad in ('<svg viewBox="0 0 24 24"><script>alert(1)</script></svg>',
                '<svg viewBox="0 0 24 24"><rect onclick="x()" width="1" height="1"/></svg>',
                '<svg viewBox="0 0 24 24"><use href="http://example.com/a.svg#x"/></svg>',
                '<svg viewBox="0 0 32 32"><rect width="1" height="1"/></svg>'):
        assert svg.check(bad, view_box="0 0 24 24")[1], bad


@jobs.handler("test_counter")
class _Counter(jobs.Handler):
    """Non-LLM handler: fails until the n-th attempt, sees the previous attempts on the job."""
    llm = False

    def run(self, job, q):
        n = len(job["attempts"]) + 1
        if n < job["params"]["succeed_on"]:
            return None, [{"level": "error", "code": "x", "where": "w", "message": f"attempt {n}"}]
        return {"n": n}, []


def test_queue_is_idempotent_dependency_aware_and_recovers(tmp_path):
    q = jobs.Queue(tmp_path)
    a = q.submit("a", "test_counter", {"succeed_on": 2})
    assert q.submit("a", "test_counter", {"succeed_on": 2})["created"] == a["created"]      # resubmit = same job
    with pytest.raises(ValueError):
        q.submit("a", "test_counter", {"succeed_on": 3})                                       # never silently replaced
    q.submit("b", "test_counter", {"succeed_on": 1}, deps=["a"])
    q.submit("c", "test_counter", {"succeed_on": 9}, max_attempts=2)
    q.submit("d", "test_counter", {"succeed_on": 1}, deps=["c"])
    assert q.next_ready(None)["id"] == "a"
    done = jobs.process(q.get("a"), q)
    assert done["status"] == "done" and len(done["attempts"]) == 2 and done["first_try"] is False
    assert jobs.result(q, "a") == {"n": 2}
    assert jobs.process(q.get("c"), q)["status"] == "failed"
    assert q.next_ready(None)["id"] == "b"
    assert q.get("d")["status"] == "cancelled"                                                  # its dependency failed
    b = q.get("b")
    b["status"] = "running"                                                                     # a worker died mid-job
    q.put(b)
    assert q.recover() == ["b"] and q.get("b")["status"] == "pending"


def _plan(**over) -> dict:
    p = {"title": "Пропавшая грамота", "premise": "Казак ищет потерянную шапку с грамотой.",
         "description": "Короткое приключение.",
         "scenes": [
             {"id": "fair", "name": "Ярмарка", "role": "start", "look": "Шум", "size": "small", "intro": "Шумит ярмарка.",
              "objects": [{"id": "witch", "def": "t.npc.witch", "what": "Старуха"}]},
             {"id": "forest", "name": "Лес", "role": "story", "look": "Тьма", "size": "small", "intro": "Тёмный лес.",
              "objects": [{"id": "hat", "def": "t.obj.hat", "what": "Шапка"}]},
             {"id": "home", "name": "Дом", "role": "terminal", "look": "Хата", "size": "small", "intro": "Родная хата.",
              "objects": []}],
         "transitions": [{"from": "fair", "to": "forest", "requires": "none", "value": ""},
                         {"from": "forest", "to": "home", "requires": "quest_done", "value": "t.quest.hat"}],
         "defs": [{"id": "t.npc.witch", "kind": "npc", "name": "Ведьма", "purpose": "даёт задание", "links": ["t.dlg.witch"]},
                  {"id": "t.dlg.witch", "kind": "dialogue", "name": "Разговор", "purpose": "", "links": ["t.quest.hat"]},
                  {"id": "t.quest.hat", "kind": "quest", "name": "Шапка", "purpose": "найти шапку", "links": ["t.obj.hat"]},
                  {"id": "t.obj.hat", "kind": "world_object", "name": "Шапка", "purpose": "взять", "links": []}],
         "main_quest": "t.quest.hat"}
    p.update(over)
    return p


def test_adaptation_plan_checks():
    job = {"params": {"prefix": "t.", "campaign": "x"}}
    assert pipeline.acc_structure(job, None, _plan()) == []
    p = _plan()
    p["scenes"][2]["role"] = "story"                                     # no finale
    p["transitions"].pop(0)                                              # the forest is unreachable
    p["defs"][0]["links"] = []                                           # an NPC without a dialogue
    msgs = " ".join(x["message"] for x in pipeline.acc_structure(job, None, p))
    assert "terminal" in msgs and "не ведёт ни один переход" in msgs and "диалог" in msgs
    p = _plan()
    p["transitions"][0].update(requires="quest_done", value="t.quest.hat")   # the main quest is needed too early
    p["scenes"][1]["objects"] = []                                          # and its target is nowhere
    msgs = " ".join(x["message"] for x in pipeline.acc_structure(job, None, p))
    assert "открывает только переход в финал" in msgs and "нигде не появляется" in msgs


def test_source_is_cut_at_paragraphs():
    text = "\n\n".join(("Абзац номер %d. " % i) * 40 for i in range(12))
    parts = pipeline.chunks(text, size=2000)
    assert len(parts) > 1 and all(len(p) <= 2000 for p in parts)
    assert "".join(parts).replace(" ", "").replace("\n", "") == text.replace(" ", "").replace("\n", "")


def test_map_mask_is_built_by_code_and_sealed():
    from tools.llm import tasks
    mask = tasks.build_mask(8, 6, [{"x": 3, "y": 1, "w": 1, "h": 4, "what": "стена"}, {"x": 6, "y": 1, "w": 1, "h": 1, "what": ""}])
    assert mask[0] == "########" and all(r[0] == r[-1] == "#" for r in mask) and mask[1][3] == "#"
    pocket = ["#####", "#.#.#", "#####"]
    assert tasks.seal(pocket, (1, 1)) == ["#####", "#.###", "#####"]       # unreachable floor becomes wall


def test_map_reach_does_not_cut_wall_corners():
    from tools.llm import tasks
    mask = ["#####",
            "#.###",
            "##..#",
            "#####"]
    assert tasks._bfs(mask, (1, 1)) == {(1, 1)}                 # (1,1)->(2,2) would cut the corner of two walls
    open_corner = ["#####", "#..##", "##..#", "#####"]
    assert (3, 2) in tasks._bfs(open_corner, (1, 1))            # one open orthogonal cell lets the step through


def test_orphan_quests_and_encounters_get_a_scene_entry_trigger():
    plan = {"scenes": [{"id": "a", "role": "start", "chapter": "c1"}, {"id": "b", "role": "encounter", "chapter": "c1"}],
            "transitions": [{"from": "a", "to": "b", "requires": "quest_done", "value": "t.q.talk"}],
            "defs": [{"id": "t.enc.rats", "chapter": "c1"}]}
    defs = [{"id": "t.q.talk", "kind": "quest", "activation": "trigger", "objective": {"type": "dialogue", "target": "t.dlg.x"}},
            {"id": "t.q.rats", "kind": "quest", "activation": "trigger", "objective": {"type": "defeat", "target": "t.enemy.rat"}},
            {"id": "t.q.given", "kind": "quest", "activation": "trigger", "objective": {}},
            {"id": "t.dlg.x", "kind": "dialogue", "options": [{"ops": [{"op": "start_quest", "quest": "t.q.given"}]}]},
            {"id": "t.enc.rats", "kind": "encounter", "members": [{"ref": "t.enemy.rat", "count": 2}]}]
    scenes = [{"id": "a", "placements": []}, {"id": "b", "placements": []}]
    pipeline._spawn_orphan_encounters(defs, scenes, plan)
    pipeline._give_orphan_quests(defs, scenes, plan)
    ops = {s["id"]: [t["ops"][0] for t in s.get("triggers", [])] for s in scenes}
    assert {"op": "start_quest", "quest": "t.q.talk"} in ops["a"]                 # the scene its passage leaves
    assert {"op": "spawn_encounter", "encounter": "t.enc.rats"} in ops["b"]       # the chapter's encounter scene
    assert {"op": "start_quest", "quest": "t.q.rats"} in ops["b"]                 # where its target comes from
    assert not any(o.get("quest") == "t.q.given" for v in ops.values() for o in v)  # a dialogue already gives it


def test_map_objects_in_walls_are_settled_on_reachable_floor():
    from tools.llm import tasks
    mask = tasks.build_mask(10, 7, [{"x": 4, "y": 2, "w": 2, "h": 2, "what": "помост"}])
    points = [{"id": "entry", "kind": "entry", "cell": {"x": 1, "y": 5}}, {"id": "out", "kind": "exit", "cell": {"x": 4, "y": 2}}]
    objects = [{"id": "throne", "cell": {"x": 5, "y": 3}}, {"id": "king", "cell": {"x": 5, "y": 3}}, {"id": "cup", "cell": {"x": 8, "y": 5}}]
    warn = tasks.settle(mask, points, objects, "m")
    cells = [(x["cell"]["x"], x["cell"]["y"]) for x in points + objects]
    assert len(set(cells)) == len(cells) and all(mask[y][x] == "." for x, y in cells)
    assert objects[2]["cell"] == {"x": 8, "y": 5}                           # a good cell is not touched
    assert [w["level"] for w in warn] == ["warning"] * 3                    # exit, throne and the duplicate king
    walled = [{"id": "entry", "kind": "entry", "cell": {"x": 4, "y": 2}}]
    assert tasks.settle(mask, walled, [], "m") == [] and walled[0]["cell"] == {"x": 4, "y": 2}


def test_map_picture_is_composed_on_the_game_grid():
    from tools.llm import tasks
    m = {"grid": {"cols": 3, "rows": 2}, "blocked": ["#..", "..#"],
         "points": [{"id": "entry", "kind": "entry", "cell": {"x": 1, "y": 0}}], "objects": [{"id": "fire", "cell": {"x": 0, "y": 1}}]}
    tile = '<defs><linearGradient id="g"/></defs><rect width="32" height="32" fill="url(#g)"/>'
    code = tasks.compose_map(m, {"floor": tile, "floor_alt": tile, "wall": tile, "entry": tile, "exit": tile,
                                 "objects": [{"id": "fire", "svg": tile}]})
    assert code.count('href="#t_wall"') == 2 and code.count('href="#t_floor') == 4
    assert 'id="o_fire_g"' in code and 'url(#o_fire_g)' in code and 'id="t_wall_g"' in code   # ids do not collide
    assert svg.check(code, view_box="0 0 96 64", max_bytes=99999, max_elements=999)[1] == []


@jobs.handler("test_interrupted")
class _Interrupted(jobs.Handler):
    llm = False

    def run(self, job, q):
        from tools.llm import client
        if (q.root / "STOP_NOW").exists():
            raise client.Cancelled()
        return {"ok": True}, []


def test_stop_now_interrupts_but_cancel_ends(tmp_path):
    q = jobs.Queue(tmp_path)
    q.submit("x", "test_interrupted", {}, max_attempts=1)
    (tmp_path / "STOP_NOW").write_text("1")
    j = jobs.process(q.get("x"), q)
    assert j["status"] == "pending" and j["attempts"][-1]["outcome"] == "interrupted"
    (tmp_path / "STOP_NOW").unlink()
    j = jobs.process(q.get("x"), q)                   # the interrupted attempt does not use up max_attempts
    assert j["status"] == "done"
    q.submit("y", "test_interrupted", {})
    (tmp_path / "cancel").mkdir()
    (tmp_path / "cancel" / "y").write_text("1")
    (tmp_path / "STOP_NOW").write_text("1")
    assert jobs.process(q.get("y"), q)["status"] == "cancelled"


def test_svg_repeated_attribute_keeps_the_first_and_still_checks_safety():
    frag = svg.fragment('rect x="1" fill="#a" y="2" fill="#b" onload="x()"/>')
    assert frag.startswith("<rect") and frag.count("fill=") == 1 and 'fill="#a"' in frag
    _, probs = svg.check(f'<svg xmlns="{svg.SVG_NS}" viewBox="0 0 8 8">{frag}</svg>', view_box="0 0 8 8")
    assert [p["code"] for p in probs if p["code"] == "svg_parse"] == []
    assert any("onload" in p["message"] for p in probs)          # the allow-list still refuses the handler


def test_voice_ab_variants_keep_the_source_and_use_only_silero_markup(tmp_path):
    """U10: every A/B variant reads the real campaign text (kept apart from the markup), with Silero's own stress
    marks and SSML subset only; the pack never writes into the campaigns."""
    import re
    from tools.llm import voice
    items = voice.ab_items(tmp_path)
    frags = {i["fragment"] for i in items}
    assert frags == {"mystic", "npc", "check", "warning"}
    for i in items:
        assert i["source_text"] and str(tmp_path) in i["job"]["out"]
        for m in i["markup"]:
            tags = set(re.findall(r"</?([a-z]+)", m))
            assert tags <= {"speak", "p", "s", "break", "prosody"}, tags
    warn = {i["variant"]: i for i in items if i["fragment"] == "warning"}
    assert any("зам+ок" in m for m in warn["D_stress"]["markup"]) and not any("зам+ок" in m for m in warn["A_shipped"]["markup"])
    assert {i["speaker"] for i in items if i["fragment"] == "npc"} == {"aidar", "kseniya"}


def test_f13_editor_pass_records_the_measured_request_time(monkeypatch):
    """Audit F13: the editor pass logged `seconds` from an attribute the client never sets, so every batch said 0;
    the client measures `wall_s`, and that is what the report must carry."""
    from tools.llm import client, rework

    def chat(*_a, **_k):
        ans = client.Answer(content='{"findings": []}')
        ans.wall_s = 12.34
        return ans

    monkeypatch.setattr(client, "chat", chat)
    out = rework.polish("shadow_kingdom", budget=10**9)       # one batch
    assert [b["seconds"] for b in out["batches"]] == [12.3]
