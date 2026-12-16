"""Prototype database next to the format-2 store (master task §0.1, ADR-0012 §1).

No migration: the prototype file is only *reported* (presence, sizes, date). It is never opened as
format 2, never converted, never modified and never deleted. The only action is an explicit, confirmed
`archive`: the file (with its -wal/-shm companions) is RENAMED into `<data>/legacy-archive/<timestamp>/`.
A file that is in use (the running prototype infrastructure still has it open) is refused unchanged.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from app.store.errors import Conflict, Invalid, NotFound

# The prototype file is `tabletop.db` (app.storage.db); `tablebound.db` is accepted as a spelling too.
LEGACY_NAMES = ("tabletop.db", "tablebound.db")
COMPANIONS = ("-wal", "-shm", "-journal")
ARCHIVE_DIR = "legacy-archive"


def _files(data_dir: Path, name: str) -> list[Path]:
    main = data_dir / name
    return [main] + [data_dir / (name + s) for s in COMPANIONS if (data_dir / (name + s)).exists()]


def status(data_dir: Path | str) -> dict:
    """Facts only, no paths outside the data folder: names, byte sizes, modification time (UTC)."""
    data_dir = Path(data_dir)
    found = []
    for name in LEGACY_NAMES:
        p = data_dir / name
        if p.is_file():
            files = _files(data_dir, name)
            found.append({
                "name": name,
                "size_bytes": p.stat().st_size,
                "total_bytes": sum(f.stat().st_size for f in files),
                "companions": [f.name for f in files[1:]],
                "modified_at": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
            })
    archived = sorted(d.name for d in (data_dir / ARCHIVE_DIR).iterdir() if d.is_dir()) \
        if (data_dir / ARCHIVE_DIR).is_dir() else []
    return {"present": bool(found), "files": found, "archives": archived,
            "note": "Старая база прототипа не читается и не конвертируется; её можно только перенести в архив."}


def archive(data_dir: Path | str, name: str, *, confirm: bool, in_use: bool = False) -> dict:
    """Rename the prototype file (+ companions) into legacy-archive/<timestamp>/. All-or-nothing."""
    data_dir = Path(data_dir)
    if name not in LEGACY_NAMES:
        raise Invalid("legacy_unknown", "Это не файл старой базы прототипа", name=name)
    if not confirm:
        raise Invalid("confirm_required", "Перенос в архив требует явного подтверждения")
    src = data_dir / name
    if not src.is_file():
        raise NotFound("legacy_absent", "Старая база не найдена", name=name)
    if in_use:
        raise Conflict("legacy_in_use", "Старая база ещё используется программой; закройте её и повторите", name=name)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    root = data_dir / ARCHIVE_DIR
    root.mkdir(exist_ok=True)
    target, n = root / stamp, 1
    while True:
        try:
            target.mkdir()
            break
        except FileExistsError:
            n += 1
            target = root / f"{stamp}-{n}"
    moved: list[tuple[Path, Path]] = []
    try:
        for f in _files(data_dir, name):
            dst = target / f.name
            if dst.exists():  # fresh folder: never happens, never overwrite anyway
                raise FileExistsError(dst.name)
            os.rename(f, dst)
            moved.append((f, dst))
    except OSError:
        for f, dst in reversed(moved):  # put back what was moved: never a half archive
            try:
                os.rename(dst, f)
            except OSError:
                pass
        try:
            target.rmdir()
        except OSError:
            pass
        raise Conflict("legacy_in_use", "Файл старой базы занят или недоступен; ничего не перенесено", name=name) from None
    return {"archived": name, "folder": f"{ARCHIVE_DIR}/{target.name}", "files": [d.name for _, d in moved]}
