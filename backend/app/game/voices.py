"""Whose words a recording may say aloud.

A recording belongs to ONE line of the campaign, and five things must agree before it is heard: the name of the line, its
exact words, who says them, the language, and that the line may be said aloud in the room at all. Each of them is compared
with the campaign itself; what cannot be proven stays text. Marks of stress and hints for a speech model belong to the
workshop that makes the recording: here only the words a player reads count.

``roles.json`` (``tablebound.roles/1``) beside ``campaign.json`` gives every speaker a stable name. The name a player reads
(«Дунька») may change with a new edition or be shared by two people, the role (``dun``) stays:

  ``names``     the name as it is written -> the role;   ``lines``   one line (its ``ref``) that is somebody else's
  ``narrator``  the role of a line without a speaker;     ``locale``  the language the campaign is written in

A narration of the form «Дунька — Кто там?!» is said by Дунька. A name the table does not know proves nobody.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import wave
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROLES_SCHEMA, PREVIEW_SCHEMA = "tablebound.roles/1", "tablebound.voice_preview/1"
ROLE = r"^[a-z][a-z0-9_]{0,40}$"
LOCALE = r"^[a-z]{2}(-[A-Z]{2})?$"
SHA = r"^[0-9a-f]{64}$"
ENV_PREVIEW = "TABLETOP_VOICE_PREVIEW"      # the folder of a trial package; without it nothing here is read or served
PREVIEW_ID = "vt."                          # of an asset of the trial package: the rest is its own fingerprint
_SAID = re.compile(r"^([А-ЯЁA-Z][^—.!?«»,:;\n]{0,40}?) — ")

Scope = Literal["open", "personal", "text"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Roles(_M):
    schema_: Literal["tablebound.roles/1"] = Field(alias="schema")
    campaign: str
    locale: str = Field(pattern=LOCALE)
    narrator: str = Field(pattern=ROLE)
    names: dict[str, str]
    lines: dict[str, str] = Field(default_factory=dict)
    note: str = ""


class Recording(_M):
    """What is written about a recording when it is made. Every field is compared before the line sounds."""
    id: str                                              # the line it says (``ref``)
    audio: str
    sha: str = Field(pattern=SHA)                        # of the whole text of the line
    role: str | None = Field(default=None, pattern=ROLE)
    locale: str | None = Field(default=None, pattern=LOCALE)
    scope: Scope | None = None
    audio_sha: str | None = Field(default=None, pattern=SHA)


def prefix(text: str) -> str | None:
    """«Дунька» of «Дунька — Кто там?!»."""
    m = _SAID.match(text)
    return m[1] if m else None


def role_of(roles: Roles | None, ref: str, speaker: str | None, text: str) -> str | None:
    """The stable role of a line; None: nothing proves who says it."""
    if roles is None:
        return None
    if ref in roles.lines:
        return roles.lines[ref]
    name = speaker or prefix(text)
    return roles.names.get(name) if name else roles.narrator


def scope_of(ref: str, text_only: frozenset[str] = frozenset()) -> Scope:
    """May the line be said aloud in the room? What one hero alone understands may not, nor what is left as text."""
    return "personal" if ref[:2] == "a:" else "text" if ref in text_only else "open"


def refused(rec: Recording, ref: str, text_sha: set[str], role: str | None, locale: str | None, scope: Scope) -> str | None:
    """Why this recording must not sound for this line; None: everything agrees."""
    if rec.id != ref:
        return "other_line"
    if rec.sha not in text_sha:
        return "stale"
    if not (rec.role and rec.locale and rec.scope) or role is None or locale is None:
        return "unproven"
    if rec.role != role:
        return "other_role"
    if rec.locale != locale:
        return "other_locale"
    return "scope" if rec.scope != "open" or scope != "open" else None


# ------------------------------------------------------------------ files

def read_roles(raw: Any, campaign: str, problems: list[str]) -> Roles | None:
    if raw is None:
        return None
    try:
        r = Roles.model_validate(raw)
    except ValidationError as e:
        problems.append(f"roles.json: {'.'.join(map(str, e.errors()[0]['loc']))} {e.errors()[0]['msg']}, the file is ignored")
        return None
    if r.campaign != campaign:
        problems.append(f"roles.json: campaign «{campaign}» is expected, the file is ignored")
        return None
    if bad := [x for x in (*r.names.values(), *r.lines.values()) if not re.fullmatch(ROLE, x)]:
        problems.append(f"roles.json: bad role «{bad[0]}», the file is ignored")
        return None
    return r


def wav_seconds(data: bytes) -> float:
    """The length of a whole WAV: 16-bit PCM, every sample the header promises is there. ValueError: it is damaged."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            n, rate, size = w.getnframes(), w.getframerate(), w.getnchannels() * w.getsampwidth()
            if w.getsampwidth() != 2 or not 8000 <= rate <= 48000 or not n or len(w.readframes(n)) != n * size:
                raise ValueError("wav_damaged")
            return n / rate
    except (wave.Error, EOFError) as e:
        raise ValueError("wav_damaged") from e


class Preview:
    """A trial package of recordings: read only when its folder is named, checked whole, never a part of the game."""

    def __init__(self) -> None:
        self.voice: dict[str, Recording] = {}
        self.files: dict[str, Path] = {}
        self.seconds: dict[str, float] = {}
        self.problems: list[str] = []


def read_preview(folder: Path, campaign: str) -> Preview:
    """``voice_preview.json`` of ``folder``: {"schema", "campaign", "lines": [{id, audio: <file>, sha, role, locale, scope,
    audio_sha}]}. An entry whose file is gone, changed or damaged is left out alone, the line stays text."""
    out = Preview()
    try:
        doc = json.loads((folder / "voice_preview.json").read_text(encoding="utf-8"))
        if doc.get("schema") != PREVIEW_SCHEMA or doc.get("campaign") != campaign:
            raise ValueError(f"schema «{PREVIEW_SCHEMA}» of campaign «{campaign}» is expected")
        rows = list(doc["lines"])
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
        out.problems.append(f"voice_preview.json: {e}")
        return out
    named = [r.get("id") if isinstance(r, dict) else None for r in rows]
    for i, raw in enumerate(rows):
        try:
            rec = Recording.model_validate(raw)
            if rec.audio_sha is None:
                raise ValueError("audio_sha is missing")
            if named.count(rec.id) > 1:                 # which of them was meant? neither is heard
                raise ValueError(f"{rec.id} has several recordings")
            src = (folder / rec.audio).resolve()
            if folder.resolve() not in src.parents or src.suffix != ".wav":
                raise ValueError("a .wav inside the folder is expected")
            data = src.read_bytes()
            if hashlib.sha256(data).hexdigest() != rec.audio_sha:
                raise ValueError("the sound is not the one that was approved")
            seconds = wav_seconds(data)
        except (OSError, ValueError) as e:
            out.problems.append(f"voice_preview.json[{i}]: {e.errors()[0]['msg'] if isinstance(e, ValidationError) else e}")
            continue
        aid = PREVIEW_ID + rec.audio_sha[:16]
        out.voice[rec.id] = rec.model_copy(update={"audio": aid})
        out.files[aid], out.seconds[aid] = src, seconds
    return out
