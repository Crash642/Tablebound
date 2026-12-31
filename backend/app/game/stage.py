"""How a built-in campaign looks and sounds: two data files beside its ``campaign.json``.

``stage.json`` (``tablebound.stage/1``, written by whoever makes the pictures and the sound) binds recordings, sounds,
effects and pictures to LINES and SCENES of the campaign. ``looks.json`` (``tablebound.looks/1``, written by the build of
the campaign) says which looks a scene has and which flags of the party turn them on. Both are optional: without them
(or without one entry of them) the game is exactly what it was — text, map, icons, silence.

A line is named by where it is SPOKEN, never by its words (the same words are said in several places in different ways):
  ``d:<dialogue>#<node>``                       a line of a conversation
  ``t:<scene>/<trigger>#<n>``                   the n-th narration among the ops of a trigger (narrations only, from 0)
  ``o:<dialogue>#<node>/<option>#<n>``          … of an answer; ``<option>!`` = what a failed check of that answer says
  ``q:<quest>#<n>`` ``e:<event>#<n>`` ``w:<object>#<n>``   … of a quest's reward, an event, a trap
  ``p:<scene>/<point>``                         a narrative point of a scene
The same name without ``#<n>`` is the MOMENT itself (the ops ran), for a sound or an effect where nothing is said.

The engine only carries these names along (``ref``); everything here is read when a view or a log is shown, so a
recording added later sounds in an old save, and one whose words have changed since falls silent. What reaches a screen:
the opaque ``key`` of an open line, the ``play`` id of this very occurrence, and the resolved media that this viewer
may see — never the files, a name of a line or anything about what is still closed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import config
from app.game import publish, soundpack, voices

log = logging.getLogger("tablebound.stage")

STAGE_SCHEMA, LOOKS_SCHEMA, SOUNDS_SCHEMA = "tablebound.stage/1", "tablebound.looks/1", "tablebound.sounds/1"
ENV_DIR = "TABLETOP_STAGE_DIR"        # a file of <dir>/<campaign>/ takes the place of the campaign's own; not named: config.shipped("stage")
ASSET = r"^[a-z0-9_.\-]{1,120}$"
NAME = r"^[a-z0-9_.\-]{1,64}$"
AMBIENCE = frozenset({"mist", "smoke", "embers", "dust", "wind", "rain", "snow"})
EVENTS = frozenset({"hit", "miss", "crit", "down"})
Scalar = str | int | float | bool


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def line_key(campaign: str, ref: str) -> str:
    """The name of a line a client may hold: stable, and it says nothing of the scene, the answer or the outcome."""
    return "l." + sha(f"{campaign}\n{ref}")[:12]


# ------------------------------------------------------------------ the files

class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Voice(_M):
    """A recording bound to a line. ``role``, ``locale``, ``scope`` are what `stage keys` prints of the line, ``audio_sha`` is
    the sound itself (checked when the files are built and imported). Without them nothing proves whose voice it is."""
    audio: str = Field(pattern=ASSET)
    sha: str = Field(pattern=voices.SHA)             # of the whole text of the line, as `stage keys` prints it
    id: str | None = None                            # the line once more, as the recording itself names it
    role: str | None = Field(default=None, pattern=voices.ROLE)
    locale: str | None = Field(default=None, pattern=voices.LOCALE)
    scope: voices.Scope | None = None
    audio_sha: str | None = Field(default=None, pattern=voices.SHA)


class Cue(_M):
    id: str = Field(pattern=NAME)                    # unique within its list
    sound: str | None = Field(default=None, pattern=ASSET)
    fx: str | None = Field(default=None, pattern=NAME)
    at: str | None = None                            # a placement of the scene the line is spoken in: "<scene>/<placement>"
    cell: tuple[int, int] | None = None
    heard: bool = False                              # an unseen source is still heard (without its place)
    delay_ms: int = Field(default=0, ge=0, le=20_000)
    volume: float = Field(default=1, ge=0, le=1)
    params: dict[str, Scalar] = Field(default_factory=dict)


class Piece(_M):
    """A picture on the map. ``at`` + ``ref``: it stands with that placement and goes when the placement is another
    thing; ``cells``: it lies on these cells (good only for the geometry the scene was drawn for)."""
    art: str = Field(pattern=ASSET)
    at: str | None = None
    ref: str | None = None
    cells: list[tuple[int, int]] | None = None
    params: dict[str, Scalar] = Field(default_factory=dict)


class Dress(_M):
    light: str | None = Field(default=None, pattern=NAME)
    fade_ms: int | None = Field(default=None, ge=0, le=20_000)
    ambience: list[str] | None = None
    music: str | None = Field(default=None, pattern=ASSET)
    bed: str | None = Field(default=None, pattern=ASSET)
    image: str | None = Field(default=None, pattern=ASSET)         # another background of the same geometry
    pieces: dict[str, Piece | None] = Field(default_factory=dict)  # a look replaces a piece by its name, null takes it away
    params: dict[str, Scalar] = Field(default_factory=dict)


class When(_M):
    all: list[str] = Field(default_factory=list)
    none: list[str] = Field(default_factory=list)

    def holds(self, flags: dict[str, bool]) -> bool:
        return all(flags.get(f) for f in self.all) and not any(flags.get(f) for f in self.none)


class Look(_M):
    id: str = Field(pattern=NAME)
    when: When


class Score(_M):
    score: str | None = Field(pattern=NAME)
    when: When = Field(default_factory=When)


class Sound(_M):
    """B5.4: a phase of the finished sound (``soundpack``) or a piece of its music at its moment of a line, or the end of what sounds
    (``stop``: music, beds, effects or one bed by its name). ``at``: ms from the beginning of the picture of this line (``show``), from
    the line itself (``line``), from the beginning of its recording (``voice``) or from its last word (``after``)."""
    code: str | None = Field(default=None, pattern=r"^[a-z][A-Za-z0-9_.]{0,63}$")
    phase: str | None = Field(default=None, pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    music: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{1,40}$")
    stop: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{1,40}$")
    at: int = Field(default=0, ge=0, le=60_000)
    since: Literal["show", "line", "voice", "after"] = Field(default="line", alias="from")
    cue: str | None = Field(default=None, pattern=NAME)
    lead: int = Field(default=0, ge=0, le=2000)      # the voice waits so long for it
    contact: bool = False                            # seen: it has to fall together with the picture
    delays: list[int] = Field(default_factory=list)  # of its layers, where the picture has other times than the set
    once: bool = False                               # not again before the party comes here anew
    stay: bool = False                               # it begins even when the line was closed before its last word (the music after it)
    when: When = Field(default_factory=When)
    seen: tuple[int, int] | None = None              # only while this cell is open to the screen, or only while it is not
    unseen: tuple[int, int] | None = None


class Air(_M):
    """What is heard in a place while nothing happens. The first rule of the scene that holds."""
    scene: str
    when: When = Field(default_factory=When)
    lines: list[str] = Field(default_factory=list)   # only while one of these lines is open (``…*``: every line that begins so)
    beds: list[str] = Field(default_factory=list)
    music: str | None = None                         # begins once when the rule comes to hold
    gain: float = Field(default=0, ge=-60, le=0)     # of the music, dB
    hush: bool = False                               # no music here: what still sounds goes out


class Going(_M):
    """A phase that belongs to a state of the place: it goes on while the state holds, or falls when it comes or goes."""
    scene: str
    when: When = Field(default_factory=When)
    lines: list[str] = Field(default_factory=list)   # as in ``Air``
    but: list[str] = Field(default_factory=list)     # not while one of these is open
    code: str
    phase: str
    does: Literal["loop", "enter", "leave"]
    gain: float = Field(default=0, ge=-60, le=0)
    every: float = Field(default=0, ge=0, le=20_000)  # ms: a beat instead of a bed, by the clock of the picture that turns
    shift: float = Field(default=0, ge=0, le=20_000)  # ms after the beginning of a beat


class Ground(_M):
    """What one walks on in a place: the steps of the heroes sound of it."""
    base: Literal["soil", "wood", "forest", "stone", "wet"]
    areas: list[tuple[int, int, int, int, Literal["soil", "wood", "forest", "stone", "wet"]]] = Field(default_factory=list)

    def at(self, x: int, y: int) -> str:
        return next((k for ax, ay, w, h, k in self.areas if ax <= x < ax + w and ay <= y < ay + h), self.base)


class Sign(_M):
    """What a thing or a figure in plain sight does without a word: it takes a state, or (without one) it stands in another place."""
    scene: str
    ref: str
    state: str | None = None
    code: str
    phase: str


@dataclass
class SceneLooks:
    geometry: str | None
    looks: list[Look]
    score: list[Score]


@dataclass
class SceneStage:
    geometry: str | None
    base: Dress
    looks: dict[str, Dress]
    events: dict[str, list[Cue]]


@dataclass
class Pack:
    campaign: str
    fixture: bool = False
    voice: dict[str, Voice] = field(default_factory=dict)
    text_only: frozenset[str] = frozenset()
    cues: dict[str, list[Cue]] = field(default_factory=dict)
    scenes: dict[str, SceneStage] = field(default_factory=dict)
    events: dict[str, list[Cue]] = field(default_factory=dict)
    looks: dict[str, SceneLooks] = field(default_factory=dict)
    index: dict[str, dict[str, Any]] | None = None   # shipped recordings: asset -> what it says and who says it
    roles: voices.Roles | None = None
    preview: voices.Preview | None = None            # a trial package, only while its folder is named
    problems: list[str] = field(default_factory=list)
    # B5.4 (``sounds.json``): what of the finished sound belongs to a line, to a place, to a state and to a kind of enemy
    heard: dict[str, list[Sound]] = field(default_factory=dict)
    air: list[Air] = field(default_factory=list)
    going: list[Going] = field(default_factory=list)
    fights: dict[str, str] = field(default_factory=dict)
    signs: list[Sign] = field(default_factory=list)
    ground: dict[str, Ground] = field(default_factory=dict)
    silent: dict[str, When] = field(default_factory=dict)   # a line that is text while this holds: its recording would tell what is not so


def _json(p: Path, problems: list[str]) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        problems.append(f"{p.name}: unreadable ({type(e).__name__})")
        return None


def _one(model: type[BaseModel], raw: Any, at: str, problems: list[str]) -> Any:
    """One entry of a file. A broken entry is dropped alone: the rest of the file still works."""
    try:
        return model.model_validate(raw)
    except ValidationError as e:
        err = e.errors()[0]
        problems.append(f"{at}: {'.'.join(str(x) for x in err['loc'])} {err['msg']}".strip())
        return None


def _dict(raw: Any, at: str, problems: list[str]) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        problems.append(f"{at}: an object is expected")
        return {}
    return raw


def _cues(raw: Any, at: str, problems: list[str]) -> list[Cue]:
    if not isinstance(raw, list):
        problems.append(f"{at}: a list is expected")
        return []
    out: list[Cue] = []
    for i, x in enumerate(raw):
        c = _one(Cue, x, f"{at}[{i}]", problems)
        if c is not None and c.id in {o.id for o in out}:
            problems.append(f"{at}[{i}]: the id «{c.id}» is taken")
        elif c is not None:
            out.append(c)
    return out


def _events(raw: Any, at: str, problems: list[str]) -> dict[str, list[Cue]]:
    out = {}
    for k, v in _dict(raw, at, problems).items():
        if k not in EVENTS:
            problems.append(f"{at}.{k}: unknown event")
            continue
        out[k] = _cues(v, f"{at}.{k}", problems)
    return out


def _dress(raw: Any, at: str, problems: list[str]) -> Dress:
    """A broken field of a look is dropped alone, like a broken entry."""
    ok: dict[str, Any] = {}
    for k, v in _dict(raw, at, problems).items():
        if k == "pieces":
            ok[k] = {n: (None if p is None else x) for n, p in _dict(v, f"{at}.pieces", problems).items()
                     if (x := None if p is None else _one(Piece, p, f"{at}.pieces.{n}", problems)) is not None or p is None}
        elif k == "ambience" and isinstance(v, list) and set(map(str, v)) - AMBIENCE:
            problems.append(f"{at}.ambience: unknown {sorted(set(map(str, v)) - AMBIENCE)}")
        elif _one(Dress, {k: v}, at, problems) is not None:
            ok[k] = v
    return Dress.model_validate(ok)


def _header(raw: Any, schema: str, campaign: str, name: str, problems: list[str]) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict) or raw.get("schema") != schema or raw.get("campaign") != campaign:
        problems.append(f"{name}: schema «{schema}» of campaign «{campaign}» is expected, the file is ignored")
        return {}
    return raw


def _at(folder: Path, shipped: Path | None, name: str) -> Path:
    p = folder / name
    return p if shipped is None or p.is_file() else shipped / name


def read_pack(campaign: str, folder: Path, shipped: Path | None = None) -> Pack | None:
    """The two files of ``folder`` (None: there is neither). ``shipped``: the campaign's own folder — a file that a test
    folder does not hold is taken from there, and so is the index of the recordings."""
    problems: list[str] = []
    st = _header(_json(_at(folder, shipped, "stage.json"), problems), STAGE_SCHEMA, campaign, "stage.json", problems)
    lk = _header(_json(_at(folder, shipped, "looks.json"), problems), LOOKS_SCHEMA, campaign, "looks.json", problems)
    p = Pack(campaign, problems=problems)
    idx = _json((shipped or folder) / "media" / "voice_index.json", problems)
    if isinstance(idx, dict):
        p.index = {k: v for k, v in idx.items() if isinstance(v, dict)}
    elif idx is not None:
        problems.append("voice_index.json: an object is expected")
    p.roles = voices.read_roles(_json(_at(folder, shipped, "roles.json"), problems), campaign, problems)
    p.fixture = bool(st.get("fixture"))
    for k in sorted(set(st) - {"schema", "campaign", "fixture", "voice", "text_only", "cues", "scenes", "events", "note"}):
        problems.append(f"stage.json: unknown field «{k}»")
    for k, v in _dict(st.get("voice"), "voice", problems).items():
        if (x := _one(Voice, v, f"voice.{k}", problems)) is not None:
            p.voice[k] = x
    only = [x for f in (st, lk) for x in (f.get("text_only") or []) if isinstance(x, str)]
    p.text_only = frozenset(only)
    for k, v in _dict(st.get("cues"), "cues", problems).items():
        p.cues[k] = _cues(v, f"cues.{k}", problems)
    p.events = _events(st.get("events"), "events", problems)
    for sid, v in _dict(st.get("scenes"), "scenes", problems).items():
        v = _dict(v, f"scenes.{sid}", problems)
        p.scenes[sid] = SceneStage(
            v.get("geometry"), _dress(v.get("base"), f"scenes.{sid}.base", problems),
            {n: _dress(d, f"scenes.{sid}.looks.{n}", problems) for n, d in _dict(v.get("looks"), f"scenes.{sid}.looks", problems).items()},
            _events(v.get("events"), f"scenes.{sid}.events", problems))
    for sid, v in _dict(lk.get("scenes"), "looks.scenes", problems).items():
        v = _dict(v, f"looks.scenes.{sid}", problems)
        p.looks[sid] = SceneLooks(
            v.get("geometry"),
            [x for i, r in enumerate(v.get("looks") or []) if (x := _one(Look, r, f"looks.{sid}[{i}]", problems)) is not None],
            [x for i, r in enumerate(v.get("score") or []) if (x := _one(Score, r, f"score.{sid}[{i}]", problems)) is not None])
    _heard(p, _header(_json(_at(folder, shipped, "sounds.json"), problems), SOUNDS_SCHEMA, campaign, "sounds.json", problems))
    if not st and not lk and p.index is None and not problems:
        return None
    return p


def _heard(p: Pack, d: dict[str, Any]) -> None:
    for ref, rows in _dict(d.get("lines"), "sounds.lines", p.problems).items():
        got = [x for i, r in enumerate(rows if isinstance(rows, list) else []) if (x := _one(Sound, r, f"sounds.{ref}[{i}]", p.problems)) is not None]
        if got:
            p.heard[ref] = got
    for name, model, to in (("air", Air, p.air), ("states", Going, p.going), ("signs", Sign, p.signs)):
        to += [x for i, r in enumerate(d.get(name) or []) if (x := _one(model, r, f"sounds.{name}[{i}]", p.problems)) is not None]
    p.fights = {k: v for k, v in _dict(d.get("fights"), "sounds.fights", p.problems).items() if isinstance(v, str)}
    p.ground = {sid: g for sid, r in _dict(d.get("ground"), "sounds.ground", p.problems).items() if (g := _one(Ground, r, f"sounds.ground.{sid}", p.problems)) is not None}
    p.silent = {ref: w for ref, r in _dict(d.get("text"), "sounds.text", p.problems).items() if (w := _one(When, r, f"sounds.text.{ref}", p.problems)) is not None}


_packs: dict[str, tuple[tuple, Pack | None]] = {}


def _stamp(p: Path) -> tuple[int, int] | None:
    try:
        s = p.stat()
    except OSError:
        return None
    return s.st_mtime_ns, s.st_size


def pack(campaign: str) -> Pack | None:
    """The files of a built-in campaign, read again when they change on disk."""
    from app.game import builtin_campaigns as b
    if not re.fullmatch(NAME, campaign or ""):
        return None
    home = next((d / campaign for d in (b.CAMPAIGNS_DIR, *b.EXTRA_DIRS) if (d / campaign / "campaign.json").is_file()), None)
    if home is None:
        return None
    env = os.environ.get(ENV_DIR) or config.shipped("stage")
    folder = Path(env) / campaign if env and (Path(env) / campaign).is_dir() else home
    trial = os.environ.get(voices.ENV_PREVIEW) or None
    mark = (str(folder), *(_stamp(_at(folder, home, n)) for n in ("stage.json", "looks.json", "roles.json", "sounds.json")),
            _stamp(home / "media" / "voice_index.json"), trial, trial and _stamp(Path(trial) / "voice_preview.json"))
    had = _packs.get(campaign)
    if had is None or had[0] != mark:
        p = read_pack(campaign, folder, home)
        if p is not None and trial:
            p.preview = voices.read_preview(Path(trial), campaign)
            p.problems += p.preview.problems
        for x in p.problems if p else ():
            log.warning("%s: %s", campaign, x)
        _packs[campaign] = had = (mark, p)
    return had[1]


# ------------------------------------------------------------------ the lines of a pinned edition

class Line(NamedTuple):
    ref: str
    text: str
    speaker: str | None
    audio: str | None               # what the edition itself was published with
    text_id: str | None = None


def _said(base: str, ops: Iterable[dict], texts: dict[str, str]) -> Iterator[Line]:
    n = 0
    for o in ops or ():
        if o.get("op") == "narrate":
            yield Line(f"{base}#{n}", texts.get(o["text_id"], ""), None, o.get("audio"), o["text_id"])
            n += 1


def _walk(version: dict) -> Iterator[Line]:
    c, defs = version["campaign"], version["defs"]
    texts = c.get("texts") or {}
    for s in c.get("scenes") or ():
        for p in s.get("narrative") or ():
            yield Line(f"p:{s['id']}/{p['id']}", texts.get(p["text_id"], ""), None, p.get("audio"), p["text_id"])
        for t in s.get("triggers") or ():
            yield from _said(f"t:{s['id']}/{t['id']}", t.get("ops"), texts)
    for did, d in defs.items():
        k = d.get("kind")
        if k == "dialogue":
            for n in d.get("nodes") or ():
                yield Line(f"d:{did}#{n['id']}", n.get("text") or "", n.get("speaker"), n.get("audio"))
                if n.get("aside"):          # understood by one player only: on their screen, never aloud
                    yield Line(f"a:{did}#{n['id']}", n["aside"]["text"], None, None)
                for o in n.get("options") or ():
                    yield from _said(f"o:{did}#{n['id']}/{o['id']}", o.get("ops"), texts)
                    yield from _said(f"o:{did}#{n['id']}/{o['id']}!", o.get("fail_ops"), texts)
        elif k == "quest":
            yield from _said(f"q:{did}", d.get("rewards"), texts)
        elif k == "event":
            yield from _said(f"e:{did}", d.get("ops"), texts)
        elif k == "world_object":
            yield from _said(f"w:{did}", d.get("trap"), texts)


_lines: dict[str, dict[str, Line]] = {}


def lines(version: dict) -> dict[str, Line]:
    """Every line of a pinned edition by its opaque key (what the text of an open line is checked against)."""
    mark = f"{version.get('campaign_id')}@{version.get('version')}:{version.get('content_hash')}"
    got = _lines.get(mark) if version.get("content_hash") else None
    if got is None:
        cid = version["campaign"]["id"]
        got = {line_key(cid, x.ref): x for x in _walk(version)}
        if version.get("content_hash"):
            if len(_lines) > 16:
                _lines.clear()
            _lines[mark] = got
    return got


def trial_file(asset_id: str) -> bytes | None:
    """The sound of a trial package, while its folder is named and the file is still the one that was approved."""
    for cid in list(_packs):
        p = pack(cid)
        if p and p.preview and (src := p.preview.files.get(asset_id)):
            try:
                data = src.read_bytes()
            except OSError:
                return None
            return data if voices.PREVIEW_ID + hashlib.sha256(data).hexdigest()[:16] == asset_id else None
    return None


def _words(x: Line) -> set[str]:
    """The fingerprints a recording of this line may carry: of its text, or (older recordings) of «speaker — text»."""
    return {sha(x.text)} | ({sha(f"{x.speaker} — {x.text}")} if x.speaker else set())


def role_of(p: Pack | None, x: Line) -> str | None:
    """The stable role of a line (``roles.json``); None: nothing proves who says it."""
    return voices.role_of(p.roles if p else None, x.ref, x.speaker, x.text)


def _refused(p: Pack, x: Line, rec: voices.Recording) -> str | None:
    return voices.refused(rec, x.ref, {sha(x.text)}, role_of(p, x), p.roles.locale if p.roles else None, voices.scope_of(x.ref, p.text_only))


def _unspoken(p: Pack | None, x: Line) -> bool:
    """Left as text on purpose; what one player alone understands is never read aloud, whatever is bound to it."""
    return x.ref[:2] == "a:" or (p is not None and x.ref in p.text_only)


def pack_voice(p: Pack | None, x: Line, s: soundpack.SoundPack) -> tuple[str | None, str]:
    """B5.4: the recording of this line in the finished set, or why there is none. Nothing else is asked: a game that sounds with
    this set never takes a line out of another one, the line stays text."""
    if _unspoken(p, x):
        return None, "text_only"
    r = s.voice.get(x.ref)
    if p is None or r is None:
        return None, "none"
    why = _refused(p, x, r)
    return (None, why) if why else (r.audio, "pack") if s.there(r.audio) else (None, "missing")


def sound_of(version: dict, s: soundpack.SoundPack | None) -> soundpack.SoundPack | None:
    """The set speaks of one edition of the campaign, whatever numbers the library of this computer published it with
    (``publish.tells``): a game begun with another one is played as text."""
    return s if s is not None and s.campaign == version["campaign"]["id"] and publish.tells(version, s.edition) else None


def voice_of(p: Pack | None, x: Line, have: Iterable[str] | None) -> tuple[str | None, str]:
    """(asset or None, why): preview | bound | own — it sounds; stale | other_line | other_role | other_locale | scope |
    unproven | missing | text_only | none — it does not. A recording sounds only when it is of this very line: its words, its
    role, its language, and its file is there; a refused one is never replaced by another «just in case». What the edition
    itself was published with is told by the index of the recordings: without the index (lost, unreadable) or without
    the role in it nothing says whose words they are, and the line stays text. That index is older than the names of the
    languages: its words themselves, compared letter by letter, are the language."""
    def there(a: str) -> bool:
        return have is None or a in have

    if _unspoken(p, x):
        return None, "text_only"
    if p and p.preview and (t := p.preview.voice.get(x.ref)) and _refused(p, x, t) is None:
        return t.audio, "preview"
    b = p.voice.get(x.ref) if p else None
    why = _refused(p, x, voices.Recording(**{**b.model_dump(), "id": b.id or x.ref})) if p and b is not None else None
    if b is not None and why is None:
        return (b.audio, "bound") if there(b.audio) else (None, "missing")
    if b is not None and why != "stale":             # the words are the same and something else is not: silence, no other take
        return None, str(why)
    if x.audio:
        if p is None or p.index is None:
            return None, "unproven"
        rec = p.index.get(x.audio) or {}
        if str(rec.get("text_sha")) not in _words(x):
            return None, "stale"
        if _told_by_script(p):                       # elsewhere the index names the voice of a machine, not who speaks
            role = role_of(p, x)
            if role is None or not rec.get("speaker") or p.roles is None:
                return None, "unproven"
            if rec["speaker"] != role:
                return None, "other_role"
            if rec.get("locale", p.roles.locale) != p.roles.locale:
                return None, "other_locale"
            if rec.get("scope", "open") != "open":
                return None, "scope"
        return (x.audio, "own") if there(x.audio) else (None, "missing")
    return None, "stale" if b is not None else "none"


_aside: set[tuple[str, str | None]] = set()


def coverage(version: dict, have: Iterable[str] | None = None) -> dict[str, Any]:
    """How much of the campaign's narration is really voiced: every place where a line is spoken, wherever it stands.
    Answers of the players, lines left as text on purpose and recordings that are not there never count."""
    p, whole = pack(version["campaign"]["id"]), soundpack.active(version["campaign"]["id"])
    said = [x for x in lines(version).values() if x.text.strip() and not _unspoken(p, x)]
    s = sound_of(version, whole)
    if whole is not None and s is None and (mark := (whole.id, version.get("content_hash"))) not in _aside:
        _aside.add(mark)              # nobody hears this: at least the log of the program says why
        log.warning("the sound %s is made for edition %.12s of %s, version %s here is %.12s and stays text", whole.id, whole.edition,
                    whole.campaign, version.get("version"), str(mark[1]))
    how = [(voice_of(p, x, have) if whole is None else pack_voice(p, x, s) if s else (None, "none"))[1] for x in said]
    test = bool(p and p.fixture)
    n = sum(1 for h in how if h in ("own", "pack") or (h == "bound" and not test))
    return {"voiced": n, "points": len(said), "state": "none" if not n else "full" if n == len(said) else "partial",
            **({"fixture": True} if test else {})}


# ------------------------------------------------------------------ what a viewer gets

def geometry(m: dict) -> str:
    """Fingerprint of a map's shape: grid, passability, points and regions (not its picture or its name)."""
    g: dict[str, Any] = {k: m[k] for k in ("blocked", "points", "regions")}
    # a map file may leave out what a published edition writes as empty lists: the same shape, the same fingerprint
    g["regions"] = [{"kinds": [], "groups": [], **r} for r in g["regions"]]
    g["grid"] = [m["grid"]["cols"], m["grid"]["rows"]] if m.get("grid") else None
    return sha(json.dumps(g, sort_keys=True, ensure_ascii=False))[:12]


