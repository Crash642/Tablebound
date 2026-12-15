# PyInstaller spec — G0.P packaging spike (docs/PACKAGING_SPIKE.md). Build: desktop/build.ps1.
# One folder (onedir): starts faster than onefile and is what the installer ships.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is set by PyInstaller)

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "assets" / "demo"), "assets/demo"),
    (str(ROOT / "backend" / "app" / "adventure" / "scenarios"), "app/adventure/scenarios"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
]

a = Analysis(  # noqa: F821
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    datas=datas,
    # uvicorn and the app import parts of themselves by name at run time
    hiddenimports=collect_submodules("app") + collect_submodules("uvicorn") + ["websockets.legacy.server"],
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
