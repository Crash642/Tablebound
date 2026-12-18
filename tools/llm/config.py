"""Paths and the model registry of the local content pipeline.

Nothing here is shipped with the game: the pipeline is a preparation tool for the content author. Model weights,
runtimes and the work folder live OUTSIDE the repository, in the lab folder (``TABLEBOUND_LAB`` or
``%LOCALAPPDATA%/TableboundLab``); the registry below names files relative to it (or to LM Studio's model folder).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
HOST = "127.0.0.1"            # never exposed beyond loopback
PORT = int(os.environ.get("TABLEBOUND_LLM_PORT", "8091"))


def lab_dir() -> Path:
    env = os.environ.get("TABLEBOUND_LAB")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "TableboundLab"


def work_dir() -> Path:
    """Queue, raw answers, accepted results, server logs. Separate from the game's content until promotion."""
    return Path(os.environ.get("TABLEBOUND_LLM_WORK") or lab_dir() / "work")


def runtime_dir() -> Path:
    return lab_dir() / "runtimes" / os.environ.get("TABLEBOUND_LLAMA", "llama.cpp-b13360-cuda13.5")


@dataclass(frozen=True)
class Model:
    key: str
    title: str
    file: str                       # relative to the root named by `root`
    root: str = "lab"               # lab | lmstudio
    family: str = ""
    licence: str = ""
    thinking: bool = False          # the chat template has a reasoning mode (switched off per request unless asked)
    ctx: int = 16384
    args: tuple[str, ...] = field(default_factory=tuple)

    def path(self) -> Path:
        base = lab_dir() / "models" if self.root == "lab" else Path.home() / ".lmstudio" / "models"
        return base / self.file


def _load() -> dict[str, Model]:
    raw = json.loads((Path(__file__).with_name("models.json")).read_text(encoding="utf-8"))
    out = {}
    for key, m in raw.items():
        out[key] = Model(key=key, title=m["title"], file=m["file"], root=m.get("root", "lab"), family=m.get("family", ""),
                         licence=m.get("licence", ""), thinking=m.get("thinking", False), ctx=m.get("ctx", 16384),
                         args=tuple(m.get("args", [])))
    return out


MODELS: dict[str, Model] = _load()
DEFAULT_MODEL = os.environ.get("TABLEBOUND_LLM_MODEL", "gemma4-26b-a4b")
