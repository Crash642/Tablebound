"""Narration voice-over of the shipped campaigns (§12): Silero v5 RU, speaker aidar, run locally.

    python -m tools.llm voice [--campaign shadow_kingdom] [--force] [--dry]

For every narrative point of the campaign the text is prepared (stress marks for the campaign's own names,
quotes dropped, split into sentences), synthesised by ``silero_worker.py`` inside the separate TTS virtual
environment, written as ``media/<scene>.<point>.voice.ogg`` and bound to the point (``NarrativePoint.audio``).
``media/voice_index.json`` keeps the sha256 of the exact text each file speaks: a changed text is voiced again,
and ``check`` (tests) refuses a file that speaks an older text. The text is always shown as well — the audio is
an addition, never a replacement. The model (CC BY-NC-SA 4.0) and the TTS venv stay outside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGNS = ROOT / "backend" / "content" / "campaigns"
LAB = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "TableboundLab"
TTS_PY = Path(os.environ.get("TABLEBOUND_TTS_PYTHON", str(LAB / "tts-chatterbox" / "Scripts" / "python.exe")))
MODEL = Path(os.environ.get("TABLEBOUND_SILERO_MODEL", str(LAB / "tts-models" / "silero" / "v5_6_ru.pt")))
WORKER = Path(__file__).with_name("silero_worker.py")
SPEAKER = "aidar"
RATE = 48000
INDEX = "voice_index.json"
LICENSE = "cc-by-nc-sa-4.0"
AUTHOR = "Tablebound (озвучка: Silero TTS v5, голос aidar, локально)"
ATTRIBUTION = "Silero Models (snakers4/silero-models), CC BY-NC-SA 4.0 — синтез речи по тексту кампании"

# Stress for the names the model does not know ("+" before the stressed vowel, Silero syntax). Every form that
# occurs in the texts; a word is matched whole, case kept by the replacement.
LEXICON: dict[str, dict[str, str]] = {
    "witches": {
        "Блискавка": "Бл+искавка", "Блискавку": "Бл+искавку", "Блискавки": "Бл+искавки",
        "Катруся": "Катр+уся", "Катрусе": "Катр+усе", "Катрусю": "Катр+усю", "Катруси": "Катр+уси",
        "Ланцюжиха": "Ланцюж+иха", "Ланцюжиху": "Ланцюж+иху", "Ланцюжихи": "Ланцюж+ихи", "Ланцюжихе": "Ланцюж+ихе",
        "Горпина": "Горп+ина", "Горпины": "Горп+ины", "Горпину": "Горп+ину",
        "Серко": "Серк+о", "Явдоха": "Явд+оха", "Явдоху": "Явд+оху", "Явдохи": "Явд+охи",
        "Фёдор": "Ф+ёдор", "кныш": "кн+ыш", "кнышами": "кныш+ами",
    },
    "shadow_kingdom": {
        "Кулл": "К+улл", "Кулла": "К+улла", "Куллу": "К+уллу", "Куллом": "К+уллом",
        "Валузия": "Вал+узия", "Валузию": "Вал+узию", "Валузии": "Вал+узии",
        "Ка-ну": "Ка-н+у", "Брул": "Бр+ул", "Брула": "Бр+ула", "Эаллала": "Эалл+ала",
    },
}


def text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prepare(cid: str, text: str) -> list[str]:
    """The text as the model should read it: names stressed, quotes dropped, one chunk per sentence."""
    s = text.replace("«", "").replace("»", "").replace("„", "").replace("“", "").replace("\u00a0", " ")
    for word, said in LEXICON.get(cid, {}).items():
        s = re.sub(rf"(?<![\w+-]){re.escape(word)}(?![\w-])", said, s)
    s = re.sub(r"\s+", " ", s).strip()
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?…])\s+", s):
        sent = sent.strip()
        if not sent:
            continue
        while len(sent) > 800:                      # the model's single-call limit; cut at a comma
            cut = sent.rfind(",", 0, 800)
            cut = cut if cut > 100 else 800
            out.append(sent[:cut + 1].strip())
            sent = sent[cut + 1:].strip()
        out.append(sent)
    return out


PREFIX = {"witches": "wt", "shadow_kingdom": "sk"}     # the campaigns' own id prefix (maps: wt.map.*, sk.map.*)


def asset_id(cid: str, scene: str, point: str) -> str:
    """Media ids are global in the store: the campaign prefix keeps two campaigns' «hall» apart."""
    return f"{PREFIX.get(cid, cid)}.{scene}.{point}.voice".replace("_", "-").lower()


