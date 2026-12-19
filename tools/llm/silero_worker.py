"""Silero TTS worker — runs in the separate TTS virtual environment (torch + soundfile), never in the game.

Usage: python silero_worker.py <model.pt> <jobs.json>
jobs.json: {"speaker": "aidar", "rate": 48000, "items": [{"chunks": ["sentence", ...], "out": "<file>.ogg"}, ...]}
An item may instead carry "ssml": ["<speak>…</speak>", ...] (Silero's own SSML subset: <p>, <s>, <break time>,
<prosody rate pitch> — U10 A/B variants), and its own "speaker" and "gap" (seconds of silence between chunks).
Every item is synthesised with stress/ё placement and written as mono OGG Vorbis; one JSON line per item is
printed ({"out", "seconds", "ok"} or {"out", "error"}). The script reads no other input and starts no process.
"""
from __future__ import annotations

import io
import json
import sys
import time


def main() -> int:
    import torch                # first: soundfile's DLLs loaded before torch crash the synthesis on Windows
    import numpy as np
    import soundfile as sf

    model_path, jobs_path = sys.argv[1], sys.argv[2]
    jobs = json.loads(open(jobs_path, encoding="utf-8").read())
    t0 = time.time()
    model = torch.package.PackageImporter(model_path).load_pickle("tts_models", "model")
    print(json.dumps({"loaded_s": round(time.time() - t0, 2)}), flush=True)
    speaker, rate = jobs.get("speaker", "aidar"), int(jobs.get("rate", 48000))
    for it in jobs["items"]:
        try:
            parts = []
            who, gap = it.get("speaker", speaker), float(it.get("gap", 0.35))
            calls = [{"ssml_text": x} for x in it["ssml"]] if it.get("ssml") else [{"text": x} for x in it["chunks"]]
            for kw in calls:
                audio = model.apply_tts(speaker=who, sample_rate=rate, put_accent=True, put_yo=True, **kw)
                parts.append(audio.numpy())
                parts.append(np.zeros(int(rate * gap), dtype=np.float32))     # a breath between sentences
            wave = np.concatenate(parts[:-1]) if parts else np.zeros(1, dtype=np.float32)
            peak = float(np.abs(wave).max() or 1.0)
            wave = (wave / peak * 0.89).astype(np.float32)                       # same level for every line
            # in memory (libsndfile cannot open a non-ASCII Windows path) and in small blocks (its Vorbis
            # encoder overflows the stack on one large write)
            buf = io.BytesIO()
            with sf.SoundFile(buf, "w", rate, 1, format="OGG", subtype="VORBIS") as f:
                for i in range(0, len(wave), 4096):
                    f.write(wave[i:i + 4096])
            with open(it["out"], "wb") as fo:
                fo.write(buf.getvalue())
            print(json.dumps({"out": it["out"], "seconds": round(len(wave) / rate, 2), "ok": True}), flush=True)
        except Exception as e:  # one bad line is reported, the rest still go
            print(json.dumps({"out": it["out"], "error": f"{type(e).__name__}: {e}"[:300]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
