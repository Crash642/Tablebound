"""Narration voice-over of the shipped campaigns (§12): Silero v5 RU, speaker aidar, run locally.

    python -m tools.llm voice [--campaign witches,shadow_kingdom] [--force] [--dry]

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
    todo, plan = [], {}
    for s, p in points(camp):
        text = texts.get(p["text_id"], "").strip()
        if not text:
            continue
        aid = asset_id(cid, s["id"], p["id"])
        plan[aid] = (s, p, text)
        rec = idx.get(aid)
        fresh = rec and rec["text_sha"] == text_sha(text) and (media / rec["file"]).exists() and not force
        if not fresh:
            todo.append({"aid": aid, "chunks": prepare(cid, text), "out": str(media / f"{aid}.ogg")})
    report: dict[str, Any] = {"campaign": cid, "points": len(points(camp)), "to_voice": len(todo)}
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
                _, _, text = plan[t["aid"]]
                idx[t["aid"]] = {"file": Path(t["out"]).name, "text_sha": text_sha(text), "speaker": SPEAKER,
                                 "seconds": rec["seconds"], "read_as": t["chunks"]}
    # bind the points, drop index entries of points that no longer exist
    idx = {k: v for k, v in idx.items() if k in plan}
    changed = False
    for aid, (s, p, text) in plan.items():
        want = aid if aid in idx and idx[aid]["text_sha"] == text_sha(text) else None
        if p.get("audio") != want:
            if want is None:
                p.pop("audio", None)
            else:
                p["audio"] = want
            changed = True
    if changed:
        cpath.write_text(json.dumps(camp, ensure_ascii=False, indent=1) + ("\n" if raw.endswith("\n") else ""),
                         encoding="utf-8")
    for f in media.glob("*.voice.ogg"):
        if f.stem not in idx:
            f.unlink()
    idx_path.write_text(json.dumps(dict(sorted(idx.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    _write_manifest(media, cid, idx)
    voiced = sum(1 for _, p in points(camp) if p.get("audio"))
    report.update(voiced=voiced, seconds=round(sum(v["seconds"] for v in idx.values()), 1),
                  bytes=sum((media / v["file"]).stat().st_size for v in idx.values()))
    return report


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


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.llm voice")
    ap.add_argument("--campaign", default="witches,shadow_kingdom")
    ap.add_argument("--force", action="store_true", help="voice every point again")
    ap.add_argument("--dry", action="store_true", help="show what would be voiced, write nothing")
    a = ap.parse_args(argv)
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
