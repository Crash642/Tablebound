"""Content pack manifest v1 (A1.1, ADR-0009) — a pure validator, no I/O.

A pack is a directory with `manifest.json`. A resource is referenced only by `<pack>:<asset>`;
the file path inside the pack is known to the server alone (taken from a validated manifest).
Every problem is reported with the path to the field, e.g. `assets[2].license.source_url`.

Night slice (2026-12-16): image categories are importable; audio categories are part of the
schema but refused at import (`unsupported_media`) until an audio decoder dependency is approved.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

APP_VERSION = (0, 3, 0)  # the content API level of this build, for requires.tablebound
PACK_ID = r"^[a-z0-9]+(\.[a-z0-9_]+)+$"
ASSET_ID = r"^[a-z0-9_.\-]{1,64}$"
REF = re.compile(r"^([a-z0-9]+(?:\.[a-z0-9_]+)+):([a-z0-9_.\-]{1,64})$")
CONTEXT = r"^[a-z0-9_]+(\.[a-z0-9_]+){0,7}$"
SEMVER = r"^\d{1,4}\.\d{1,4}\.\d{1,4}$"
HEX64 = r"^[0-9a-f]{64}$"

IMAGE_CATEGORIES = ("map", "tile", "portrait", "token", "item_icon", "ability_icon", "illustration", "vfx")
AUDIO_CATEGORIES = ("music", "ambience", "sfx")
CATEGORIES = IMAGE_CATEGORIES + AUDIO_CATEGORIES
MIMES = {
    "map": {"image/webp", "image/png"}, "tile": {"image/webp", "image/png"},
    "portrait": {"image/webp", "image/png"}, "token": {"image/webp", "image/png"},
    "item_icon": {"image/webp", "image/png"}, "ability_icon": {"image/webp", "image/png"},
    "illustration": {"image/webp", "image/jpeg"}, "vfx": {"image/webp"},
    "music": {"audio/ogg"}, "ambience": {"audio/ogg"}, "sfx": {"audio/ogg"},
}
ALPHA_REQUIRED = {"token", "item_icon", "ability_icon"}
SQUARE_REQUIRED = {"token", "item_icon", "ability_icon"}
ALLOWED_LICENSES = {"CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "OFL-1.1", "MIT"}
USER_LICENSE = "LicenseRef-user-local"  # user uploads: "own, do not distribute"
MAX_FALLBACK_CHAIN = 4


class Problem(BaseModel):
    path: str
    code: str
    message: str


class ManifestError(Exception):
    def __init__(self, problems: list[Problem]):
        super().__init__("; ".join(f"{p.path}: {p.message}" for p in problems[:5]))
        self.problems = problems


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


LocText = str | dict[Literal["ru", "en"], str]


def loc(text: LocText | None, lang: str = "ru") -> str | None:
    """Localized field with fallback: requested language -> ru -> en -> None."""
    if text is None or isinstance(text, str):
        return text
    return text.get(lang) or text.get("ru") or text.get("en")


class License(_M):
    spdx: str = Field(min_length=2, max_length=64)
    author: str = Field(min_length=1, max_length=120)
    original: bool
    source_url: str | None = Field(None, max_length=300)
    attribution: str | None = Field(None, max_length=500)
    retrieved: str | None = Field(None, max_length=32)


class Provenance(_M):
    original: bool = True
    method: Literal["procedural", "hand", "ai", "photo", "converted", "unknown"]
    tool: str | None = Field(None, max_length=200)
    model: str | None = Field(None, max_length=120)
    created: str | None = Field(None, max_length=32)


class MapMeta(_M):
    width_px: int = Field(gt=0, le=20000)
    height_px: int = Field(gt=0, le=20000)
    cell_px: int = Field(gt=2, le=2000)
    grid_baked: bool = False
    origin_px: tuple[int, int] = (0, 0)


class AssetEntry(_M):
    id: str = Field(pattern=ASSET_ID)
    category: Literal[CATEGORIES]  # type: ignore[valid-type]
    file: str = Field(min_length=1, max_length=200)
    sha256: str = Field(pattern=HEX64)
    bytes: int = Field(gt=0, le=64 * 1024 * 1024)
    mime: str = Field(max_length=40)
    title: LocText | None = None
    tags: list[str] = Field(default_factory=list, max_length=40)
    context: list[str] = Field(default_factory=list, max_length=8)  # overrides the pack contexts
    map: MapMeta | None = None
    fallback: str | None = None
    provenance: Provenance | None = None
    license: License | None = None
    spoiler: bool = False


class Requires(_M):
    tablebound: str = Field(">=0.3", max_length=40)
    packs: dict[str, str] = Field(default_factory=dict)


class Manifest(_M):
    manifest_version: Literal[1]
    id: str = Field(pattern=PACK_ID)
    version: str = Field(pattern=SEMVER)
    title: LocText
    requires: Requires = Field(default_factory=Requires)
    style: str | None = Field(None, max_length=60)
    contexts: list[str] = Field(default_factory=list, max_length=8)
    license_default: License | None = None
    assets: list[AssetEntry] = Field(default_factory=list, max_length=2000)
    entities: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)  # validated by app.content

    def ref(self, asset_id: str) -> str:
        return f"{self.id}:{asset_id}"


# --- versions --------------------------------------------------------------------------------

def parse_version(v: str) -> tuple[int, int, int]:
    parts = [int(x) for x in v.split(".")]
    return tuple((parts + [0, 0, 0])[:3])  # type: ignore[return-value]


_CMP = re.compile(r"^(>=|<=|>|<|=|==)?\s*(\d{1,4}(?:\.\d{1,4}){0,2})$")


def satisfies(version: tuple[int, int, int], spec: str) -> bool:
    """`>=0.3 <1`-style ranges (space separated, all must hold). Raises ValueError on bad syntax."""
    terms = spec.split()
    if not terms:
        raise ValueError("empty range")
    for t in terms:
        m = _CMP.match(t)
        if not m:
            raise ValueError(f"bad range term {t!r}")
        op, want = m.group(1) or "=", parse_version(m.group(2))
        ok = {">=": version >= want, "<=": version <= want, ">": version > want, "<": version < want,
              "=": version == want, "==": version == want}[op]
        if not ok:
            return False
    return True


# --- validation --------------------------------------------------------------------------------

def safe_relpath(p: str) -> bool:
    """Plain relative POSIX path inside the pack: no absolute, drive, backslash, '..', '.', empty parts."""
    if p.startswith("/") or "\\" in p or ":" in p or p != p.strip():
        return False
    parts = p.split("/")
    return all(x and x not in (".", "..") and not x.startswith(".") for x in parts) and len(parts) <= 6


def _license_problems(lic: License | None, path: str) -> list[Problem]:
    if lic is None:
        return [Problem(path=path, code="license_missing", message="нет лицензии ни у ресурса, ни у пакета")]
    out = []
    if lic.spdx != USER_LICENSE and lic.spdx not in ALLOWED_LICENSES:
        code = "license_nc_nd" if any(x in lic.spdx.upper() for x in ("-NC", "-ND")) else "license_not_allowed"
        out.append(Problem(path=f"{path}.spdx", code=code, message=f"лицензия {lic.spdx} не разрешена"))
    if not lic.original:
        for f in ("source_url", "retrieved"):
            if not getattr(lic, f):
                out.append(Problem(path=f"{path}.{f}", code="third_party_metadata",
                                   message="для стороннего ресурса поле обязательно"))
        if lic.spdx.startswith("CC-BY") and not lic.attribution:
            out.append(Problem(path=f"{path}.attribution", code="third_party_metadata",
                               message="лицензия требует атрибуции"))
    if lic.source_url and not re.match(r"^https?://", lic.source_url):
        out.append(Problem(path=f"{path}.source_url", code="bad_url", message="источник — только как http(s)-адрес"))
    return out


def validate_manifest(raw: dict[str, Any], core_categories: dict[str, str] | None = None) -> Manifest:
    """Structure + every rule that needs no files. `core_categories` = {ref: category} of tb.core,
    for fallback chains. Raises ManifestError with all problems found."""
    try:
        m = Manifest.model_validate(raw)
    except ValidationError as e:
        raise ManifestError([Problem(path=".".join(str(x) for x in err["loc"]) or "(root)", code="schema",
                                     message=str(err["msg"]).removeprefix("Value error, "))
                             for err in e.errors()[:20]]) from None
    probs: list[Problem] = []
    if not satisfies_safe(m.requires.tablebound):
        probs.append(Problem(path="requires.tablebound", code="incompatible_app",
                             message=f"пакет требует Tablebound {m.requires.tablebound}"))
    for pid, rng in m.requires.packs.items():
        if not re.match(PACK_ID, pid):
            probs.append(Problem(path=f"requires.packs.{pid}", code="bad_pack_id", message="неверный id пакета"))
        try:
            satisfies((0, 0, 0), rng)
        except ValueError:
            probs.append(Problem(path=f"requires.packs.{pid}", code="bad_range", message=f"неверный диапазон {rng!r}"))
    for i, c in enumerate(m.contexts):
        if not re.match(CONTEXT, c):
            probs.append(Problem(path=f"contexts[{i}]", code="bad_context", message="контекст вида fantasy.kingdom.village"))
    seen: set[str] = set()
    own = {m.ref(a.id): a.category for a in m.assets}
    for i, a in enumerate(m.assets):
        p = f"assets[{i}]"
        if a.id in seen:
            probs.append(Problem(path=f"{p}.id", code="duplicate_id", message=f"повторяющийся id {a.id}"))
        seen.add(a.id)
        if not safe_relpath(a.file):
            probs.append(Problem(path=f"{p}.file", code="unsafe_path", message="только относительный путь внутри пакета"))
        if a.mime not in MIMES[a.category]:
            probs.append(Problem(path=f"{p}.mime", code="bad_mime", message=f"{a.mime} не подходит для {a.category}"))
        if (a.category == "map") != (a.map is not None):
            probs.append(Problem(path=f"{p}.map", code="map_meta", message="геометрия карты обязательна только для map"))
        if a.map and (a.map.width_px % a.map.cell_px or a.map.height_px % a.map.cell_px) and not a.map.grid_baked:
            probs.append(Problem(path=f"{p}.map", code="map_meta", message="размер карты не кратен клетке"))
        for j, c in enumerate(a.context):
            if not re.match(CONTEXT, c):
                probs.append(Problem(path=f"{p}.context[{j}]", code="bad_context", message="неверный контекст"))
        if not (a.context or m.contexts):
            probs.append(Problem(path=f"{p}.context", code="no_context", message="ресурс без контекста"))
        probs += _license_problems(a.license or m.license_default, f"{p}.license")
        if a.provenance and a.provenance.method == "ai" and not (a.provenance.tool and a.provenance.created):
            probs.append(Problem(path=f"{p}.provenance", code="provenance", message="для AI-ресурса нужны tool и created"))
    probs += _fallback_problems(m, own, core_categories or {})
    if probs:
        raise ManifestError(probs)
    return m


def satisfies_safe(spec: str) -> bool:
    try:
        return satisfies(APP_VERSION, spec)
    except ValueError:
        return False


def _fallback_problems(m: Manifest, own: dict[str, str], core: dict[str, str]) -> list[Problem]:
    """Every chain must end at a tb.core resource of the same category within MAX_FALLBACK_CHAIN
    steps; cycles (a->b->a, self) are errors. Chains through other packs are checked at import."""
    probs = []
    nxt = {m.ref(a.id): a.fallback for a in m.assets}
    for i, a in enumerate(m.assets):
        if a.fallback is None:
            continue
        p = f"assets[{i}].fallback"
        if not REF.match(a.fallback):
            probs.append(Problem(path=p, code="bad_ref", message="ссылка вида pack:asset"))
            continue
        cur, steps, seen = a.fallback, 0, {m.ref(a.id)}
        while True:
            steps += 1
            if cur in seen:
                probs.append(Problem(path=p, code="fallback_cycle", message=f"цикл fallback через {cur}"))
                break
            if steps > MAX_FALLBACK_CHAIN:
                probs.append(Problem(path=p, code="fallback_chain", message="цепочка fallback длиннее 4"))
                break
            seen.add(cur)
            if cur in core:
                if core[cur] != a.category:
                    probs.append(Problem(path=p, code="fallback_category", message="fallback другой категории"))
                break
            if cur in own:
                if own[cur] != a.category:
                    probs.append(Problem(path=p, code="fallback_category", message="fallback другой категории"))
                    break
                n = nxt.get(cur)
                if n is None:
                    probs.append(Problem(path=p, code="fallback_end", message="цепочка обязана заканчиваться ресурсом tb.core"))
                    break
                cur = n
                continue
            if cur.startswith(f"{m.id}:"):
                probs.append(Problem(path=p, code="fallback_missing", message=f"{cur} нет в пакете"))
            elif not cur.startswith("tb.core:"):
                probs.append(Problem(path=p, code="fallback_end", message="цепочка обязана заканчиваться ресурсом tb.core"))
            else:
                probs.append(Problem(path=p, code="fallback_missing", message=f"{cur} нет в tb.core"))
            break
    return probs