def _scene_map(version: dict, sid: str) -> tuple[dict, dict]:
    s = next((x for x in version["campaign"]["scenes"] if x["id"] == sid), None) or {}
    return s, (version.get("maps") or {}).get(f"{s.get('map_id')}@{s.get('map_version', 1)}") or {}


def _put(cues: list[Cue], view: dict, sid: str, have: Iterable[str] | None, fits: bool) -> list[dict[str, Any]]:
    """The cues this viewer may get: a source or a cell it does not see takes the whole cue with it."""
    seen = {x["id"]: (x["pos"]["x"], x["pos"]["y"]) for k in ("heroes", "enemies", "npcs") for x in view.get(k) or ()}
    seen |= {o["id"]: (o["x"], o["y"]) for o in view.get("objects") or ()}
    explored = (view.get("scene") or {}).get("explored") or []
    out = []
    for c in cues:
        d: dict[str, Any] = {"id": c.id}
        place = None
        if c.at is not None:
            s, _, pl = c.at.partition("/")
            who = next((i for i in (f"{sid}.{pl}", pl) if i in seen), None) if s == sid else None
            place = (who, *seen[who]) if who else None
        elif c.cell is not None and fits:
            x, y = c.cell
            if not explored or (0 <= y < len(explored) and 0 <= x < len(explored[y]) and explored[y][x] == "1"):
                place = (None, x, y)
        if (c.at is not None or c.cell is not None) and place is None and not c.heard:
            continue
        if place is not None:
            d |= ({"at": place[0]} if place[0] else {}) | {"x": place[1], "y": place[2]}
        if c.sound and (have is None or c.sound in have):
            d["sound"] = c.sound
        if c.fx and (place is not None or (c.at is None and c.cell is None)):
            d["fx"] = c.fx
        if "sound" not in d and "fx" not in d:
            continue
        out.append(d | {"delay_ms": c.delay_ms, "volume": c.volume} | ({"params": c.params} if c.params else {}))
    return out


