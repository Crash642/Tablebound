"""Additional rules-v2 endpoints, mounted under /api/v2 next to app/api/v2.py.

- POST /autobalance               {kind, request} -> proposal / refusal; {definition} (or a bare definition) ->
                                  assessment of an existing draft (app.game.autobalance, the single function).
- POST /library/validate          {definition} (or a bare definition): schema + references + uniqueness dry-run
                                  + autobalance assessment. Nothing is written.
- GET  /modules                   honest status of optional local components (LLM runtime, Silero, Qwen
                                  VoiceDesign) + a hardware summary; never imports heavy libraries, never loads a
                                  model, never installs anything.
- GET/PUT /assets/{id}/license  {license, author?, attribution?}: the licence of an image uploaded in the Workshop
                                  (POST /api/assets writes none, so an export used to drop it silently as
                                  `media_license_unknown`). Only distributable licences (transfer.DISTRIBUTABLE,
                                  e.g. `original` = the author's own work) are accepted; CC BY needs an attribution.
- POST /playthroughs/test-from-draft {campaign_id, scene?, heroes?}: publishes the CURRENT DRAFT into a hidden
                                  test version (never in /catalog nor in the versions list, never saved) and
                                  starts an editor-test playthrough of it; validation errors refuse.

Every route is GM-on-this-computer only (never over LAN), like the Workshop routes of v2.py. Issues carry a
machine `code`, `params` and the English `message`; with `Accept-Language: ru` a Russian `text` is added
(app.game.issue_texts). Errors: {"error": {"code", "message", "params"}}.
"""

from __future__ import annotations

import ctypes
import functools
import importlib.util
import json
import logging
import os
import platform
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.game import autobalance, issue_texts
from app.game import rules as rules_mod
from app.game.catalog import Catalog
from app.game.validate import idle_card
from app.services.lan import is_lan
from app.store.db import DefinitionRow, Store
from app.store.errors import Invalid, StoreError
from app.store.library import DEFINITION, Library, validate_definition
from app.store.playthroughs import Actor, Playthroughs
from app.store.refs import TARGET_LITERALS, candidate_def_refs

log = logging.getLogger("tablebound.api")


class AssetLicenseIn(BaseModel):
    license: str = Field(min_length=1, max_length=40)
    author: str = Field(default="", max_length=120)
    attribution: str = Field(default="", max_length=2000)


class AutobalanceIn(BaseModel):
    model_config = {"extra": "allow"}
    kind: str | None = None
    request: dict | None = None
    definition: dict | None = None
    ruleset: str | None = Field(default=None, max_length=64)


class TestFromDraftIn(BaseModel):
    campaign_id: str = Field(max_length=96)
    scene: str | None = Field(default=None, max_length=64)
    heroes: list[dict] | None = Field(default=None, max_length=8)
    dice_mode: str = Field(default="digital", pattern=r"^(digital|physical)$")


class _Denied(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _err(status: int, code: str, message: str, **params: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "params": params}})


def _lang(request: Request) -> str:
    return "ru" if issue_texts.wants_ru(request.headers.get("accept-language")) else "en"


def _issue_out(i: dict, lang: str) -> dict:
    i = dict(i)
    if i.get("level") == "info":
        i["level"] = "ok"            # the client Issue type knows error / warning / ok
    return issue_texts.localize(i, lang)


# ================================================================ optional modules

