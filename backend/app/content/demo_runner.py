"""One-command demo of the night-slice verticals on a CLEAN temporary data dir (no model).

    cd backend && .venv/Scripts/python -m app.content.demo_runner --out <dir>

Runs the real app in-process (no ports, no child servers; the only child processes are the image
decoder during import), records every request/response that matters into <out>/demo_transcript.json
and a short <out>/demo_summary.md, restarts the backend between steps where the spec asks for a
restart, and exits 0 only if every expectation held. The user's data directory is never used.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

FV, SS = "demo.fantasy_village", "demo.scifi_station"


class Demo:
    def __init__(self, out: Path, data: Path):
        self.out, self.data = out, data
        self.log: list[dict[str, Any]] = []
        self.failures: list[str] = []
        self.c = None

    def start(self):
        from fastapi.testclient import TestClient
        from app.main import create_app
        if self.c is not None:
            self.c.__exit__(None, None, None)
        self.app = create_app(self.data)
        self.c = TestClient(self.app, base_url="http://127.0.0.1")
        self.c.__enter__()
        self.note("backend (re)started on the demo data dir")

    def note(self, text: str, **kw):
        self.log.append({"note": text, **kw})

    def req(self, method: str, url: str, body: Any = None, expect: int | None = 200, label: str = "") -> Any:
        r = getattr(self.c, method)(url, **({"json": body} if body is not None else {}))
        try:
            data = r.json()
        except ValueError:
            data = {"bytes": len(r.content), "content_type": r.headers.get("content-type")}
        self.log.append({"step": label, "request": f"{method.upper()} {url}", "body": body, "status": r.status_code,
                         "response": data})
        if expect is not None and r.status_code != expect:
            self.failures.append(f"{label}: HTTP {r.status_code} (want {expect})")
        return data

    def cmd(self, sid: str, type_: str, payload: dict, observed: bool = True, label: str = "") -> dict:
        rev = self.c.get(f"/api/sessions/{sid}/state").json()["revision"]
        body = {"command_id": uuid.uuid4().hex, "type": type_, "payload": payload}
        if observed:
            body["expected_revision"] = rev
        return self.req("post", f"/api/sessions/{sid}/commands", body, label=label or type_)

    def check(self, ok: bool, what: str):
        self.log.append({"check": what, "ok": bool(ok)})
        if not ok:
            self.failures.append(what)

    def state(self, sid: str) -> dict:
        return self.c.get(f"/api/sessions/{sid}/state").json()


PRIORITY = ["talk", "search", "open", "try", "next", "go0"]


def play_to_end(d: Demo, sid: str, limit: int = 200) -> dict:
    for _ in range(limit):
        st = d.state(sid)
        adv = st["adventure"]
        if adv["status"] == "ended":
            return adv
        if adv["status"] == "defeated":
            d.cmd(sid, "adv.recover", {})
            continue
        ids = [x["id"] for x in d.c.get(f"/api/sessions/{sid}/player-state").json()["adventure"]["choices"]]
        cid = next(p for p in PRIORITY if p in ids)
        hero = next(h for h, hs in adv["heroes"].items() if hs["hp"] > 0)
        d.cmd(sid, "adv.choose", {"node_id": adv["node_id"], "choice_id": cid, "hero_id": hero})
    return d.state(sid)["adventure"]


def run(out: Path, data: Path) -> int:
    from app.library import importer
    from app.library.fixtures import WORLDS, build_pack
    d = Demo(out, data)
    d.start()
    # N1 — import two procedural packs through the real importer
    for w in WORLDS:
        pid, ver, new = importer.import_pack(d.app.state.library, build_pack(out / "packs_src", w))
        d.note("import", pack=pid, version=ver, new=new)
    found = d.req("get", "/api/library/search?category=map&context=fantasy.kingdom.village", label="N1 search")
    d.check({a["pack"] for a in found["assets"]} == {FV}, "N1: fantasy search returns only fantasy maps")
    # N3 — sets
    fantasy = {"format": "tb.tableset@1", "title": "Деревня", "context": "fantasy.kingdom.village",
               "maps": [f"{FV}:map.square", f"{FV}:map.cellar"], "entities": [f"{FV}:npc.elder", f"{FV}:npc.wolf"]}
    scifi = {"format": "tb.tableset@1", "title": "Станция", "context": "scifi.orbit.station",
             "maps": [f"{SS}:map.dock"], "entities": [f"{SS}:npc.drone"]}
    fs = d.req("post", "/api/tablesets", {"doc": fantasy}, label="N3 create fantasy set")["id"]
    ss = d.req("post", "/api/tablesets", {"doc": scifi}, label="N3 create scifi set")["id"]
    mixed = d.req("post", "/api/tablesets", {"doc": {**fantasy, "maps": fantasy["maps"] + [f"{SS}:map.dock"]}},
                  label="N3 mixed set (draft keeps problems)")
    d.check(any(p["code"] == "out_of_context" for p in mixed["problems"]), "N3: mixing worlds is reported")
    d.req("post", f"/api/tablesets/{mixed['id']}/publish", expect=422, label="N3 publish mixed set refused")
    d.req("post", f"/api/tablesets/{fs}/publish", label="N3 publish fantasy v1")
    d.req("post", f"/api/tablesets/{ss}/publish", label="N3 publish scifi v1")
    camp = d.req("post", f"/api/tablesets/{fs}/start", {"name": "Вечер в деревне", "version": 1},
                 label="N3 start fantasy campaign")["id"]
    st = d.state(camp)
    scene = next(iter(st["scenes"]))
    r = d.cmd(camp, "token.create", {"scene_id": scene, "token": {"label": "Волк", "pos_map_px": {"x": 250, "y": 250},
                                                                  "entity_ref": f"{FV}:npc.wolf"}}, False,
              "N3 token from the set")
    d.check(r["status"] == "committed", "N3: entity of the set placed")
    r = d.cmd(camp, "scene.create", {"name": "Док", "library_ref": f"{SS}:map.dock"}, False, "N3 sci-fi map refused")
    d.check(r["status"] == "rejected" and r["error"]["code"] == "not_in_set", "N3: sci-fi map refused by server")
    r = d.cmd(camp, "token.create", {"scene_id": scene, "token": {"pos_map_px": {"x": 1, "y": 1},
                                                                  "entity_ref": f"{SS}:npc.drone"}}, False,
              "N3 sci-fi entity refused")
    d.check(r["error"]["code"] == "not_in_set", "N3: sci-fi entity refused by server")
    save = d.cmd(camp, "save.write", {"kind": "manual", "slot": 1}, False, "N3 save")["data"]["save"]["id"]
    d.req("put", f"/api/tablesets/{fs}", {"doc": {**fantasy, "maps": fantasy["maps"] + [f"{FV}:map.forest"]}},
          label="N3 edit set")
    d.req("post", f"/api/tablesets/{fs}/publish", label="N3 publish fantasy v2")
    d.start()
    st = d.state(camp)
    d.check(st["content_lock"]["source"] == f"tableset:{fs}@1", "N3: after restart the campaign is still on set v1")
    r = d.cmd(camp, "save.load", {"save_id": save}, True, "N3 load after restart")
    d.check(r["status"] == "committed", "N3: save loaded after restart")
    # N4 — author a scenario
    from app.content.samples import cellar_doc  # the same document the tests use
    bad = cellar_doc()
    bad["heroes"] = bad["heroes"][:1]
    dr = d.req("post", "/api/authoring/scenarios", {"doc": bad}, label="N4 incomplete draft")
    d.check(bool(dr["problems"]), "N4: incomplete draft stored with problems")
    d.req("post", f"/api/authoring/scenarios/{dr['id']}/publish", expect=422, label="N4 publish refused")
    d.req("put", f"/api/authoring/scenarios/{dr['id']}", {"doc": cellar_doc()}, label="N4 fixed draft")
    pub = d.req("post", f"/api/authoring/scenarios/{dr['id']}/publish", label="N4 publish")
    adv = d.req("post", "/api/campaigns", {"name": "Погреб", "template": "adventure", "scenario": pub["scenario_id"],
                                           "mode": "free", "show_table": True}, label="N4 start")["id"]
    for ch, hero in (("talk", "hero_ranger"), ("next", "hero_ranger"), ("open", "hero_healer")):
        d.cmd(adv, "adv.choose", {"node_id": d.state(adv)["adventure"]["node_id"], "choice_id": ch, "hero_id": hero})
    d.cmd(adv, "adv.save", {"slot": 1}, False, "N4 save in the cellar")
    d.start()
    end = play_to_end(d, adv)
    d.check(end["status"] == "ended" and end["ending"] == "end", "N4: authored adventure reached its ending")
    r = d.cmd(adv, "adv.load", {"slot": 1}, True, "N4 restore save")
    d.check(d.state(adv)["adventure"]["node_id"] == "cellar", "N4: save from before the restart restored")
    # N5 — generator and blind
    gen = {"context": "scifi.orbit.station", "length": 5}
    pv = d.req("post", "/api/generator/preview", {"request": gen, "seeds": [1, 2, 3]}, label="N5 preview 3 seeds")
    d.check(all(v["ok"] for v in pv["variants"]) and len({json.dumps(v["summary"]) for v in pv["variants"]}) == 3,
            "N5: three valid, different variants")
    bad_gen = d.req("post", "/api/generator/blind", {"doc": {"context": "fantasy.desert", "length": 4}}, expect=422,
                    label="N5 impossible request")
    d.check(bad_gen["problems"][0]["code"] == "no_maps", "N5: impossible request refused with a reason")
    blind = d.req("post", "/api/generator/blind", {"doc": {**gen, "seed": 5}}, label="N5 blind start")
    d.check(set(blind) == {"campaign_id", "draft_id", "public"}, "N5: blind response is spoiler-free")
    bst = d.state(blind["campaign_id"])
    d.check(bst.get("blind") is True and len(bst["scenes"]) <= 1, "N5: GM view of the blind campaign hides the rest")
    d.req("get", f"/api/authoring/scenarios/{blind['draft_id']}", expect=403, label="N5 author view closed")
    end = play_to_end(d, blind["campaign_id"])
    d.check(end["status"] == "ended", "N5: generated adventure played to an ending")
    d.req("post", f"/api/authoring/scenarios/{blind['draft_id']}/reveal", {"confirm": True}, label="N5 reveal")
    # N6 — model off: the feature says so, nothing else changes
    off = d.req("post", "/api/ai/draft", {"doc": {"context": "fantasy.kingdom.village"}}, expect=409,
                label="N6 model not configured")
    d.check(off["error"]["code"] == "ai_disabled", "N6: without a runtime the AI path is disabled")
    d.c.__exit__(None, None, None)
    (out / "demo_transcript.json").write_text(json.dumps(d.log, ensure_ascii=False, indent=1), encoding="utf-8")
    checks = [x for x in d.log if "check" in x]
    lines = [f"# Demo run — {'OK' if not d.failures else 'FAILED'}", "",
             f"Checks: {sum(x['ok'] for x in checks)}/{len(checks)} passed.", ""]
    lines += [f"- {'✔' if x['ok'] else '✘'} {x['check']}" for x in checks]
    (out / "demo_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if not d.failures else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.content.demo_runner")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # redirected output on Windows is cp1251 by default
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tablebound-demo-") as tmp:
        return run(a.out, Path(tmp) / "data")


if __name__ == "__main__":
    sys.exit(main())