def told_flags(world: dict[str, Any], flags: dict[str, bool]) -> dict[str, bool]:
    """The facts the players have already read of. What the waiting lines will tell (``narrative.keep``) is not true yet."""
    out = dict(flags)
    for _, kind, name, was in reversed((world.get("narrative") or {}).get("later") or ()):
        if kind == "flag":
            out.pop(name, None)
            if was is not None:
                out[name] = was
    return out


def _scene(view: dict, version: dict, state: dict, p: Pack, have: Iterable[str] | None, gm: bool) -> None:
    sc = view.get("scene")
    if not sc:
        return
    sid = sc["id"]
    sd, m = _scene_map(version, sid)
    shape = geometry(m) if m else None
    lk, st = p.looks.get(sid), p.scenes.get(sid)
    flags = state.get("flags") or {}
    if not gm and state.get("pause"):
        flags = told_flags(state.get("world") or {}, flags)
    on: list[str] = []
    if lk is not None and lk.geometry == shape:       # looks of another edition of the scene say nothing of this one
        on = [x.id for x in lk.looks if x.when.holds(flags)]
        rule = next((x for x in lk.score if x.when.holds(flags)), None)
        if rule is not None:
            sc.pop("score", None)
            if rule.score:
                sc["score"] = rule.score
        sc["look"] = on
    if st is None and not p.events:
        return
    st = st or SceneStage(None, Dress(), {}, {})      # a scene without its own entry still strikes and misses with the common sounds
    fits = st.geometry == shape
    d: dict[str, Any] = {}
    pieces: dict[str, Piece | None] = {}
    for x in (st.base, *(st.looks[n] for n in on if n in st.looks)):
        got = x.model_dump(exclude_none=True, exclude={"pieces", "params"})
        d |= {k: v for k, v in got.items() if k not in ("music", "bed", "image") or have is None or v in have}
        d["params"] = {**d.get("params", {}), **x.params}
        pieces |= x.pieces
    if image := d.pop("image", None):
        if fits:
            sc["image"] = image
    if (air := d.pop("ambience", None)) is not None:
        sc["ambience"] = air
    where = {pl["id"]: pl for pl in (*(sd.get("placements") or ()), *(m.get("objects") or ()))}
    out = []
    for n, x in pieces.items():
        if x is None or (have is not None and x.art not in have):
            continue
        c = _put([Cue(id="at", fx="x", at=f"{sid}/{x.at}")], view, sid, None, fits) if x.at else []
        if x.at:
            if not c or (where.get(x.at) or {}).get("ref") != x.ref:
                continue
            spot: dict[str, Any] = {k: c[0][k] for k in ("at", "x", "y") if k in c[0]}
        elif x.cells:
            if not fits:
                continue
            cells = [list(xy) for xy in x.cells if _put([Cue(id="at", fx="x", cell=xy)], view, sid, None, True)]
            if not cells:
                continue
            spot = {"cells": cells}
        else:
            continue
        out.append({"id": n, "art": x.art, **spot, **({"params": x.params} if x.params else {})})
    d["pieces"] = out
    # Not only while a fight goes on: the blow that ends it arrives with a view where the fight is already over.
    fx = {k: v for k in sorted(EVENTS) if (v := _put(st.events.get(k, p.events.get(k, [])), view, sid, have, fits))}
    if fx:
        d["events"] = fx
    sc["stage"] = d


