"""One TABLEBOUND per data folder (owner decision, follow-up 3).

The process that manages a data folder holds an OS lock on `<data folder>/tablebound.lock` from
before its first change to the folder (migration and its backup included) until the process ends.
The OS releases the lock when the process ends in any way - a normal exit, a crash, a kill - so a
leftover file never blocks the next start: neither the file's existence nor its contents mean
anything, only the lock does. The lock is on the file object, so every spelling of the same folder
(case, a junction, a short name) meets the same lock; different folders do not interfere.

Only the managing process takes it: helper processes (the `--tb-decode` child, WebView2) and the
projector windows of the same process never do.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO

LOCK_NAME = "tablebound.lock"
_held: dict[str, BinaryIO] = {}  # canonical folder -> its open, locked file, kept for the process's life


class AlreadyRunning(RuntimeError):
    def __init__(self, data_dir: str) -> None:
        super().__init__("TABLEBOUND уже запущен с этой папкой данных. Переключитесь на открытое окно "
                         "программы или закройте его и запустите TABLEBOUND снова.")
        self.data_dir = data_dir


def canonical(data_dir: Path | str) -> str:
    return os.path.normcase(os.path.realpath(data_dir))


def acquire(data_dir: Path | str) -> None:
    """Take the lock of this data folder for the rest of the process, or raise AlreadyRunning.
    Taking it again in the same process is a no-op."""
    key = canonical(data_dir)
    if key in _held:
        return
    Path(key).mkdir(parents=True, exist_ok=True)
    f = open(Path(key) / LOCK_NAME, "a+b")  # noqa: SIM115  (stays open: closing it would drop the lock)
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)  # non-blocking; held by this process
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise AlreadyRunning(key) from None
    _held[key] = f
