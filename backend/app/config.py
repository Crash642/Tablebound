"""Runtime configuration. Everything is local; no network services are contacted."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("TABLETOP_DATA_DIR", REPO_ROOT / "data"))
DEMO_ASSETS_DIR = REPO_ROOT / "assets" / "demo"
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"

PROTOCOL_VERSION = 1
DEFAULT_SESSION_ID = "main"