@dataclass
class Ears:
    """What this screen hears by: the finished set of this game (``of`` None: a set is on, and there is nothing of it for this screen)
    and the facts of the game a sound may depend on."""
    of: soundpack.SoundPack | None
    flags: dict[str, bool] = field(default_factory=dict)


def _open(view: dict, cell: tuple[int, int]) -> bool:
    explored, (x, y) = (view.get("scene") or {}).get("explored") or [], cell
    return not explored or (0 <= y < len(explored) and 0 <= x < len(explored[y]) and explored[y][x] == "1")


def _sounds(p: Pack | None, line: Line, s: soundpack.SoundPack, view: dict, flags: dict[str, bool]) -> list[dict[str, Any]]:
    """The sounds of an open line as a screen of this computer gets them. A line that stays text has only those of its picture, which
    everybody sees; an answer of a hero has none."""
    out = []
    for x in (p.heard.get(line.ref) if p else None) or ():
        if _unspoken(p, line) and (not x.cue or line.ref[:2] == "a:"):
            continue
        if not x.when.holds(flags) or (x.seen and not _open(view, x.seen)) or (x.unseen and _open(view, x.unseen)):
            continue
        d: dict[str, Any] = {"at": x.at, "from": x.since} | ({"cue": x.cue} if x.cue else {}) | ({"lead": x.lead} if x.lead else {}) \
            | ({"contact": True} if x.contact else {}) | ({"once": True} if x.once else {}) | ({"stay": True} if x.stay else {})
        if x.stop:
            out.append(d | {"name": f"stop.{x.stop}", "stop": x.stop})
        elif x.music:
            if t := s.track("music", x.music):
                out.append(d | {"name": f"music.{x.music}", "music": t})
        elif x.code and x.phase and (layers := s.phase(x.code, x.phase)) is not None:
            if len(x.delays) == len(layers):
                layers = [y if y["bus"] == "control" else y | {"delay": n} for y, n in zip(layers, x.delays)]
            out.append(d | {"name": f"{x.code}/{x.phase}", "layers": layers})
    return out


