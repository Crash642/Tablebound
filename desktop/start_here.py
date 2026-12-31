"""python start_here.py <folder of the program> — puts the first page of a player next to Tablebound.exe: one file, nothing from the network.

The words are in start_here.html; the version and the pictures of the guide are filled in here."""
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "НАЧНИ_ЗДЕСЬ.html"


def page() -> str:
    text = (ROOT / "desktop" / "start_here.html").read_text(encoding="utf-8")
    version = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]
    picture = lambda m: "data:image/webp;base64," + base64.b64encode((ROOT / m[1]).read_bytes()).decode()  # noqa: E731
    text = re.sub(r"\{\{img:([\w./-]+\.webp)\}\}", picture, text.replace("{{version}}", version))
    if "{{" in text:
        raise SystemExit("start_here.html: something is not filled in")
    return text


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    if not (folder / "Tablebound.exe").is_file():
        raise SystemExit(f"no Tablebound.exe in {folder}")
    (folder / NAME).write_text(page(), encoding="utf-8", newline="\n")
