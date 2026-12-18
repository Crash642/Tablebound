"""Local LLM content pipeline for Tablebound (preparation tool, never shipped with the game)."""

import sys
from pathlib import Path

_BACKEND = str(Path(__file__).resolve().parents[2] / "backend")
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)