def _voice(d: dict, p: Pack | None, x: Line, have: Iterable[str] | None, ears: Ears | None, view: dict) -> None:
    if ears is None:
        if (audio := voice_of(p, x, have)[0]) is not None:
            d["audio"] = audio
        return
    s = ears.of
    if s is None:
        return
    quiet = p.silent.get(x.ref) if p else None
    if (audio := pack_voice(p, x, s)[0]) is not None and not (quiet and quiet.holds(ears.flags)):
        d["audio"], d["say"] = audio, s.more[x.ref]
    if got := _sounds(p, x, s, view, ears.flags):
        d["sounds"] = got


def _line(d: dict, ref: str | None, play: str | None, view: dict, version: dict, p: Pack | None, sid: str,
          have: Iterable[str] | None, gm: bool, again: bool = False, ears: Ears | None = None) -> None:
    """An open line of the view: its key, this occurrence, its voice and its cues. Said again it is only text."""
    cid = version["campaign"]["id"]
    d.pop("audio", None)
    if again:
        d["again"] = True
    if ref is None:
        return
    d["key"] = line_key(cid, ref)
    if play:
        d["play"] = play
    if gm:
        d["ref"] = ref
    x = lines(version).get(d["key"])
    if again or x is None:
        return
    if ears is None or not d.get("private"):           # a talk closed from the room is text for the one who holds it
        _voice(d, p, x, have, ears, view)
    st = p.scenes.get(sid) if p else None
    fits = st is not None and st.geometry == geometry(_scene_map(version, sid)[1])
    if p and (c := _put(p.cues.get(ref, []), view, sid, have, fits)):
        d["cues"] = c


