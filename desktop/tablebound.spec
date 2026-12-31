# PyInstaller spec of the desktop build (ADR-0010). Build: desktop/build.ps1.
# One folder (onedir): starts faster than onefile and is what the installer ships.
import json
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32 import versioninfo as vi

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)
# Use the same product version for Windows Explorer and the frontend package.
version = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
numbers = (*map(int, version.split(".")), 0)
win_version = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        vi.StringFileInfo([vi.StringTable("040904B0", [
            vi.StringStruct("ProductName", "Tablebound"),
            vi.StringStruct("FileDescription", "Tablebound"),
            vi.StringStruct("OriginalFilename", "Tablebound.exe"),
            vi.StringStruct("FileVersion", version),
            vi.StringStruct("ProductVersion", version),
        ])]),
        vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])]),
    ],
)

# collect_submodules("app") imports the package: without backend/ on sys.path it silently returns [] and
# modules imported only by name (app.api.v2_extra via __import__) are left out of the exe.
sys.path.insert(0, str(ROOT / "backend"))
APP_MODULES = collect_submodules("app")
if "app.api.v2_extra" not in APP_MODULES:  # fail the build, not the exe at first start
    raise SystemExit(f"collect_submodules('app') is incomplete ({len(APP_MODULES)} modules)")



def content_files(src: Path, dest: str) -> list[tuple[str, str]]:
    """Every file of a content folder, but no tool caches (.ruff_cache, __pycache__…) a local run may leave there:
    the installer ships what Git ships."""
    out = []
    for f in sorted(src.rglob("*")):
        rel = f.relative_to(src)
        if f.is_file() and not any(p.startswith(".") or p == "__pycache__" for p in rel.parts):
            out.append((str(f), str(Path(dest) / rel.parent)))
    return out


# F21: the client comes from a clean Vite output — build.ps1 builds it into a fresh staging folder and passes it here
# (TB_FRONTEND_DIST); a developer's frontend/dist is only the fallback for a manual run
import os  # noqa: E402
FRONTEND_DIST = Path(os.environ.get("TB_FRONTEND_DIST") or (ROOT / "frontend" / "dist"))
if not (FRONTEND_DIST / "index.html").is_file():
    raise SystemExit(f"no built client in {FRONTEND_DIST}")

datas = [
    (str(FRONTEND_DIST), "frontend/dist"),
    # core corpus + built-in campaigns seeded into tablebound2.db
    *content_files(ROOT / "backend" / "content", "content"),
    # D39: the shipped rulesets (rules.load reads app/game/data/ruleset_*.json beside rules.py; without them the
    # built-in campaigns cannot be published and no ruleset may silently replace them)
    (str(ROOT / "backend" / "app" / "game" / "data"), "app/game/data"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
]

# The terms of what is packed go with it: MIT and BSD ask for their text in every copy, not only for a line in the notices.
BUILD_ONLY = {"altgraph", "httpcore", "httpx", "iniconfig", "pefile", "pip", "pluggy", "pygments", "pyinstaller-hooks-contrib", "pytest",
              "pywin32-ctypes"}
import importlib.metadata as metadata  # noqa: E402
for dist in metadata.distributions():
    name = dist.metadata["Name"]
    if name.lower() in BUILD_ONLY:
        continue
    for f in dist.files or []:
        if f.suffix not in (".py", ".pyc") and re.match("LICEN[CS]E|COPYING|NOTICE", f.name, re.I) and "_vendor" not in f.parts:
            inside = [x for x in f.parts[1:-1] if x not in ("licenses", "vendor")]      # two files of one name keep their own folders
            datas.append((str(dist.locate_file(f)), "/".join(["licenses", name, *inside])))
datas.append((str(Path(sys.base_prefix) / "LICENSE.txt"), "licenses/Python"))
for name in ("react", "react-dom", "scheduler"):
    text = ROOT / "frontend" / "node_modules" / name / "LICENSE"
    if not text.is_file():
        raise SystemExit(f"no licence text of {name}: run npm ci in frontend")
    datas.append((str(text), f"licenses/{name}"))
where = [f"{to}/{Path(f).name}".lower() for f, to in datas if to.startswith("licenses/")]
if len(where) != len(set(where)):
    raise SystemExit("two licence texts would lie under one name: " + ", ".join(sorted({x for x in where if where.count(x) > 1})))

# The living scenes travel with every build, with the sound or without it.
STAGE = ROOT / "tools" / "scene" / "stage" / "witches_spoon"
datas += [(str(STAGE / name), "stage/witches_spoon") for name in ("stage.json", "looks.json", "sounds.json")]

# The finished sound (tools/scene/witches_audio.py install) is not in Git: build.ps1 passes its folder here and refuses to
# build without one unless it is told so. Package only the active, public files, never working banks or older versions.
folder = os.environ.get("TB_PUBLIC_SOUND")
if not folder:
    print("WARNING: no sound is named, the build stays silent", file=sys.stderr)
else:
    sound = Path(folder)
    active = json.loads((sound / "active.json").read_text(encoding="utf-8"))
    pack = active["pack"]
    if not pack.isascii() or not pack.replace("-", "").isalnum():
        raise SystemExit("Unexpected sound pack id")
    source = sound / "packs" / pack
    index = json.loads((source / "pack.json").read_text(encoding="utf-8"))
    datas += [(str(sound / "active.json"), "sound"),
              (str(source / "pack.json"), f"sound/packs/{pack}")]
    for item in index["files"].values():
        digest = item["sha"]
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise SystemExit("Unexpected WAV name")
        datas.append((str(source / "files" / f"{digest}.wav"), f"sound/packs/{pack}/files"))

a = Analysis(  # noqa: F821
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    datas=datas,
    # uvicorn and the app import parts of themselves by name at run time
    hiddenimports=APP_MODULES + collect_submodules("uvicorn") + collect_submodules("websockets"),
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Tablebound",
    version=win_version,
    console=False,  # windowed: no console window for the gift recipient
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Tablebound", upx=False)  # noqa: F821
