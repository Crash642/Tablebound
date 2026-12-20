"""Re-audit of 5b9ff77 (Astra), F21: the unpacked delivery held 143 stale JS/CSS files (75.5 MiB) next to the four
of the clean Vite output — the spec took the developer's frontend/dist and the installer the reused desktop/dist.

Now desktop/build.ps1 builds into a new staging folder (Vite --outDir, PyInstaller --distpath/--workpath, Inno /O)
and desktop/stage_check.py compares the packaged client with the clean output file by file before the installer is
made. These tests drive the checker itself (as shipped, by path) on synthetic folders: stale chunks, a missing or a
changed file fail; an exact copy passes; a second build is compared with the first ignoring only PyInstaller's
build-stamped binaries. The spec reads TB_FRONTEND_DIST and refuses a folder without index.html."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _checker():
    spec = importlib.util.spec_from_file_location("stage_check", ROOT / "desktop" / "stage_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(base: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


CLEAN = {"index.html": "<html>", "favicon.svg": "<svg/>", "assets/index-AAA.js": "js", "assets/index-AAA.css": "css"}


def _bundle(tmp: Path, fe: dict[str, str]) -> Path:
    b = tmp / "dist" / "Tablebound"
    _write(b, {"Tablebound.exe": "exe", "_internal/base_library.zip": "zip"})
    _write(b / "_internal" / "frontend" / "dist", fe)
    return b


def test_f21_stale_chunks_from_an_earlier_build_fail_the_check(tmp_path):
    sc = _checker()
    _write(tmp_path / "fe", CLEAN)
    stale = dict(CLEAN, **{f"assets/index-OLD{i}.js": "old" for i in range(103)},
                 **{f"assets/index-OLD{i}.css": "old" for i in range(40)})
    problems = sc.check(_bundle(tmp_path, stale), tmp_path / "fe")
    assert len([p for p in problems if "extra:" in p]) == 143


def test_f21_an_exact_copy_is_clean_and_a_changed_or_missing_file_is_not(tmp_path):
    sc = _checker()
    _write(tmp_path / "fe", CLEAN)
    assert sc.check(_bundle(tmp_path, CLEAN), tmp_path / "fe") == []
    changed = dict(CLEAN, **{"assets/index-AAA.js": "other"})
    (tmp_path / "dist").rename(tmp_path / "dist-old")
    assert any("different: assets/index-AAA.js" in p for p in sc.check(_bundle(tmp_path, changed), tmp_path / "fe"))
    (tmp_path / "dist").rename(tmp_path / "dist-old2")
    missing = {k: v for k, v in CLEAN.items() if k != "favicon.svg"}
    assert any("missing: favicon.svg" in p for p in sc.check(_bundle(tmp_path, missing), tmp_path / "fe"))


def test_f21_a_second_build_is_compared_with_the_first(tmp_path):
    sc = _checker()
    _write(tmp_path / "fe", CLEAN)
    b = _bundle(tmp_path, CLEAN)
    first = tmp_path / "m1.json"
    assert sc.main(["--bundle", str(b), "--frontend", str(tmp_path / "fe"), "--manifest", str(first)]) == 0
    assert json.loads(first.read_text(encoding="utf-8"))["files"] == 6
    (b / "Tablebound.exe").write_text("exe rebuilt with another timestamp", encoding="utf-8")   # volatile: fine
    assert sc.main(["--bundle", str(b), "--frontend", str(tmp_path / "fe"), "--compare", str(first)]) == 0
    _write(b, {"_internal/leftover.txt": "x"})                                                  # an extra file
    assert sc.main(["--bundle", str(b), "--frontend", str(tmp_path / "fe"), "--compare", str(first)]) == 1


def test_f21_the_spec_takes_the_staged_client():
    text = (ROOT / "desktop" / "tablebound.spec").read_text(encoding="utf-8")
    assert 'os.environ.get("TB_FRONTEND_DIST")' in text and '(str(FRONTEND_DIST), "frontend/dist")' in text
    assert "index.html" in text
    iss = (ROOT / "desktop" / "installer.iss").read_text(encoding="utf-8-sig")
    assert 'Source: "{#SourceDir}\\*"' in iss
    ps = (ROOT / "desktop" / "build.ps1").read_text(encoding="utf-8")
    assert "--outDir $fe --emptyOutDir" in ps and "stage_check.py" in ps and "already exists" in ps