def told(version: dict) -> bool:
    """A campaign whose lines are shown by this module (the others keep their views byte for byte)."""
    return pack(version["campaign"]["id"]) is not None and bool(lines(version)) and _scripted(version["campaign"]["id"])


def _told_by_script(p: Pack) -> bool:
    return bool(p.roles or p.looks or p.scenes or p.voice or p.cues or p.events)


def tellings(state: dict) -> list[str]:
    """The tellings that stand on the screen right now: a line of a story or of a talk, this occurrence of it."""
    pause, talk = state.get("pause") or {}, ((state.get("world") or {}).get("dialogue") or {}).get("active")
    out = [(pause.get("data") or {}).get("play")] if pause.get("kind") == "narrative" else []
    if talk:
        out.append(talk.get("play") or f"{talk['id']}.{talk['step']}")
    return [x for x in out if x]


def _scripted(campaign: str) -> bool:
    p = pack(campaign)
    return p is not None and _told_by_script(p)


def _said_by(name: str, refs: set) -> bool:
    return name in refs if name[-1] != "*" else any(r and r.startswith(name[:-1]) for r in refs)


def _seen_of(view: dict, g: Sign) -> list[str]:
    """Where this view shows what the sign is about; a figure or a thing it does not show makes no sound."""
    all_ = [*(view.get("objects") or ()), *(view.get("npcs") or ()), *(view.get("enemies") or ())]
    out = []
    for c in all_:
        at = c.get("pos") or c
        if c.get("ref") == g.ref and not c.get("hidden") and not c.get("removed") and at.get("x") is not None and (g.state is None or c.get("state") == g.state):
            out.append(f"{at['x']},{at['y']}")
    return sorted(set(out))


def _place(view: dict, state: dict, p: Pack, s: soundpack.SoundPack, gm: bool) -> dict[str, Any]:
    """What is heard where the party stands, from the facts the players have read of."""
    sid, flags = state.get("scene") or "", state.get("flags") or {}
    pause = state.get("pause") or {}
    if not gm and pause:
        flags = told_flags(state.get("world") or {}, flags)
    refs = {(pause.get("data") or {}).get("ref")} if pause.get("kind") == "narrative" else set()
    talk = ((state.get("world") or {}).get("dialogue") or {}).get("active")
    d = (view.get("world") or {}).get("dialogue")
    if talk and isinstance(d, dict) and not d.get("private"):
        refs.add(f"d:{talk['dialogue']}#{talk['node']}")
    here = lambda names: not names or any(_said_by(x, refs) for x in names)  # noqa: E731
    out: dict[str, Any] = {"beds": [], "states": []}
    n, rule = next(((i, r) for i, r in enumerate(p.air) if r.scene == sid and r.when.holds(flags) and here(r.lines)), (0, None))
    if rule is not None:
        out["beds"] = [t for k in rule.beds if (t := s.track("ambience", k))]
        if rule.hush:
            out["hush"] = True
        if rule.music and (t := s.track("music", rule.music)):
            out["music"] = t | {"of": f"{sid}.{rule.music if 'end' in t else n}"} | ({"gain": rule.gain} if rule.gain else {})
    # a state that does not hold yet is named to nobody
    out["states"] = [{"name": f"{g.code}/{g.phase}", "does": g.does, "layers": layers} | {k: v for k in ("gain", "every", "shift") if (v := getattr(g, k))}
                     for g in p.going if g.scene == sid and g.when.holds(flags) and here(g.lines) and not (g.but and here(g.but)) and (layers := s.phase(g.code, g.phase)) is not None]
    out["signs"] = [{"id": f"{i}:{at}", "name": f"{g.code}/{g.phase}", "layers": layers}
                    for i, g in enumerate(p.signs) if g.scene == sid for at in _seen_of(view, g) if (layers := s.phase(g.code, g.phase))]
    if (g := p.ground.get(sid)) is not None:           # of the cell a figure is seen on, never of the map
        out["ground"] = {h["id"]: g.at(at["x"], at["y"]) for h in (*(view.get("heroes") or ()), *(view.get("enemies") or ()))
                         if (at := h.get("pos") or {}).get("scene") == sid and at.get("x") is not None and not h.get("hidden")}
    if view.get("combat"):
        kinds = [p.fights[e["ref"]] for e in view.get("enemies") or () if e.get("ref") in p.fights]
        # two heroes in the ring have no enemy before them: the bout itself says what it is
        out["fight"] = "training" if (state.get("world") or {}).get("spar") else max(kinds, key=kinds.count) if kinds else "combat"
    return out


