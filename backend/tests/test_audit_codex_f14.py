"""Audit F14: the installer must ship what Git ships — no tool caches (.ruff_cache, __pycache__, .pytest_cache…)
that a local run leaves inside backend/content. The PyInstaller spec's `content_files` is exercised as it is
(read from desktop/tablebound.spec, not copied), on a synthetic folder and on the real content folder."""
import ast
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "desktop" / "tablebound.spec"


def _content_files():
    tree = ast.parse(SPEC.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "content_files")
    ns: dict = {"Path": Path}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(SPEC), "exec"), ns)
    return ns["content_files"]


def test_f14_tool_caches_never_reach_the_package(tmp_path):
    src = tmp_path / "content"
    for rel in ("campaigns/w/campaign.json", "campaigns/w/media/a.ogg", "corpus/x.json",
                "campaigns/w/.ruff_cache/0.1/cache", "campaigns/w/.ruff_cache/.gitignore", "campaigns/w/__pycache__/m.pyc",
                ".pytest_cache/v/cache/lastfailed", "corpus/.hidden.json"):
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    shipped = {Path(f).relative_to(src).as_posix() for f, _ in _content_files()(src, "content")}
    assert shipped == {"campaigns/w/campaign.json", "campaigns/w/media/a.ogg", "corpus/x.json"}
    # each file lands in the bundle folder that mirrors its place under content/
    dests = {Path(f).relative_to(src).as_posix(): Path(d).as_posix() for f, d in _content_files()(src, "content")}
    assert dests["campaigns/w/media/a.ogg"] == "content/campaigns/w/media"


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not available")
def test_f14_real_content_folder_ships_exactly_the_tracked_files():
    src = ROOT / "backend" / "content"
    r = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "backend/content"],
                       capture_output=True, check=False)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    tracked = {Path(p).relative_to("backend/content").as_posix() for p in r.stdout.decode("utf-8").split("\0") if p}
    tracked = {t for t in tracked if (src / t).is_file()}       # a file deleted locally but not yet committed
    shipped = {Path(f).relative_to(src).as_posix() for f, _ in _content_files()(src, "content")}
    assert not [s for s in shipped if any(p.startswith(".") or p == "__pycache__" for p in Path(s).parts)]
    assert shipped == tracked, {"shipped_not_tracked": sorted(shipped - tracked)[:20],
                                "tracked_not_shipped": sorted(tracked - shipped)[:20]}