def points(campaign: dict) -> list[tuple[dict, dict]]:
    return [(s, p) for s in campaign.get("scenes", []) for p in s.get("narrative", [])]


def _aid(*parts: str) -> str:
    return ".".join(parts).replace("_", "-").lower() + ".voice"


def lines(cid: str, campaign: dict, defs: list[dict]) -> dict[str, tuple[list[dict], str]]:
    """U10: what else is spoken in a game without a GM — every node of the campaign's dialogues (the NPC's line)
    and every ``narrate`` op of a scene trigger. asset id → (the dicts that get ``audio``, the exact text)."""
    pre = PREFIX.get(cid, cid)
    out: dict[str, tuple[list[dict], str]] = {}
    for d in defs:
        if d.get("kind") != "dialogue":
            continue
        tail = d["id"][len(pre) + 1:] if d["id"].startswith(pre + ".") else d["id"]
        for n in d.get("nodes", []):
            if n.get("text", "").strip():
                out[_aid(pre, tail, n["id"])] = ([n], n["text"])
    texts = campaign.get("texts", {})
    for s in campaign.get("scenes", []):
        for t in s.get("triggers", []):
            for o in t.get("ops", []):
                text = texts.get(o.get("text_id", ""), "").strip() if o.get("op") == "narrate" else ""
                if text:
                    tid = o["text_id"][len(pre) + 1:] if o["text_id"].startswith(pre + ".") else o["text_id"]
                    aid = _aid(pre, "say", tid)
                    out.setdefault(aid, ([], text))[0].append(o)
    return out


def check(cid: str) -> list[str]:
    """Problems of the campaign's voice-over: a point bound to a file that speaks another text, or is missing."""
    folder = CAMPAIGNS / cid
    camp = json.loads((folder / "campaign.json").read_text(encoding="utf-8"))
    idx_path = folder / "media" / INDEX
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {}
    bad = []
    for s, p in points(camp):
        aid = p.get("audio")
        if not aid:
            continue
        rec = idx.get(aid)
        text = camp.get("texts", {}).get(p["text_id"], "")
        if rec is None or not (folder / "media" / rec["file"]).exists():
            bad.append(f"{s['id']}:{p['id']} audio {aid} has no file")
        elif rec["text_sha"] != text_sha(text):
            bad.append(f"{s['id']}:{p['id']} audio {aid} speaks an older text")
    return bad