def dress(view: dict, state: dict, version: dict, role: str, have: Iterable[str] | None = None, sound: soundpack.SoundPack | None = None,
          here: bool = False) -> dict:
    """Add to a role view (``gm`` | ``hero`` | ``public``) how what it already shows looks and sounds. Changes only
    ``view``; what the view does not show (another hero's private talk) gets nothing. ``sound`` (B5.4): the finished set of this
    game; ``here``: a screen of this computer. While a set is on nothing sounds out of any other one, and a paired device gets no
    sound at all."""
    if not told(version):
        return view
    p = pack(version["campaign"]["id"])
    gm, sid = role == "gm", state.get("scene") or ""
    ears = None if sound is None else Ears(sound_of(version, sound) if here else None, state.get("flags") or {})
    if p is not None:
        _scene(view, version, state, p, have, gm)
        if sound is not None and ears is not None and here:
            view["sound"] = {"pack": sound.id, "silent": ears.of is None} | (_place(view, state, p, ears.of, gm) if ears.of else {})
    pause = (state.get("pause") or {})
    data = pause.get("data") or {}
    if pause.get("kind") == "narrative" and isinstance(view.get("pause"), dict):
        ref = data.get("ref")
        targets = [view["pause"], (view.get("world") or {}).get("narrative")]
        if gm and isinstance(view["pause"].get("data"), dict):
            view["pause"]["data"].pop("audio", None)
        for d in targets:
            if isinstance(d, dict):
                if ref is None:         # opened by an older build: its words are known, where they are said is not
                    a = _old_pause(p, version, data, have) if ears is None else None
                    d["audio"] = a
                else:
                    _line(d, ref, data.get("play"), view, version, p, sid, have, gm, ears=ears)
                    d.setdefault("audio", None)
    talk = ((state.get("world") or {}).get("dialogue") or {}).get("active")
    d = (view.get("world") or {}).get("dialogue")
    if talk and isinstance(d, dict):
        again = bool(talk.get("again")) or (talk.get("play") is None and not (talk.get("render") or {}).get("audio"))
        _line(d, f"d:{talk['dialogue']}#{talk['node']}", talk.get("play") or f"{talk['id']}.{talk['step']}", view, version, p,
              sid, have, gm, again, ears)
    for e in view.get("chronicle") or ():
        _public_entry(e, gm)
    return view


def _old_pause(p: Pack | None, version: dict, data: dict, have: Iterable[str] | None) -> str | None:
    """It does not say whose words these are; the edition does, when it has them with this very recording."""
    text, audio = data.get("text") or "", data.get("audio")
    if not audio:
        return None
    who = {x.speaker for x in lines(version).values() if x.audio == audio and x.text == text} or {None}
    return voice_of(p, Line("", text, who.pop(), audio), have)[0] if len(who) == 1 else None


def _public_entry(e: dict, gm: bool) -> None:
    """The journal of a player names no node and no answer of the script: their names tell how a riddle ends."""
    data = e.get("data")
    if gm or not isinstance(data, dict):
        return
    if e.get("kind") in ("dialogue_node", "dialogue_choice", "dialogue_already_done"):
        e["data"] = {k: v for k, v in data.items() if k not in ("node", "option")}
    elif e.get("kind") == "quest_started" and "origin" in data:         # «trigger:…», «dialogue:…:…»
        e["data"] = {k: v for k, v in data.items() if k != "origin"}
    elif "audio" in data:
        e["data"] = {k: v for k, v in data.items() if k != "audio"}


def sounds(raw: list[dict], version: dict) -> bool:
    """Is anything bound to what happened in this log (else no view is needed to read it)?"""
    p = pack(version["campaign"]["id"])
    return p is not None and any(e.get("kind") == "moment" and (e.get("data") or {}).get("ref") in p.cues for e in raw)


def dress_log(entries: list[dict], raw: list[dict], view: dict, state: dict, version: dict, viewers: list[str],
              have: Iterable[str] | None = None, live: bool = True, sound: soundpack.SoundPack | None = None, here: bool = False) -> list[dict]:
    """The log of a delivery. ``entries``: what these viewers may read, ``raw``: all of it. A moment that has cues
    becomes one ``cue`` entry with the number it has in the journal — only in a live delivery: whoever connects or
    loads a game later sees the state and never hears the past."""
    if not told(version):
        return entries
    gm = "gm" in viewers
    ears = None if sound is None else Ears(sound_of(version, sound) if here else None, state.get("flags") or {})
    out = [dict(e) for e in entries if e.get("kind") != "moment"]
    for e in out:
        data = e.get("data")
        if e.get("kind") == "narrate" and isinstance(data, dict) and data.get("key"):
            x = lines(version).get(data["key"])
            e["data"] = {k: v for k, v in data.items() if k != "audio"}
            if x and (ears is None or e.get("audience", "all") == "all"):
                _voice(e["data"], pack(version["campaign"]["id"]), x, have, ears, view)
        else:
            _public_entry(e, gm)
    p = pack(version["campaign"]["id"])
    if live and p is not None:
        sid = state.get("scene") or ""
        st = p.scenes.get(sid)
        fits = st is not None and st.geometry == geometry(_scene_map(version, sid)[1])
        for e in raw:
            data = e.get("data") or {}
            if e.get("kind") != "moment" or data.get("scene") != sid or data.get("ref") not in p.cues:
                continue
            if data.get("hero") and not gm and f"hero:{data['hero']}" not in viewers:
                continue                                       # a private talk is heard by its owner alone
            if c := _put(p.cues[data["ref"]], view, sid, have, fits):
                out.append({"seq": e["seq"], "kind": "cue", "audience": "all",
                            "data": {"key": line_key(version["campaign"]["id"], data["ref"]), "play": data.get("play"), "cues": c}})
        out.sort(key=lambda e: e.get("seq") or 0)
    return out


# ------------------------------------------------------------------ check of the files against the campaign

def read_edition(folder: Path) -> dict:
    """The campaign of a folder as an edition (without publishing it): enough for ``lines`` and ``geometry``."""
    load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    maps = [load(f) for f in sorted((folder / "maps").glob("*.json"))]
    return {"campaign": load(folder / "campaign.json"), "defs": {d["id"]: d for d in load(folder / "defs.json")["definitions"]},
            "maps": {f"{m['id']}@{m.get('version', 1)}": m for m in maps}}


