"""Full media decode in a separate process (A1.4, ADR-0009 clarification 5).

Run as `python -I -m app.library.decode <file>` would need the package on sys.path; the importer
starts it with `-c` and an explicit sys.path instead, so the child never imports from the pack
directory. The child prints one JSON line and exits; the parent enforces a wall-clock timeout and
a cap on output size. Images get a full Pillow `load()` under a pixel limit (decompression bombs
are refused before the pixels are allocated).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

MAX_PIXELS = 64_000_000  # 8000x8000
TIMEOUT_S = 20
FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def _child(path: str) -> dict:
    import warnings

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    try:
        with Image.open(path) as im:
            fmt = im.format
            w, h = im.size
            if w * h > MAX_PIXELS:
                return {"ok": False, "code": "too_many_pixels", "message": f"{w}x{h}"}
            im.load()  # full decode, not just the header
            alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
            return {"ok": True, "mime": FORMATS.get(fmt or ""), "format": fmt, "width": w, "height": h,
                    "alpha": bool(alpha)}
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        return {"ok": False, "code": "too_many_pixels", "message": str(e)[:200]}
    except Exception as e:  # noqa: BLE001 — any decoder failure is a refusal, reported to the parent
        return {"ok": False, "code": "undecodable", "message": f"{type(e).__name__}: {str(e)[:200]}"}


def decode(path: Path, timeout: float = TIMEOUT_S) -> dict:
    app_root = str(Path(__file__).resolve().parents[2])
    code = ("import sys, json; sys.path.insert(0, sys.argv[1]); from app.library.decode import _child;"
            "print(json.dumps(_child(sys.argv[2])))")
    try:
        r = subprocess.run([sys.executable, "-I", "-c", code, app_root, str(path)], capture_output=True,
                           timeout=timeout, cwd=app_root)
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "decode_timeout", "message": f"дольше {timeout} с"}
    out = r.stdout[:4096].decode("utf-8", "replace").strip().splitlines()
    if r.returncode != 0 or not out:
        return {"ok": False, "code": "decoder_crashed", "message": f"exit {r.returncode}"}
    try:
        return json.loads(out[-1])
    except json.JSONDecodeError:
        return {"ok": False, "code": "decoder_output", "message": "неверный ответ декодера"}


if __name__ == "__main__":  # manual check: python -m app.library.decode <file>
    print(json.dumps(_child(sys.argv[1])))
