"""B5.4: the finished sound of a campaign: a version of its own in a folder beside the game (``tools/scene/witches_audio.py``).

``<folder>/active.json`` names the version that is on, ``<folder>/packs/<version>/pack.json`` everything it holds,
``files/<sha256>.wav`` the sounds themselves. The game only reads it: the folder that is named (``TABLETOP_AUDIO_DIR``),
or the one the desktop build brings (``config.shipped``).

- A line sounds when this very version has a recording of it: the edition, the name of the line, its whole text, the role, the
  language and the access agree and the file is whole. Otherwise it stays text: no other set is ever asked (``stage.voice_of``).
- One game keeps one version: the one that was on when its sound was first needed (``Pins``, a small file beside the saves; the saves
  themselves know nothing of it). It goes over to the one that is on only whole and only with a new start of the program: when its own
  version is gone from the disk or was taken back (``rollback``). Nothing on: the game sounds as it did before there were sets.
- What reaches a screen of this computer: the ids of sounds that belong to what it shows now. Never the lists, a name of a line or what
  comes later. Paired devices get nothing: one window of this computer is the only source (``play/hub.py``).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app import config
from app.game import voices

log = logging.getLogger("tablebound.sound")

SCHEMA, POINTER = "tablebound.sound_pack/1", "tablebound.sound_active/1"
ENV = "TABLETOP_AUDIO_DIR"
PREFIX = "sx."                      # of the id of a sound: the rest is the beginning of its own fingerprint
COMMON = ("skill.", "common.")      # what is no secret of the story: every class may be chosen, every fight has a miss


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pointer(root: Path) -> dict[str, Any] | None:
    try:
        d = json.loads((root / "active.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("schema") == POINTER else None


def problems(home: Path) -> list[str]:
    """What is wrong with a version on the disk; empty: it is whole."""
    try:
        d = json.loads((home / "pack.json").read_text(encoding="utf-8"))
        files = {f["sha"] for f in d["files"].values()}
        if d.get("schema") != SCHEMA:
            return ["pack.json: another schema"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f"pack.json: {e}"]
    return [f"{h[:12]}: gone or changed" for h in _broken(home, files)]


def _broken(home: Path, files: set[str]) -> list[str]:
    with ThreadPoolExecutor(12) as pool:
        names = sorted(files)
        return [h for h, ok in zip(names, pool.map(lambda h: _whole(home, h), names)) if not ok]


def _whole(home: Path, sha: str) -> bool:
    try:
        return _sha((home / "files" / f"{sha}.wav").read_bytes()) == sha
    except OSError:
        return False


class SoundPack:
    """One version, read once. A file that is gone or changed is out of it at once and by itself: its lines stay text."""

    def __init__(self, home: Path, d: dict[str, Any]) -> None:
        self.home, self.id, self.campaign, self.edition = home, d["id"], d["campaign"], d["edition"]
        self.files: dict[str, str] = {a: f["sha"] for a, f in d["files"].items()}
        gone = set(_broken(home, set(self.files.values())))
        self.bad: set[str] = {a for a, h in self.files.items() if h in gone}
        self.voice: dict[str, voices.Recording] = {}
        self.more: dict[str, dict[str, Any]] = {}
        for ref, v in d["voice"].items():
            try:
                self.voice[ref] = voices.Recording(id=ref, **{k: v[k] for k in ("audio", "sha", "role", "locale", "scope", "audio_sha")})
            except ValidationError as e:
                log.warning("%s: %s: %s", self.id, ref, e.errors()[0]["msg"])
                continue
            self.more[ref] = {"gain": v["gain_db"], "s": v["seconds"]}
        self.sfx, self.beds, self.music, self.codes = d["sfx"], d["beds"], d["music"], d["codes"]
        self.rules, self.duck, self.output = d["rules"], d["duck"], d["output"]
        for a in sorted(self.bad):
            log.warning("%s: the sound %s is gone or changed, what it belongs to stays silent", self.id, a)

    def there(self, aid: str) -> bool:
        """Is the sound still here? (a whole look at its bytes was at the beginning and is again when it is served)"""
        h = self.files.get(aid)
        if h is None or aid in self.bad:
            return False
        if not (self.home / "files" / f"{h}.wav").is_file():
            self.bad.add(aid)
            return False
        return True

    def file(self, aid: str) -> bytes | None:
        h = self.files.get(aid)
        if h is None or aid in self.bad:
            return None
        try:
            b = (self.home / "files" / f"{h}.wav").read_bytes()
        except OSError:
            b = b""
        if _sha(b) != h:
            self.bad.add(aid)
            log.warning("%s: the sound %s is gone or changed", self.id, aid)
            return None
        return b

    # ---------------------------------------------------------------- what a screen of this computer gets
    def sound(self, bus: str, key: str) -> dict[str, Any] | None:
        x = (self.sfx if bus not in ("ambience", "music") else self.beds if bus == "ambience" else self.music).get(key)
        return x if x is not None and self.there(x["audio"]) else None

    def phase(self, code: str, phase: str) -> list[dict[str, Any]] | None:
        """The layers of a phase with the ids of their sounds. None: the pack knows no such phase. Empty: it is silent."""
        ph = (self.codes.get(code) or {}).get("phases", {}).get(phase)
        if ph is None:
            return None
        out = []
        for y in ph["layers"]:
            if y["bus"] == "control":
                out.append({"bus": "control", "key": y["key"]})
                continue
            use = [{"a": s["audio"], "on": s.get("onset_ms", 0), "s": s["seconds"]} for k in y["use"] if (s := self.sound(y["bus"], k))]
            if use:
                out.append({"bus": y["bus"], "key": y["key"], "use": use, "delay": y["delay_ms"], "gain": y["gain_db"]})
        return out

    def track(self, bus: str, key: str) -> dict[str, Any] | None:
        """A bed or a piece of music."""
        x = self.sound(bus, key)
        return None if x is None else {"key": key, "a": x["audio"], "s": x["seconds"], "fade": x["fade_out_ms"], **({"end": x["end"]} if x["loop"] else {})}

    def common(self) -> dict[str, Any]:
        """The sounds of a fight and of the table itself: the same in every game."""
        codes = {c: {p: self.phase(c, p) for p in x["phases"]} for c, x in self.codes.items() if c.startswith(COMMON)}
        return {"pack": self.id, "codes": codes, "duck": self.duck, "output": self.output, "controls": self.rules.get("controls"), "chant": self.rules.get("ritual", {}).get("chant_gain_db")}


_lock = threading.Lock()
_packs: dict[tuple[str, str], tuple[tuple[int, int], SoundPack | None]] = {}


def read(root: Path, name: str) -> SoundPack | None:
    p = root / "packs" / name / "pack.json"
    try:
        s = p.stat()
    except OSError:
        return None
    mark = (s.st_mtime_ns, s.st_size)
    with _lock:
        had = _packs.get((str(root), name))
        if had is None or had[0] != mark:
            got: SoundPack | None = None
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                if d.get("schema") != SCHEMA or d.get("id") != name:
                    raise ValueError("another schema or another version")
                got = SoundPack(p.parent, d)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                log.warning("sound pack %s is not readable: %s", name, e)
            _packs[(str(root), name)] = had = (mark, got)
        return had[1]


def root_now() -> Path | None:
    e = os.environ.get(ENV)
    return Path(e) if e else config.shipped("sound")


def active(campaign: str) -> SoundPack | None:
    root = root_now()
    was = pointer(root) if root else None
    p = read(root, was["pack"]) if root and was and was.get("pack") else None
    return p if p is not None and p.campaign == campaign else None


class Pins:
    """Which version a game sounds with. ``sound_packs.json`` beside the saves: {"<game>": "<version>"}. What was found once holds
    until the program stops: a set put in or taken back meanwhile never changes a voice in the middle of an evening."""

    def __init__(self, data_dir: Path) -> None:
        self.at = Path(data_dir) / "sound_packs.json"
        self.lock = threading.Lock()
        try:
            d = json.loads(self.at.read_text(encoding="utf-8"))
            self.of = {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            self.of = {}
        self.now: dict[tuple[str, str], SoundPack | None] = {}

    def pack(self, pid: str, campaign: str) -> SoundPack | None:
        root = root_now()
        if root is None:
            return None
        k = (str(root), pid)
        with self.lock:
            if pid and k in self.now:
                return self.now[k]
            had = self.of.get(pid)
            back = (pointer(root) or {}).get("withdrawn") or []
            p = read(root, had) if had and had not in back else None
            if p is None or p.campaign != campaign:
                p = active(campaign)
            if pid:
                self.now[k] = p
            if p is not None and pid and p.id != had:
                self.of[pid] = p.id
                try:
                    t = self.at.with_suffix(".part")
                    t.write_text(json.dumps(self.of, indent=0), encoding="utf-8")
                    os.replace(t, self.at)
                except OSError as e:           # without the note the game still has this version until the server stops
                    log.warning("sound_packs.json: %s", e)
            return p


_pins: dict[str, Pins] = {}


def for_game(data_dir: Path, pid: str | None, campaign: str) -> SoundPack | None:
    if root_now() is None:
        return None
    k = str(Path(data_dir).resolve())
    with _lock:
        pins = _pins.get(k)
        if pins is None:
            pins = _pins[k] = Pins(Path(data_dir))
    return pins.pack(pid or "", campaign)


def find(aid: str) -> bytes | None:
    """A sound by its id, out of any version that is in use here."""
    root = root_now()
    if root is None:
        return None
    for (at, _), (_, p) in list(_packs.items()):
        if at == str(root) and p is not None and (b := p.file(aid)) is not None:
            return b
    return None
