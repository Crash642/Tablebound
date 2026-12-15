"""Map image upload: type checked by CONTENT (Pillow), size limits, sha256 dedupe.

Files live in <data>/assets/<sha256>.<ext>; the DB keeps only metadata. File paths
are never built from user input (only from the hash), so traversal is impossible.
"""

from __future__ import annotations

import hashlib
import io
import os
import time
import uuid
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.storage.db import AssetRow, utcnow

MAX_BYTES = 40 * 1024 * 1024
MAX_SIDE = 12000
MAX_PIXELS = 100_000_000
FORMATS = {"PNG": ("png", "image/png"), "JPEG": ("jpg", "image/jpeg"), "WEBP": ("webp", "image/webp")}


class AssetError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


async def read_limited(file: UploadFile) -> bytes:
    buf = bytearray()
    while chunk := await file.read(1024 * 1024):
        buf += chunk
        if len(buf) > MAX_BYTES:
            raise AssetError("too_large", f"Файл больше {MAX_BYTES // (1024 * 1024)} МБ", 413)
    return bytes(buf)


def inspect_image(data: bytes) -> tuple[str, int, int]:
    """(format, width, height) or AssetError. Never decodes pixel data of oversized images."""
    if not data:
        raise AssetError("empty", "Пустой файл")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt, (w, h) = img.format, img.size
            if fmt not in FORMATS:
                raise AssetError("unsupported_type", "Поддерживаются только PNG, JPEG и WebP")
            if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
                raise AssetError("too_many_pixels", f"Изображение слишком большое ({w}×{h}); максимум {MAX_SIDE} px по стороне")
            img.verify()  # structural check
        with Image.open(io.BytesIO(data)) as img:
            img.load()  # full decode: catches truncated files
    except AssetError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise AssetError("corrupt", "Файл повреждён или не является изображением") from e
    return fmt, w, h


def store(sm: sessionmaker[Session], assets_dir: Path, filename: str, data: bytes) -> AssetRow:
    fmt, w, h = inspect_image(data)
    sha = hashlib.sha256(data).hexdigest()
    ext, mime = FORMATS[fmt]
    assets_dir.mkdir(parents=True, exist_ok=True)
    target = assets_dir / f"{sha}.{ext}"
    if not _is_intact(target, sha):
        # unique temp name per upload: concurrent uploads of the same file never share it (audit А-09)
        tmp = assets_dir / f".{sha}.{uuid.uuid4().hex}.tmp"
        try:
            tmp.write_bytes(data)
            for attempt in range(50):
                try:
                    os.replace(tmp, target)
                    break
                except PermissionError:  # Windows: a concurrent upload is replacing/reading the same target
                    if _is_intact(target, sha):
                        break  # the other upload already placed identical bytes
                    if attempt == 49:
                        raise
                    time.sleep(0.01)
        finally:
            tmp.unlink(missing_ok=True)
    with sm() as db:
        row = db.get(AssetRow, sha)
        if row is None:
            db.add(AssetRow(id=sha, filename=Path(filename or "map").name[:255], mime=mime, width=w, height=h,
                            size_bytes=len(data), rel_path=target.name, created_at=utcnow()))
            try:
                db.commit()
            except IntegrityError:  # registered by a concurrent upload of the same file
                db.rollback()
            row = db.get(AssetRow, sha)
        return row


def _is_intact(path: Path, sha: str) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha
    except OSError:
        return False


def path_of(assets_dir: Path, row: AssetRow) -> Path:
    p = (assets_dir / row.rel_path).resolve()
    if assets_dir.resolve() not in p.parents:
        raise AssetError("bad_path", "Недопустимый путь", 404)
    return p
