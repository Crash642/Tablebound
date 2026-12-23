"""0.3.2 §5: inventory of the shipped content and a restorable archive of what nothing uses.

    python tools/content/inventory.py report  --out DIR            # inventory.json + inventory.md, changes nothing
    python tools/content/inventory.py archive --out DIR [--apply]  # candidates → zip + manifest (sha256) + trial restore;
                                                                   # --apply then removes them from backend/content
    python tools/content/inventory.py restore --archive ZIP        # puts the files back, verifying every sha256

What is traced (transitively, from the shipped JSON itself — no guessing from names):
* each campaign (``backend/content/campaigns/*``: Ведьмы. Седьмая ложка, Царство теней) — its scenes, maps, placements,
  dialogues, quests, texts, the selectable heroes (party.hero_templates → classes → equipment/abilities) and every
  definition id any of those mention, then every id THOSE definitions mention (groups → members, encounters → enemies,
  enemies → effects/abilities/loot, items → effects ...);
* the campaign media pack: map backgrounds named by the maps, voice files bound to a current text by its sha256
  (``voice_index.json``); a voice whose text changed is no longer played (it is bound by the text's hash);
* the media of an earlier edition that saves still go on with (``media/previous_edition.json`` names every one of them);
* the core library: definitions no campaign reaches are NOT archive candidates — the Workshop offers them to authors
  (a doubtful dependency stays, see ``kept_reason``).
Only files nothing reaches are archive candidates. Originals are never deleted without the archive and its verified
trial restore; user data (the data folder) is never touched — only the repository's ``backend/content``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "backend" / "content"
PACK_FILES = ("asset_manifest.json", "voice_index.json", "previous_edition.json")      # what describes a media pack
ID_RE = re.compile(r"^[a-z][a-z_]*\.[a-z0-9_\-]+(?:\.[a-z0-9_\-]+)*$")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def previous_media(mdir: Path) -> set[str]:
    """The ids an earlier edition used and the current one does not: a save, a restored backup or a transfer package of
    that edition still asks for them."""
    p = mdir / "previous_edition.json"
    return set(read(p)["media"]) if p.is_file() else set()


def defs_of(data) -> list[dict]:
    arr = data if isinstance(data, list) else data.get("definitions", [])
    return [d for d in arr if isinstance(d, dict) and "id" in d]


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


def load_all() -> dict:
    core: dict[str, dict] = {}
    for f in sorted((CONTENT / "library" / "core").glob("*.json")):
        if f.name == "manifest.json":
            continue
        for d in defs_of(read(f)):
            core[d["id"]] = d | {"_file": f.relative_to(ROOT).as_posix()}
    camps = {}
    for c in sorted((CONTENT / "campaigns").iterdir()):
        if not (c / "campaign.json").is_file():
            continue
        own = {d["id"]: d for d in defs_of(read(c / "defs.json"))} if (c / "defs.json").is_file() else {}
        maps = {m.stem: read(m) for m in sorted((c / "maps").glob("*.json"))} if (c / "maps").is_dir() else {}
        camps[c.name] = {"dir": c, "campaign": read(c / "campaign.json"), "defs": own, "maps": maps}
    return {"core": core, "campaigns": camps}


def closure(roots: set[str], defs: dict[str, dict]) -> set[str]:
    seen: set[str] = set()
    todo = [r for r in roots if r in defs]
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        for s in strings(defs[i]):
            if s in defs and s not in seen:
                todo.append(s)
    return seen


def text_sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def inventory() -> dict:
    data = load_all()
    core = data["core"]
    report: dict = {"campaigns": {}, "core_library": {}, "media": {}, "candidates": [], "kept": []}
    reached_core: set[str] = set()
    for cid, c in data["campaigns"].items():
        defs = {**core, **c["defs"]}
        camp, maps = c["campaign"], c["maps"]
        map_ids = {s.get("map_id") for s in camp.get("scenes", []) if isinstance(s, dict)}
        roots = set(strings(camp)) | {s for m in maps.values() for s in strings(m)}
        # dynamic sets: a free table (or a GM) draws from every definition tagged with one of the campaign's sets
        csets = set(camp.get("sets") or [])
        roots |= {i for i, d in defs.items() if csets & set(d.get("sets") or [])}
        used = closure(roots, defs)
        reached_core |= {u for u in used if u in core}
        heroes = (camp.get("party") or {}).get("hero_templates") or []
        own_unused = sorted(set(c["defs"]) - used)
        unused_maps = sorted(m for m, body in maps.items() if body.get("id", m) not in map_ids)
        report["campaigns"][cid] = {
            "name": camp.get("name"), "scenes": len(camp.get("scenes", [])), "maps": len(maps), "texts": len(camp.get("texts", {})),
            "selectable_heroes": heroes, "definitions_reached": len(used),
            "own_definitions": len(c["defs"]), "own_definitions_unreached": own_unused, "maps_unused": unused_maps,
        }
        # media pack
        mdir = c["dir"] / "media"
        if not mdir.is_dir():
            continue
        manifest = read(mdir / "asset_manifest.json") if (mdir / "asset_manifest.json").is_file() else {"assets": []}
        vindex = read(mdir / "voice_index.json") if (mdir / "voice_index.json").is_file() else {}
        texts = {k: v for k, v in (camp.get("texts") or {}).items() if isinstance(v, str)}
        # every text the campaign can show: its texts table plus inline dialogue/narration lines
        shas = {text_sha(v) for v in texts.values()} | {text_sha(s) for s in strings(camp) if len(s) > 20}
        # dialogue lines live in the campaign's own definitions (NPC dialogues), not in campaign.json
        shas |= {text_sha(s) for s in strings(list(c["defs"].values())) if len(s) > 20}
        # Short voiced dialogue (including one-word answers) has an explicit binding.
        short_lines = {n["audio"]: text_sha(n["text"]) for d in c["defs"].values() if d.get("kind") == "dialogue"
                       for n in d.get("nodes", []) if n.get("audio") and n.get("text")}
        listed = {a["file"]: a for a in manifest.get("assets", [])}
        map_media = {s for m in maps.values() for s in strings(m)}
        files = sorted(p.name for p in mdir.iterdir() if p.is_file() and p.name not in PACK_FILES)
        stats = {"files": len(files), "bytes": sum((mdir / f).stat().st_size for f in files), "maps": 0, "voice_current": 0, "previous": 0}
        earlier = previous_media(mdir)
        voice_by_file = {v.get("file"): (k, v) for k, v in vindex.items() if isinstance(v, dict)}
        for f in files:
            rel = (mdir / f).relative_to(ROOT).as_posix()
            a = listed.get(f)
            reason = None
            if a is None:
                reason = "not in the campaign's asset_manifest.json (never imported, never shown)"
            elif a.get("id") in earlier:
                stats["previous"] += 1
            elif a.get("kind") == "map":
                if a.get("id") in map_media:
                    stats["maps"] += 1
                else:
                    reason = "a map background no map of the campaign names"
            elif f in voice_by_file:
                key, v = voice_by_file[f]
                if v.get("text_sha") in shas or (key in short_lines and v.get("text_sha") == short_lines[key]):
                    stats["voice_current"] += 1
                else:
                    # bound by the text's sha256: the text changed or was removed → the file is never played
                    reason = f"voice «{key}»: its text no longer exists in the campaign (sha256 mismatch)"
            else:
                report["kept"].append({"path": rel, "kept_reason": f"listed asset of kind {a.get('kind')!r} with no checkable reference — kept (doubtful)"})
            if reason:
                report["candidates"].append({"path": rel, "bytes": (mdir / f).stat().st_size, "sha256": sha256(mdir / f), "reason": reason, "campaign": cid})
        report["media"][cid] = stats
    unreached_core = sorted(set(core) - reached_core)
    by_kind: dict[str, int] = {}
    for i in unreached_core:
        by_kind[core[i].get("kind", "?")] = by_kind.get(core[i].get("kind", "?"), 0) + 1
    report["core_library"] = {"definitions": len(core), "reached_by_campaigns": len(reached_core), "not_reached": len(unreached_core),
                              "not_reached_by_kind": by_kind,
                              "kept_reason": "the core library is the Workshop's offer to authors (create/clone/use); a definition no "
                                             "shipped campaign uses is not dead content — kept, not archived"}
    return report


def write_report(rep: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "inventory.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Инвентаризация поставляемого контента", ""]
    for cid, c in rep["campaigns"].items():
        lines += [f"## {c['name']} (`{cid}`)", "",
                  f"- сцен: {c['scenes']}, карт: {c['maps']}, текстов: {c['texts']}, выбираемых героев: {len(c['selectable_heroes'])}",
                  f"- определений достижимо (транзитивно): {c['definitions_reached']}; собственных: {c['own_definitions']}, из них недостижимых: {len(c['own_definitions_unreached'])}",
                  f"- неиспользуемых карт: {len(c['maps_unused'])}"]
        m = rep["media"].get(cid)
        if m:
            lines.append(f"- медиа: файлов {m['files']} ({m['bytes'] // 1024} КБ), фонов карт в работе {m['maps']}, озвучек с актуальным текстом {m['voice_current']}"
                         + (f", для сохранений прежней редакции {m['previous']}" if m["previous"] else ""))
        lines.append("")
    cl = rep["core_library"]
    lines += ["## Базовая библиотека", "", f"- определений: {cl['definitions']}, достижимы из кампаний: {cl['reached_by_campaigns']}, не достижимы: {cl['not_reached']}",
              f"- по типам: {', '.join(f'{k} {v}' for k, v in sorted(cl['not_reached_by_kind'].items()))}", f"- решение: {cl['kept_reason']}", "",
              f"## Кандидаты в архив: {len(rep['candidates'])}", ""]
    lines += [f"- `{c['path']}` — {c['reason']}" for c in rep["candidates"]] or ["- нет"]
    lines += ["", f"## Оставлено как сомнительное: {len(rep['kept'])}", ""] + ([f"- `{k['path']}` — {k['kept_reason']}" for k in rep["kept"]] or ["- нет"])
    (out / "inventory.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_archive(rep: dict, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    zpath = out / "unused-content.zip"
    manifest = {"schema": "tablebound.content_archive/1", "root": "repository", "files": rep["candidates"]}
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for c in rep["candidates"]:
            z.write(ROOT / c["path"], c["path"])
        z.writestr("archive_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    (out / "archive_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return zpath


def restore(zpath: Path, into: Path) -> list[str]:
    """Extract every archived file under `into`, verifying size and sha256; returns the problems (empty = ok)."""
    problems = []
    with zipfile.ZipFile(zpath) as z:
        manifest = json.loads(z.read("archive_manifest.json"))
        for f in manifest["files"]:
            target = (into / f["path"]).resolve()
            if into.resolve() not in target.parents:
                problems.append(f"unsafe path {f['path']}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(f["path"]))
            if sha256(target) != f["sha256"] or target.stat().st_size != f["bytes"]:
                problems.append(f"hash mismatch {f['path']}")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["report", "archive", "restore"])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "restore":
        probs = restore(a.archive, ROOT)
        print("\n".join(probs) or "restored, all sha256 verified")
        return 1 if probs else 0
    rep = inventory()
    write_report(rep, a.out)
    print(f"candidates: {len(rep['candidates'])}, kept as doubtful: {len(rep['kept'])}")
    if a.cmd == "archive" and rep["candidates"]:
        z = make_archive(rep, a.out)
        with tempfile.TemporaryDirectory() as tmp:
            probs = restore(z, Path(tmp))
        print(f"archive: {z}; trial restore: {'OK' if not probs else probs}")
        if probs:
            return 1
        if a.apply:
            for c in rep["candidates"]:
                (ROOT / c["path"]).unlink()
            print(f"removed {len(rep['candidates'])} files from backend/content (restorable from {z})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