def verify(folder: Path, stage_folder: Path | None = None) -> dict[str, Any]:
    """Everything the files bind, against the campaign as it is now: which bindings hold and which do not, and why."""
    v = read_edition(folder)
    cid = v["campaign"]["id"]
    p = read_pack(cid, stage_folder or folder, folder) or Pack(cid)
    man = _json(folder / "media" / "asset_manifest.json", []) or {}
    sound = {a["id"]: a.get("sha256") for a in man.get("assets") or () if isinstance(a, dict) and a.get("id")}
    have = set(sound)
    by_ref = {x.ref: x for x in lines(v).values()}
    moments = {r.rsplit("#", 1)[0] for r in by_ref if not r.startswith(("d:", "p:", "a:"))} | set(_moments(v))
    out: dict[str, Any] = {"campaign": cid, "fixture": p.fixture, "problems": list(p.problems), "voice": {}, "unknown": [],
                           "missing_assets": set(), "missing_at": {}, "geometry": {}, "places": []}
    if p.index is None and (n := sum(1 for x in by_ref.values() if x.audio)):
        out["problems"].append(f"voice_index.json: not there, {n} recordings of the campaign itself stay silent")
    for ref, b in p.voice.items():
        x = by_ref.get(ref)
        how = "unknown" if x is None else voice_of(p, x, None)[1]
        how = "stale" if how in ("own", "unproven") else how
        out["voice"].setdefault(how, []).append(ref)
        if b.audio not in have:
            out["missing_assets"].add(b.audio)
        elif b.audio_sha != sound[b.audio]:         # the file is another take than the one that was approved
            out["voice"].setdefault("other_sound", []).append(ref)
    if p.roles is not None:
        out["unknown"] += [f"role of {r}" for r, x in by_ref.items() if x.text.strip() and role_of(p, x) is None]
        out["unknown"] += [f"roles.json line {r}" for r in p.roles.lines if r not in by_ref]
    out["unknown"] += [f"cues {r}" for r in p.cues if r not in by_ref and r not in moments]
    out["unknown"] += [f"text_only {r}" for r in sorted(p.text_only) if r not in by_ref]
    scenes = {s["id"] for s in v["campaign"]["scenes"]}
    for sid in {*p.scenes, *p.looks} - scenes:
        out["unknown"].append(f"scene {sid}")
    out["unknown"] += _unheard(v, p, set(by_ref), scenes)
    for sid in sorted(scenes & {*p.scenes, *p.looks}):
        sd, m = _scene_map(v, sid)
        now = geometry(m)
        for name, x in (("stage", p.scenes.get(sid)), ("looks", p.looks.get(sid))):
            if x is not None and x.geometry != now:
                out["geometry"][f"{name} {sid}"] = {"file": x.geometry, "map": now}
        st = p.scenes.get(sid)
        if st is None:
            continue
        known = {x.id for x in p.looks[sid].looks} if sid in p.looks else set()
        out["unknown"] += [f"look {sid}/{n}" for n in st.looks if n not in known]
        where = {pl["id"]: pl for pl in (*(sd.get("placements") or ()), *(m.get("objects") or ()))}
        for d in (st.base, *st.looks.values()):
            out["missing_assets"] |= {a for a in (d.music, d.bed, d.image, *(x.art for x in d.pieces.values() if x)) if a and a not in have}
            for n, x in d.pieces.items():
                if x and x.at and (where.get(x.at) or {}).get("ref") != x.ref:
                    out["places"].append(f"{sid}/{n}: {x.at} is {(where.get(x.at) or {}).get('ref')}, not {x.ref}")
    for home, ref, cs in [*((None, r, c) for r, c in p.cues.items()), *((None, f"event {k}", c) for k, c in p.events.items()),
                          *((sid, f"scene {sid} event {k}", c) for sid, st in p.scenes.items() for k, c in st.events.items())]:
        for c in cs:
            if c.sound and c.sound not in have:
                out["missing_assets"].add(c.sound)
                out["missing_at"].setdefault(c.sound, []).append(f"{ref}/{c.id}")
            if c.at:
                sid, _, pl = c.at.partition("/")
                sd, m = _scene_map(v, sid)
                if pl not in {x["id"] for x in (*(sd.get("placements") or ()), *(m.get("objects") or ()))}:
                    out["places"].append(f"{ref}/{c.id}: no placement {c.at}")
                elif home is not None and sid != home:      # an event of a scene is only ever shown in that scene
                    out["places"].append(f"{ref}/{c.id}: {c.at} is not in this scene")
    out["missing_assets"] = sorted(out["missing_assets"])
    out["coverage"] = {k: n for k, n in _count(p, by_ref.values(), have).items()}
    out["ok"] = not (out["problems"] or out["unknown"] or out["missing_assets"] or out["geometry"] or out["places"]
                     or set(out["voice"]) - {"bound"})
    return out


def _unheard(v: dict, p: Pack, refs: set[str], scenes: set[str]) -> list[str]:
    """B5.4: what ``sounds.json`` names and the campaign (or its pictures) does not have."""
    said, places = {r for r in refs}, [*p.air, *p.going, *p.signs]
    whens = [*(x.when for xs in p.heard.values() for x in xs), *(x.when for x in (*p.air, *p.going)), *p.silent.values()]
    known = set(re.findall(r'"([A-Za-z0-9_]+)"', json.dumps(v, ensure_ascii=False)))
    out = [f"sounds {r}" for r in (*p.heard, *p.silent) if r not in said]
    out += [f"sounds {r}: cue {x.cue}" for r, xs in p.heard.items() for x in xs if x.cue and x.cue not in {c.id for c in p.cues.get(r, ())}]
    out += [f"sounds of scene {x}" for x in (*(x.scene for x in places), *p.ground) if x not in scenes]
    out += [f"sounds of line {n}" for x in (*p.air, *p.going) for n in (*x.lines, *getattr(x, "but", ())) if not _said_by(n, said)]
    return out + sorted({f"sounds: flag {f}" for w in whens for f in (*w.all, *w.none) if f not in known})


def _moments(v: dict) -> Iterator[str]:
    for s in v["campaign"]["scenes"]:
        yield from (f"t:{s['id']}/{t['id']}" for t in s.get("triggers") or () if t.get("ops"))
    for did, d in v["defs"].items():
        if d["kind"] == "dialogue":
            for n in d["nodes"]:
                for o in n.get("options") or ():
                    if o.get("ops"):
                        yield f"o:{did}#{n['id']}/{o['id']}"
                    if o.get("fail_ops"):
                        yield f"o:{did}#{n['id']}/{o['id']}!"
        elif d["kind"] in ("quest", "event", "world_object") and (d.get("rewards") or d.get("ops") or d.get("trap")):
            yield f"{ {'quest': 'q', 'event': 'e', 'world_object': 'w'}[d['kind']] }:{did}"


def _count(p: Pack, said: Iterable[Line], have: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in said:
        how = voice_of(p, x, have)[1]
        out[how] = out.get(how, 0) + 1
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    from app.game import builtin_campaigns as b
    a = argparse.ArgumentParser(prog="python -m app.game.stage", description="Check stage.json / looks.json, or list the lines they may bind")
    a.add_argument("what", choices=("check", "keys"))
    a.add_argument("campaign")
    a.add_argument("--stage", type=Path, help="folder with another stage.json / looks.json")
    a.add_argument("--src", type=Path, help="folder of the campaign (default: the shipped one)")
    n = a.parse_args(argv)
    folder = n.src or b.CAMPAIGNS_DIR / n.campaign
    if n.what == "keys":
        p = read_pack(n.campaign, n.stage or folder, folder)
        for k, x in lines(read_edition(folder)).items():
            print(json.dumps({"ref": x.ref, "key": k, "sha": sha(x.text), "text_id": x.text_id, "speaker": x.speaker, "role": role_of(p, x),
                              "locale": p.roles.locale if p and p.roles else None,
                              "scope": voices.scope_of(x.ref, p.text_only if p else frozenset()), "text": x.text}, ensure_ascii=False))
        return 0
    r = verify(folder, n.stage)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
