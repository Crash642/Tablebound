# PyInstaller spec — G0.P packaging spike (docs/PACKAGING_SPIKE.md). Build: desktop/build.ps1.
# One folder (onedir): starts faster than onefile and is what the installer ships.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)
# collect_submodules("app") imports the package: without backend/ on sys.path it silently returns [] and
# modules imported only by name (app.api.v2_extra via __import__) are left out of the exe.
sys.path.insert(0, str(ROOT / "backend"))
APP_MODULES = collect_submodules("app")
if "app.api.v2_extra" not in APP_MODULES:  # fail the build, not the exe at first start
    raise SystemExit(f"collect_submodules('app') is incomplete ({len(APP_MODULES)} modules)")

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "backend" / "content"), "content"),  # core corpus + built-in campaigns seeded into tablebound2.db
    # D39: the shipped rulesets (rules.load reads app/game/data/ruleset_*.json beside rules.py; without them the
    # built-in campaigns cannot be published and no ruleset may silently replace them)
    (str(ROOT / "backend" / "app" / "game" / "data"), "app/game/data"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
]

a = Analysis(  # noqa: F821
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    datas=datas,
    # uvicorn and the app import parts of themselves by name at run time
    hiddenimports=APP_MODULES + collect_submodules("uvicorn") + ["websockets.legacy.server"],
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Tablebound",
    console=False,  # windowed: no console window for the gift recipient
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Tablebound", upx=False)  # noqa: F821
