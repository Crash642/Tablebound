"""Runtime configuration. Everything is local; no network services are contacted."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Packaged desktop build (PyInstaller, desktop/tablebound.spec): bundled files live in the
# unpacked bundle, user data in %LOCALAPPDATA%\Tablebound — never next to the program.
FROZEN = bool(getattr(sys, "frozen", False))
REPO_ROOT = Path(getattr(sys, "_MEIPASS", "")) if FROZEN else Path(__file__).resolve().parents[2]
_DEFAULT_DATA = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Tablebound") if FROZEN else REPO_ROOT / "data"
DATA_DIR = Path(os.environ.get("TABLETOP_DATA_DIR", _DEFAULT_DATA))
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


def shipped(name: str) -> Path | None:
    """A folder the desktop build brings beside the program (``desktop/tablebound.spec``): ``stage``, the files of the living scenes,
    and ``sound``, the finished sound of the campaigns. A run from the sources names its folders itself (``scripts/run.ps1``)."""
    at = REPO_ROOT / name
    return at if FROZEN and at.is_dir() else None

PROTOCOL_VERSION = 1
DEFAULT_SESSION_ID = "main"