def voice_campaign(cid: str, *, force: bool = False, dry: bool = False) -> dict[str, Any]:
    folder = CAMPAIGNS / cid
    media = folder / "media"
    media.mkdir(exist_ok=True)
    cpath = folder / "campaign.json"
    raw = cpath.read_text(encoding="utf-8")
    camp = json.loads(raw)
    idx_path = media / INDEX
    idx: dict[str, dict] = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {}
    texts = camp.get("texts", {})
    dpath = folder / "defs.json"
    draw = dpath.read_text(encoding="utf-8") if dpath.exists() else ""
    ddoc = json.loads(draw) if draw else {"definitions": []}
    defs = ddoc["definitions"] if isinstance(ddoc["definitions"], list) else list(ddoc["definitions"].values())
    todo, plan = [], {}
    for s, p in points(camp):
        text = texts.get(p["text_id"], "").strip()
        if not text:
            continue
        plan[asset_id(cid, s["id"], p["id"])] = ([p], text)
    plan.update(lines(cid, camp, defs))
    for aid, (_, text) in plan.items():
        rec = idx.get(aid)
        fresh = rec and rec["text_sha"] == text_sha(text) and (media / rec["file"]).exists() and not force
        if not fresh:
            todo.append({"aid": aid, "chunks": prepare(cid, text), "out": str(media / f"{aid}.ogg")})
    report: dict[str, Any] = {"campaign": cid, "points": len(points(camp)), "lines": len(plan) - len(points(camp)),
                              "to_voice": len(todo)}
    if dry:
        report["sample"] = todo[:3]
        return report
    if todo:
        if not TTS_PY.exists() or not MODEL.exists():
            report["error"] = "the TTS environment or the Silero model is missing; nothing was voiced"
            return report
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp) / "jobs.json"
            jobs.write_text(json.dumps({"speaker": SPEAKER, "rate": RATE,
                                        "items": [{"chunks": t["chunks"], "out": t["out"]} for t in todo]},
                                       ensure_ascii=False), encoding="utf-8")
            run = subprocess.run([str(TTS_PY), "-X", "utf8", str(WORKER), str(MODEL), str(jobs)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=3600)
        done = {}
        for line in run.stdout.splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if "out" in rec:
                done[Path(rec["out"]).name] = rec
        report["worker_rc"] = run.returncode
        report["errors"] = [r for r in done.values() if not r.get("ok")]
        if run.returncode and not done:
            report["stderr"] = run.stderr[-800:]
        for t in todo:
            rec = done.get(Path(t["out"]).name)
            if rec and rec.get("ok"):
                _, text = plan[t["aid"]]
                idx[t["aid"]] = {"file": Path(t["out"]).name, "text_sha": text_sha(text), "speaker": SPEAKER,
                                 "seconds": rec["seconds"], "read_as": t["chunks"]}
    # bind the points, drop index entries of points that no longer exist
    idx = {k: v for k, v in idx.items() if k in plan}
    changed = False
    for aid, (targets, text) in plan.items():
        want = aid if aid in idx and idx[aid]["text_sha"] == text_sha(text) else None
        for p in targets:
            if p.get("audio") != want:
                if want is None:
                    p.pop("audio", None)
                else:
                    p["audio"] = want
                changed = True
    if changed:
        _dump(cpath, camp, raw)
        if draw:
            _dump(dpath, ddoc, draw)
    for f in media.glob("*.voice.ogg"):
        if f.stem not in idx:
            f.unlink()
    idx_path.write_text(json.dumps(dict(sorted(idx.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _write_manifest(media, cid, idx)
    voiced = sum(1 for _, p in points(camp) if p.get("audio"))
    report["lines_voiced"] = sum(1 for aid in plan if aid in idx) - voiced
    report.update(voiced=voiced, seconds=round(sum(v["seconds"] for v in idx.values()), 1),
                  bytes=sum((media / v["file"]).stat().st_size for v in idx.values()))
    return report


def _dump(path: Path, doc: dict, raw: str) -> None:
    """Write a content file back the way it was: one-space indent, its own line ending, its trailing newline."""
    eol = "\r\n" if "\r\n" in raw else "\n"
    text = json.dumps(doc, ensure_ascii=False, indent=1).replace("\n", eol) + (eol if raw.endswith("\n") else "")
    path.write_bytes(text.encode("utf-8"))


def _write_manifest(media: Path, cid: str, idx: dict[str, dict]) -> None:
    """Replace the voice entries of the campaign's media manifest; every other entry (map art) is kept."""
    mpath = media / "asset_manifest.json"
    doc = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else \
        {"schema": "tablebound.local_asset_manifest/1", "assets": []}
    keep = [e for e in doc.get("assets", []) if e.get("kind") != "voice"]
    for aid, rec in sorted(idx.items()):
        data = (media / rec["file"]).read_bytes()
        keep.append({"id": aid, "status": "selected", "kind": "voice", "file": rec["file"], "bytes": len(data),
                     "sha256": hashlib.sha256(data).hexdigest(), "license": LICENSE, "author": AUTHOR,
                     "attribution": ATTRIBUTION, "tags": [cid, "narration", SPEAKER],
                     "duration_s": rec["seconds"],
                     "source": {"tool": "tools/llm/voice.py", "title": "Silero TTS v5 ru"},
                     "transformations": ["stress marks for names", "peak level 0.89", "pause 0.35 s between sentences"]})
    doc["assets"] = keep
    mpath.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ U10: A/B pack (listening comparison)
# Four situations from the shipped campaigns, each read several ways with what Silero v5 really supports: its own
# stress marks ("+"), punctuation/sentence segmentation, SSML <p>/<s>/<break>/<prosody rate pitch>, the speaker.
# The source text is kept apart from the markup; the pack is written outside the campaigns and the installer.
AB_FRAGMENTS: list[dict[str, Any]] = [
    {"id": "mystic", "situation": "мистический рассказ", "campaign": "witches", "source": ("text", "wt.mountain.sabbath")},
    {"id": "npc", "situation": "реплика NPC (Ланцюжиха)", "campaign": "witches",
     "source": ("dialogue", "wt.dlg.lantsyuzhikha", "start"), "female": True},
    {"id": "check", "situation": "напряжённая проверка", "campaign": "witches",
     "source": ("dialogue", "wt.dlg.black_bear", "challenged")},
    {"id": "warning", "situation": "предупреждение", "campaign": "shadow_kingdom", "source": ("text", "sk.accursed.warned"),
     "stress": {"замок": "зам+ок"}},     # a homograph: here «lock», not «castle»
]
SSML_RATE = {"mystic": ("slow", "low"), "npc": ("medium", "medium"), "check": ("fast", "medium"), "warning": ("slow", "low")}


def _ab_source(f: dict[str, Any]) -> str:
    root = ROOT / "backend/tests/fixtures/campaigns" if f["campaign"] == "witches" else CAMPAIGNS
    folder = root / f["campaign"]
    src = f["source"]
    if src[0] == "text":
        return json.loads((folder / "campaign.json").read_text(encoding="utf-8"))["texts"][src[1]]
    defs = json.loads((folder / "defs.json").read_text(encoding="utf-8"))["definitions"]
    d = defs[src[1]] if isinstance(defs, dict) else next(x for x in defs if x.get("id") == src[1])
    return next(n["text"] for n in d["nodes"] if n["id"] == src[2])


def _ssml(sentences: list[str], rate: str | None = None, pitch: str | None = None) -> str:
    """Sentences as <s>, a longer pause after a dash or an ellipsis, optionally one prosody for the whole line."""
    def esc(x: str) -> str:
        return x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = '<break time="550ms"/>'.join(f"<s>{esc(x)}</s>" for x in sentences)
    body = re.sub(r"\s+—\s+", ' <break time="300ms"/> — ', body).replace("...", '…<break time="400ms"/>')
    body = f"<p>{body}</p>"
    if rate or pitch:
        body = f'<prosody rate="{rate or "medium"}" pitch="{pitch or "medium"}">{body}</prosody>'
    return f"<speak>{body}</speak>"


def ab_items(out: Path) -> list[dict[str, Any]]:
    items = []
    for f in AB_FRAGMENTS:
        text = _ab_source(f)
        chunks = prepare(f["campaign"], text)
        stressed = [c for c in chunks]
        for word, said in (f.get("stress") or {}).items():
            stressed = [re.sub(rf"(?<![\w+-]){re.escape(word)}(?![\w-])", said, c) for c in stressed]
        rate, pitch = SSML_RATE[f["id"]]
        variants = [
            ("A_shipped", "как сейчас в игре: предложения по одному, пауза 0.35 с", {"chunks": chunks}),
            ("B_pauses", "SSML <p>/<s>, пауза 0.55 с между предложениями, длиннее после тире и многоточия",
             {"ssml": [_ssml(stressed)], "gap": 0.5}),
            ("C_prosody", f"B + <prosody rate={rate} pitch={pitch}> под ситуацию", {"ssml": [_ssml(stressed, rate, pitch)], "gap": 0.5}),
        ]
        if f.get("stress"):
            variants.append(("D_stress", "A + ручное ударение омографа: " + ", ".join(f.get("stress", {}).values()),
                             {"chunks": stressed}))
        if f.get("female"):
            variants.append(("E_voice_kseniya", "B, женский голос kseniya для женского персонажа",
                             {"ssml": [_ssml(stressed)], "gap": 0.5, "speaker": "kseniya"}))
        for vid, why, job in variants:
            items.append({"fragment": f["id"], "situation": f["situation"], "campaign": f["campaign"], "variant": vid,
                          "why": why, "source_text": text, "speaker": job.get("speaker", SPEAKER),
                          "markup": job.get("ssml") or job.get("chunks"), "job": dict(job, out=str(out / f["id"] / f"{vid}.ogg"))})
    return items


def ab_pack(out: Path) -> dict[str, Any]:
    items = ab_items(out)
    for f in {i["fragment"] for i in items}:
        (out / f).mkdir(parents=True, exist_ok=True)
    if not TTS_PY.exists() or not MODEL.exists():
        return {"error": "the TTS environment or the Silero model is missing"}
    with tempfile.TemporaryDirectory() as tmp:
        jobs = Path(tmp) / "jobs.json"
        jobs.write_text(json.dumps({"speaker": SPEAKER, "rate": RATE, "items": [i["job"] for i in items]},
                                   ensure_ascii=False), encoding="utf-8")
        run = subprocess.run([str(TTS_PY), "-X", "utf8", str(WORKER), str(MODEL), str(jobs)],
                             capture_output=True, text=True, encoding="utf-8", timeout=3600)
    done = {}
    for line in run.stdout.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if "out" in rec:
            done[str(Path(rec["out"]))] = rec
    rows = []
    for i in items:
        rec = done.get(str(Path(i["job"]["out"]))) or {"error": "no answer from the worker"}
        rows.append({k: v for k, v in i.items() if k != "job"} | {"file": f'{i["fragment"]}/{i["variant"]}.ogg',
                                                                   "seconds": rec.get("seconds"), "error": rec.get("error")})
    pack = {"model": "Silero TTS v5 ru (v5_6_ru.pt)", "license": LICENSE, "default": "A_shipped",
            "default_status": "предварительно: никто не слушал; выбор ждёт владельца", "items": rows}
    (out / "pack.json").write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "index.html").write_text(_ab_html(pack), encoding="utf-8")
    return {"items": len(rows), "errors": [r for r in rows if r["error"]], "worker_rc": run.returncode, "out": out.name}


def _ab_html(pack: dict[str, Any]) -> str:
    import html
    parts = ['<!doctype html><meta charset="utf-8"><title>Tablebound — сравнение озвучки</title>',
             '<style>body{font:15px system-ui;max-width:900px;margin:24px auto;padding:0 12px}'
             'section{border:1px solid #ccc;border-radius:8px;padding:10px 14px;margin:14px 0}'
             'pre{white-space:pre-wrap;background:#f6f6f6;padding:6px;font-size:12px}</style>',
             f"<h1>Сравнение вариантов озвучки</h1><p>{html.escape(pack['model'])}. По умолчанию: "
             f"<b>{pack['default']}</b> — {html.escape(pack['default_status'])}.</p>"]
    by: dict[str, list[dict]] = {}
    for r in pack["items"]:
        by.setdefault(r["fragment"], []).append(r)
    for fid, rows in by.items():
        parts.append(f"<section><h2>{html.escape(rows[0]['situation'])}</h2><p>{html.escape(rows[0]['source_text'])}</p>")
        for r in rows:
            parts.append(f"<h3>{r['variant']} — {html.escape(r['why'])}</h3>"
                         + (f'<audio controls preload="none" src="{r["file"]}"></audio>' if not r["error"] else f"<p>ошибка: {html.escape(r['error'])}</p>")
                         + f"<details><summary>разметка</summary><pre>{html.escape(json.dumps(r['markup'], ensure_ascii=False, indent=1))}</pre></details>")
        parts.append("</section>")
    return "".join(parts)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.llm voice")
    ap.add_argument("--campaign", default="shadow_kingdom")
    ap.add_argument("--force", action="store_true", help="voice every point again")
    ap.add_argument("--dry", action="store_true", help="show what would be voiced, write nothing")
    ap.add_argument("--ab", metavar="DIR", help="U10: write the A/B listening pack to DIR instead (campaigns untouched)")
    a = ap.parse_args(argv)
    if a.ab:
        rep = ab_pack(Path(a.ab))
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 1 if rep.get("error") or rep.get("errors") else 0
    rc = 0
    for cid in [c for c in a.campaign.split(",") if c]:
        rep = voice_campaign(cid, force=a.force, dry=a.dry)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        rc |= 1 if rep.get("error") or rep.get("errors") else 0
        if not a.dry:
            for b in check(cid):
                print("PROBLEM", b)
                rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
