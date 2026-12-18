"""One chat request to the local llama-server (OpenAI-compatible endpoint), streamed so it can be cancelled.

Structured answers use ``response_format=json_schema``: llama.cpp turns the schema into a grammar, so the text
always parses; whether its CONTENT is acceptable is decided by the task validators. Every answer carries the
measurements the comparison needs: prompt/generation speed, time to the first token, token counts.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Callable

import httpx

from .runtime import base_url


class Cancelled(Exception):
    pass


@dataclass
class Answer:
    content: str
    reasoning: str = ""
    finish: str | None = None
    prompt_tokens: int = 0
    gen_tokens: int = 0
    prompt_tps: float | None = None      # prompt processing, tokens/s (server timings)
    gen_tps: float | None = None         # generation, tokens/s (server timings)
    ttft_s: float | None = None          # request start -> first streamed token (reasoning or content)
    wall_s: float = 0.0
    raw_timings: dict = field(default_factory=dict)

    def metrics(self) -> dict:
        return {"prompt_tokens": self.prompt_tokens, "gen_tokens": self.gen_tokens, "prompt_tps": self.prompt_tps,
                "gen_tps": self.gen_tps, "ttft_s": self.ttft_s, "wall_s": round(self.wall_s, 2), "finish": self.finish}


def chat(messages: list[dict], *, schema: dict | None = None, temperature: float = 0.6, max_tokens: int = 4096,
         think: bool = False, timeout: float = 900, cancelled: Callable[[], bool] | None = None,
         seed: int | None = None, extra: dict | None = None) -> Answer:
    body: dict = {"messages": messages, "temperature": temperature, "top_p": 0.95, "max_tokens": max_tokens,
                  "stream": True, "stream_options": {"include_usage": True}, "timings_per_token": False,
                  "chat_template_kwargs": {"enable_thinking": bool(think)}}
    if seed is not None:
        body["seed"] = seed
    if schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}
    if extra:
        body.update(extra)
    url = base_url() + "/v1/chat/completions"
    t0 = time.time()
    ans = Answer(content="")
    content, reasoning = [], []
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=10)) as cli:
        with cli.stream("POST", url, json=body) as r:
            if r.status_code != 200:
                r.read()
                raise RuntimeError(f"llama-server {r.status_code}: {r.text[:500]}")
            for line in r.iter_lines():
                if cancelled is not None and cancelled():
                    raise Cancelled()
                if time.time() - t0 > timeout:
                    raise TimeoutError(f"no complete answer in {timeout}s")
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ev = json.loads(data)
                except ValueError:
                    continue
                if "timings" in ev:
                    ans.raw_timings = ev["timings"]
                if ev.get("usage"):
                    ans.prompt_tokens = ev["usage"].get("prompt_tokens", ans.prompt_tokens)
                    ans.gen_tokens = ev["usage"].get("completion_tokens", ans.gen_tokens)
                for ch in ev.get("choices") or []:
                    delta = ch.get("delta") or {}
                    piece = delta.get("content") or ""
                    rpiece = delta.get("reasoning_content") or ""
                    if (piece or rpiece) and ans.ttft_s is None:
                        ans.ttft_s = round(time.time() - t0, 2)
                    content.append(piece)
                    reasoning.append(rpiece)
                    if ch.get("finish_reason"):
                        ans.finish = ch["finish_reason"]
    ans.wall_s = time.time() - t0
    ans.content = "".join(content).strip()
    ans.reasoning = "".join(reasoning).strip()
    t = ans.raw_timings
    if t:
        ans.prompt_tps = round(t.get("prompt_per_second") or 0, 1) or None
        ans.gen_tps = round(t.get("predicted_per_second") or 0, 1) or None
        ans.prompt_tokens = ans.prompt_tokens or t.get("prompt_n", 0)
        ans.gen_tokens = ans.gen_tokens or t.get("predicted_n", 0)
    return ans


def parse_json(text: str):
    """The JSON value of an answer (schema-constrained answers are plain JSON; free answers may wrap it in ```)."""
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        s = s.rsplit("```", 1)[0]
    return json.loads(s)
