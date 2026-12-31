"""F21 (re-audit of 5b9ff77): the packaged client must hold exactly the clean Vite output — no stale JS/CSS from
earlier builds (the audit found 143 extra files, 75.5 MiB, in desktop/dist/Tablebound/_internal/frontend/dist).

    python desktop/stage_check.py --bundle <stage>/dist/Tablebound --frontend <stage>/frontend-dist
                                  [--content backend/content] [--stage tools/scene/stage] [--sound <folder>]
                                  [--manifest out.json] [--compare earlier.json]

* the bundle's ``_internal/frontend/dist`` must equal ``--frontend`` file by file (names and SHA-256): any extra,
  missing or different file fails;
* ``--content``: the bundle's ``_internal/content`` must hold exactly the git-tracked files of that folder (F14);
* ``--stage``: ``_internal/stage`` must hold the scene tables of every campaign of that folder, byte for byte;
* ``--sound``: ``_internal/sound`` must be the active version of that folder: its list and exactly the files the list names, whole.
  Without ``--sound`` the bundle must hold no sound at all;
* ``--manifest`` writes every file of the bundle (path, size, SHA-256) — the delivery's exact list;
* ``--compare`` checks a second consecutive build against an earlier manifest: the same file list, and the same bytes
  for everything except the PyInstaller-built executables and archives (which embed build metadata).
Exit code 0 = clean; 1 = a difference (printed). Never deletes anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

# files PyInstaller regenerates with build-specific bytes (timestamps / paths); compared by presence only
VOLATILE_SUFFIXES = (".exe", ".pyz", ".pkg", ".toc")
VOLATILE_NAMES = ("base_library.zip",)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(root: Path) -> dict[str, dict]:
    out = {}
    for f in sorted(root.rglob("*")):
        if f.is_file():
            out[f.relative_to(root).as_posix()] = {"size": f.stat().st_size, "sha256": sha256(f)}
    return out


def diff(expected: dict[str, dict], actual: dict[str, dict], volatile=lambda rel: False) -> list[str]:
    problems = []
    for rel in sorted(set(actual) - set(expected)):
        problems.append(f"extra: {rel} ({actual[rel]['size']} bytes)")
    for rel in sorted(set(expected) - set(actual)):
        problems.append(f"missing: {rel}")
    for rel in sorted(set(expected) & set(actual)):
        if not volatile(rel) and expected[rel]["sha256"] != actual[rel]["sha256"]:
            problems.append(f"different: {rel}")
    return problems


def is_volatile(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.endswith(VOLATILE_SUFFIXES) or name in VOLATILE_NAMES


def tracked(folder: Path) -> set[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--", "."], cwd=folder, capture_output=True, check=True)
    return {x for x in out.stdout.decode("utf-8").split("\0") if x}


STAGE_FILES = ("stage.json", "looks.json", "sounds.json")


def sound_files(folder: Path) -> dict[str, dict]:
    """What a build has to bring of the finished sound: the pointer, the list of the active version, the files the list names."""
    pack = json.loads((folder / "active.json").read_text(encoding="utf-8"))["pack"]
    home = folder / "packs" / pack
    names = {f["sha"] for f in json.loads((home / "pack.json").read_text(encoding="utf-8"))["files"].values()}
    out = {r: {"size": p.stat().st_size, "sha256": sha256(p)}
           for r, p in {"active.json": folder / "active.json", f"packs/{pack}/pack.json": home / "pack.json"}.items()}
    # a file is named by its own fingerprint: the name says what has to be inside
    return out | {f"packs/{pack}/files/{h}.wav": {"size": (home / "files" / f"{h}.wav").stat().st_size, "sha256": h} for h in names}


def check(bundle: Path, frontend: Path, content: Path | None = None, stage: Path | None = None, sound: Path | None = None) -> list[str]:
    problems: list[str] = []
    internal = bundle / "_internal"
    shipped_fe = internal / "frontend" / "dist"
    if not shipped_fe.is_dir():
        return [f"missing: {shipped_fe}"]
    problems += [f"frontend {p}" for p in diff(manifest(frontend), manifest(shipped_fe))]
    if content is not None:
        shipped = {k for k in manifest(internal / "content")}
        want = tracked(content)
        problems += [f"content extra: {x}" for x in sorted(shipped - want)]
        problems += [f"content missing: {x}" for x in sorted(want - shipped)]
    if stage is not None:
        want = {f"{d.name}/{n}": {"size": (d / n).stat().st_size, "sha256": sha256(d / n)}
                for d in sorted(stage.iterdir()) if (d / "stage.json").is_file() for n in STAGE_FILES if (d / n).is_file()}
        problems += [f"stage {p}" for p in diff(want, manifest(internal / "stage"))]
        problems += [f"sound {p}" for p in diff(sound_files(sound) if sound else {}, manifest(internal / "sound"))]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--frontend", type=Path, required=True)
    ap.add_argument("--content", type=Path)
    ap.add_argument("--stage", type=Path)
    ap.add_argument("--sound", type=Path)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--compare", type=Path)
    a = ap.parse_args(argv)
    problems = check(a.bundle, a.frontend, a.content, a.stage, a.sound)
    m = manifest(a.bundle)
    if a.manifest:
        a.manifest.write_text(json.dumps({"files": len(m), "bytes": sum(v["size"] for v in m.values()), "manifest": m},
                                         ensure_ascii=False, indent=1), encoding="utf-8")
    if a.compare:
        earlier = json.loads(a.compare.read_text(encoding="utf-8"))["manifest"]
        problems += [f"vs earlier build {p}" for p in diff(earlier, m, is_volatile)]
    fe = manifest(a.frontend)
    print(f"bundle files: {len(m)}, bytes: {sum(v['size'] for v in m.values())}; clean frontend files: {len(fe)}")
    for p in problems:
        print(p)
    print("CLEAN" if not problems else f"NOT CLEAN: {len(problems)} difference(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