AI_NEED = ("Запустите локальный OpenAI-совместимый runtime (llama.cpp server, Ollama или LM Studio) на этом "
           "компьютере и задайте TABLEBOUND_AI_URL=http://127.0.0.1:<порт>/v1 и TABLEBOUND_AI_MODEL=<модель>.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # never follow: it could leave this computer
        raise urllib.error.URLError("redirect refused")


def _probe_runtime(base: str, timeout: float) -> tuple[bool, str]:
    """GET <base>/models on loopback, no proxy, no redirects. Lists models only; loads nothing."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(urllib.request.Request(f"{base.rstrip('/')}/models"), timeout=timeout) as r:
            return 200 <= r.status < 300, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, type(e).__name__


def _llm_status(env: dict[str, str], probe: bool, timeout: float) -> dict:
    url, model = env.get("TABLEBOUND_AI_URL"), env.get("TABLEBOUND_AI_MODEL")
    base = {"id": "llm", "name": "Локальная языковая модель", "kind": "llm", "enabled": False, "license": None,
            "size_mb": None}
    if not (url and model):
        return base | {"status": "not_installed", "installed": False, "available": False, "reason": "not_configured",
                       "need": AI_NEED, "detail": "TABLEBOUND_AI_URL / TABLEBOUND_AI_MODEL не заданы"}
    u = urlparse(url)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost", "::1"):
        return base | {"status": "unavailable", "installed": True, "available": False, "reason": "not_loopback",
                       "need": "Адрес runtime должен быть http://127.0.0.1:<порт> — запросы не покидают компьютер.",
                       "detail": "адрес не на этом компьютере"}
    info = base | {"installed": True, "enabled": True, "model": model, "endpoint": f"{u.hostname}:{u.port or 80}"}
    if not probe:
        return info | {"status": "installed", "available": None, "reason": "not_probed", "need": None,
                       "detail": "настроено; доступность не проверялась"}
    ok, detail = _probe_runtime(url, timeout)
    if ok:
        return info | {"status": "installed", "available": True, "reason": None, "need": None, "detail": detail}
    return info | {"status": "unavailable", "available": False, "reason": "runtime_not_responding",
                   "need": "Запустите локальный runtime по указанному адресу.", "detail": detail}


def _has_package(name: str) -> bool:
    """Is a package importable in this interpreter? find_spec only: nothing is imported."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _model_dir(env_key: str, data_dir: Path, sub: str, env: dict[str, str]) -> Path | None:
    for cand in (env.get(env_key), str(data_dir / "modules" / sub)):
        if cand and Path(cand).is_dir():
            return Path(cand)
    return None


def _dir_size_mb(p: Path, limit: int = 2000) -> float:
    total = 0
    for i, f in enumerate(p.rglob("*")):
        if i > limit:
            break
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            continue
    return round(total / 2 ** 20, 1)


def _tts_status(mid: str, name: str, env_key: str, sub: str, patterns: tuple[str, ...], packages: tuple[str, ...],
                license_: str, data_dir: Path, env: dict[str, str]) -> dict:
    base = {"id": mid, "name": name, "kind": "tts", "enabled": False, "license": license_}
    folder = _model_dir(env_key, data_dir, sub, env)
    files = [] if folder is None else [f for pat in patterns for f in folder.glob(pat)]
    need_model = (f"Положите файлы модели в папку {env_key} или «<папка данных>/modules/{sub}» "
                  f"(ожидаются: {', '.join(patterns)}). TABLEBOUND ничего не скачивает сам.")
    if not files:
        return base | {"status": "not_installed", "installed": False, "available": False, "size_mb": None,
                       "reason": "model_files_missing" if folder else "not_found", "need": need_model,
                       "detail": "папка найдена, файлов модели нет" if folder else "локальная папка модели не найдена"}
    missing = [p for p in packages if not _has_package(p)]
    size = _dir_size_mb(folder)  # type: ignore[arg-type]
    if missing:
        return base | {"status": "unavailable", "installed": True, "available": False, "size_mb": size,
                       "reason": "runtime_missing", "need": "В окружении TABLEBOUND нет пакетов: " + ", ".join(missing),
                       "detail": f"файлы модели найдены ({len(files)})"}
    return base | {"status": "installed", "installed": True, "available": False, "size_mb": size,
                   "reason": "playback_not_integrated",
                   "need": "Озвучивание в игре в этой версии ещё не подключено; модель не загружается.",
                   "detail": f"файлы модели и пакеты найдены ({len(files)})"}


def _memory() -> dict:
    try:
        if sys.platform == "win32":
            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
                return {"total_mb": m.ullTotalPhys // 2 ** 20, "available_mb": m.ullAvailPhys // 2 ** 20}
        elif hasattr(os, "sysconf"):
            pg, tot = os.sysconf("SC_PAGE_SIZE"), os.sysconf("SC_PHYS_PAGES")
            av = os.sysconf("SC_AVPHYS_PAGES") if "SC_AVPHYS_PAGES" in os.sysconf_names else None
            return {"total_mb": pg * tot // 2 ** 20, "available_mb": pg * av // 2 ** 20 if av else None}
    except (OSError, ValueError, AttributeError):
        pass
    return {"total_mb": None, "available_mb": None}


def hardware_summary(data_dir: Path, hardware: Any = None) -> dict:
    try:
        du = shutil.disk_usage(data_dir)
        disk = {"free_mb": du.free // 2 ** 20, "total_mb": du.total // 2 ** 20}
    except OSError:
        disk = {"free_mb": None, "total_mb": None}
    return {"os": platform.system(), "os_release": platform.release(), "machine": platform.machine(),
            "cpu_logical": os.cpu_count(), "memory": _memory(), "disk_data_folder": disk,
            "gpu": {"detected": None, "reason": "not_probed",
                    "detail": "видеокарта не определяется без драйверных утилит; ограничения GPU/VRAM не применяются"},
            "limits": {"hard_caps": False, "detail": "жёсткие лимиты CPU/RAM для модулей не поддерживаются"},
            "projection_profile": getattr(hardware, "active_id", None)}


def detect_modules(data_dir: Path, env: dict[str, str] | None = None, *, probe: bool = True,
                   timeout: float = 1.0) -> list[dict]:
    env = dict(os.environ if env is None else env)
    return [
        _llm_status(env, probe, timeout),
        _tts_status("silero", "Silero TTS (русская речь)", "TABLEBOUND_SILERO_DIR", "silero", ("*.pt",), ("torch",),
                    "CC BY-NC-SA 4.0 (некоммерческая)", data_dir, env),
        _tts_status("qwen_voice", "Qwen VoiceDesign (дизайн голоса)", "TABLEBOUND_QWEN_VOICE_DIR", "qwen_voice",
                    ("*.safetensors",), ("torch", "transformers"), "см. карточку модели", data_dir, env),
    ]


# ================================================================ router

def build_router(store: Store, principal: Callable[[Request], Any], *, playthroughs: Playthroughs | None = None,
                 hardware: Any = None, env: dict[str, str] | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/v2")
    lib = Library(store)
    plays = playthroughs or Playthroughs(store)
    cache: dict[str, Any] = {}

    def author(request: Request) -> Any:
        if is_lan(request.scope):
            raise _Denied(403, "lan_forbidden", "Недоступно по локальной сети")
        p = principal(request)
        if p is None:
            raise _Denied(401, "unauthorized", "Требуется сопряжение устройства")
        if p.role != "gm":
            raise _Denied(403, "forbidden", "Недостаточно прав")
        return p

    def ep(method: str, path: str, **kw):
        deco = getattr(router, method)(path, **kw)

        def wrap(fn):
            @functools.wraps(fn)
            def inner(*a, **k):
                try:
                    return fn(*a, **k)
                except _Denied as d:
                    return _err(d.status, d.code, d.message)
                except StoreError as e:
                    return JSONResponse(status_code=e.status, content=e.body())
            return deco(inner)
        return wrap

    def catalog() -> Catalog:
        """The library as a Catalog, rebuilt only when the current definitions change."""
        with store.sm() as db:
            key = db.execute(select(func.count(), func.max(DefinitionRow.created_at), func.sum(DefinitionRow.version))
                             .where(DefinitionRow.superseded == 0)).one()
        key = repr(tuple(key))
        if cache.get("catalog_key") != key:
            cache["catalog"], cache["catalog_key"] = lib.catalog(), key
        return cache["catalog"]

    def ruleset_of(name: str | None):
        try:
            return rules_mod.load(name or "candidate-1")
        except KeyError:
            raise Invalid("unknown_ruleset", "Неизвестный набор правил", ruleset=name) from None

    # ------------------------------------------------------------ autobalance
    @ep("post", "/autobalance")
    def autobalance_ep(body: AutobalanceIn, request: Request):
        author(request)
        lang = _lang(request)
        rs = ruleset_of(body.ruleset)
        extra = body.model_extra or {}
        if body.request is not None or (body.kind and body.definition is None and "id" not in extra):
            p = autobalance.propose(body.kind or "", body.request or {}, rs, catalog())
            out = p.model_dump()
            out.update(proposal=p.values, explanations=p.explanation, refusal=p.refusal_code,
                       threat=p.values.get("threat"), mode="propose")
            if p.refusal_code:
                out["refusal_text"] = issue_texts.text(p.refusal_code, p.refusal_params, lang,
                                                       p.explanation[0] if p.explanation else p.refusal_code)
            return out
        definition = body.definition if body.definition is not None else {
            k: v for k, v in {"kind": body.kind, **extra}.items() if v is not None}
        a = autobalance.evaluate(definition, rs, catalog())
        out = a.model_dump()
        out["issues"] = [_issue_out(i, lang) for i in out["issues"]]
        out.update(ok=a.verdict in ("ok", "weak", "strong", "not_applicable"), explanations=a.explanation,
                   refusal=next((i.code for i in a.issues if i.level == "error"), None), mode="evaluate",
                   proposal=_suggested_fix(a))
        return out

    # ------------------------------------------------------------ library validate (dry run)
    @ep("post", "/library/validate")
    def library_validate(body: dict, request: Request):
        author(request)
        lang = _lang(request)
        data = body.get("definition") if isinstance(body.get("definition"), dict) else body
        ruleset = body.get("ruleset") if isinstance(body.get("ruleset"), str) else None
        return validate_report(data, ruleset, lang)

    def validate_report(data: Any, ruleset: str | None, lang: str) -> dict:
        issues: list[dict] = []
        try:
            canon = validate_definition(data)
        except Invalid as e:
            issues.append({"level": "error", "code": "schema_invalid", "message": e.message,
                           "params": {k: v for k, v in e.params.items() if k in ("field",)}})
            return _report(issues, None, None, lang)
        known = lib.all_current()
        did, kind = canon["id"], canon["kind"]
        mode = "create"
        cur = known.get(did)
        if cur is not None:
            if cur["kind"] != kind:
                issues.append({"level": "error", "code": "id_kind_conflict",
                               "message": f"id {did} is already used by a {cur['kind']}",
                               "params": {"id": did, "existing_kind": cur["kind"]}})
            else:
                mode = "update"
                issues.append({"level": "ok", "code": "new_version", "message": f"saving creates a new version of {did}",
                               "params": {"id": did, "version": int(cur.get("version", 1)) + 1}})
        taken = lib.name_taken(canon["name"], except_id=did)
        if taken is not None:
            issues.append({"level": "error", "code": "name_taken", "message": f"name '{canon['name']}' is taken",
                           "params": {"name": canon["name"], "existing": {k: taken[k] for k in ("id", "name", "kind")}}})
        for r in sorted(candidate_def_refs(canon) - TARGET_LITERALS - {did}):
            if r not in known:
                issues.append({"level": "error", "code": "ref_missing", "message": f"reference to missing definition {r}",
                               "params": {"ref": r}})
            elif known[r].get("status", "supported") != "supported":
                issues.append({"level": "warning", "code": "ref_not_supported",
                               "message": f"reference to {r} with status {known[r].get('status')}",
                               "params": {"ref": r, "status": known[r].get("status")}})
        if canon.get("status", "supported") != "supported":
            issues.append({"level": "warning", "code": "status_not_supported",
                           "message": f"status {canon['status']}: not launchable", "params": {"status": canon["status"]}})
        cat = catalog()
        idle = idle_card(DEFINITION.validate_python(canon), cat)
        if idle is not None:
            issues.append({"level": "warning", "code": idle[0], "message": idle[1], "params": {"ref": f"«{canon['name']}»"}})
        a = autobalance.evaluate(canon, ruleset_of(ruleset), cat)
        for i in a.issues:
            issues.append(i.model_dump())
        return _report(issues, canon, a, lang, mode)

    # ------------------------------------------------------------ licence of an uploaded image (export)
    def _uploaded(aid: str):
        from app.storage.db import AssetRow
        from app.store.media import _SHA_RE

        if not _SHA_RE.fullmatch(aid or ""):
            raise Invalid("unknown_asset", "Файл не найден", id=str(aid)[:96])
        with store.sm() as db:
            if db.get(AssetRow, aid) is None:
                raise Invalid("unknown_asset", "Файл не найден", id=aid)

    @ep("get", "/assets/{aid}/license")
    def asset_license_get(aid: str, request: Request):
        from app.store.db import AssetMetaRow
        from app.store.transfer import DISTRIBUTABLE

        author(request)
        _uploaded(aid)
        with store.sm() as db:
            m = db.get(AssetMetaRow, aid)
            if m is None:
                return {"id": aid, "license": None, "exportable": False}
            return {"id": aid, "license": m.license, "author": m.author, "attribution": m.attribution,
                    "exportable": m.license in DISTRIBUTABLE}

    @ep("put", "/assets/{aid}/license")
    def asset_license_put(aid: str, body: AssetLicenseIn, request: Request):
        from app.store.db import AssetMetaRow
        from app.store.transfer import DISTRIBUTABLE

        author(request)
        _uploaded(aid)
        lic = body.license.strip().lower()
        if lic not in DISTRIBUTABLE:
            raise Invalid("license_not_distributable", "Эту лицензию нельзя передавать в пакете", license=lic)
        if lic.startswith("cc-by") and not body.attribution.strip():
            raise Invalid("attribution_required", "Для CC BY нужна строка атрибуции", license=lic)
        with store.sm() as db:
            m = db.get(AssetMetaRow, aid)
            if m is None:
                db.add(AssetMetaRow(asset_id=aid, license=lic, author=body.author.strip(),
                                    attribution=body.attribution.strip()))
            else:
                m.license, m.author, m.attribution = lic, body.author.strip(), body.attribution.strip()
            db.commit()
        return {"id": aid, "license": lic, "exportable": True}

    # ------------------------------------------------------------ modules / hardware
    @ep("get", "/modules")
    def modules_ep(request: Request, probe: bool = True):
        author(request)
        return {"core": {"status": "installed", "detail": "ядро TABLEBOUND работает без дополнительных модулей"},
                "modules": detect_modules(store.data_dir, env, probe=probe),
                "hardware": hardware_summary(store.data_dir, hardware),
                "policy": "Модули не скачиваются и не устанавливаются автоматически; модели не загружаются при проверке."}

    # ------------------------------------------------------------ editor test from the current draft
    @ep("post", "/playthroughs/test-from-draft", status_code=201)
    def test_from_draft(body: TestFromDraftIn, request: Request):
        """The Workshop «Тест» button: the one editor-test path (app.play.testplay.create_test, Q21)."""
        from app.play.testplay import DebugIn, create_test
        author(request)
        lang = _lang(request)
        cid = body.campaign_id
        try:
            info = create_test(store, plays, DebugIn(campaign_id=cid, scene_id=body.scene),
                               specs=body.heroes, start=bool(body.heroes), dice_mode=body.dice_mode)
        except Invalid as e:
            if e.code != "test_refused":
                raise
            issues = e.params.get("issues") or []
            log.info("test-from-draft refused for %s", cid)
            return JSONResponse(status_code=422, content={"error": {
                "code": "test_refused", "message": "Черновик не прошёл проверку — тест не запущен",
                "params": {"campaign_id": cid,
                           "issues": [_issue_out(i, lang) for i in issues if i.get("level") == "error"][:100]}}})
        out = dict(info)
        if body.heroes:
            out["start"] = {"status": "committed", "revision": info["revision"], "error": None}
        info2, state = plays.load(info["id"])
        out["state"] = plays.view(info2, state, Actor("gm"), False)
        return out

    return router


def _suggested_fix(a: autobalance.Assessment) -> dict | None:
    for i in a.issues:
        if i.code == "impact_mismatch":
            return {"impact": i.params.get("computed")}
        if i.code == "threat_mismatch":
            return {"threat": i.params.get("computed")}
        if i.code == "potency_mismatch":
            return {"effect": {"potency": i.params.get("expected")}}
    if a.kind == "enemy" and a.threat is not None:
        return {"threat": a.threat}
    if a.kind == "event" and a.impact is not None:
        return {"impact": round(min(10.0, a.impact), 2)}
    return None


def _report(issues: list[dict], canon: dict | None, a: autobalance.Assessment | None, lang: str,
            mode: str | None = None) -> dict:
    out = [_issue_out(i, lang) for i in issues]
    errors = sum(1 for i in out if i["level"] == "error")
    return {"ok": errors == 0, "errors": errors, "warnings": sum(1 for i in out if i["level"] == "warning"),
            "issues": out, "mode": mode, "definition": canon,
            "assessment": None if a is None else a.model_dump(exclude={"issues"}), "written": False}
