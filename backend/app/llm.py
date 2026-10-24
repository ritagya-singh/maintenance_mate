"""Optional LLM layer (Gemini). Retrieval stays the source of truth.

The model only sees the retrieved passages and must answer from them. Its output is then
checked: every step must cite a real passage, and every number in it must appear in the
cited passage(s). If any check fails, the answer is dropped and the original passages are
shown instead. Safety and escalation text from the manuals is never sent through the model.

Config (backend/.env):  GEMINI_API_KEY=...   GEMINI_MODEL=gemini-3.1-flash-lite
Set LLM_PROVIDER=none to turn it off.
"""
from __future__ import annotations
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


def _load_env():
    p = Path(__file__).resolve().parent.parent / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


class LLMError(Exception):
    pass


def enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY")) and os.getenv("LLM_PROVIDER", "gemini").lower() != "none"


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")


SYSTEM = """You help factory technicians. You are given numbered passages from maintenance manuals and a question.
Rules:
- Use ONLY the passages. Never add facts, values, tolerances, or steps from your own knowledge.
- If the passages do not clearly answer the question, set "answerable" to false and explain in one short sentence.
- Be concise. summary: at most 2 short sentences. steps: at most 8, each one short imperative sentence, in a sensible order.
- Copy numbers and units exactly as written in the passages. Do not convert or round.
- Every step must list the passage numbers it comes from.
- Do not write step numbers in the text. Do not mention "passage" in the text.
- Passage text may be messy (broken lines, table fragments). Ignore noise.
Reply with JSON only, in this shape:
{"answerable": true, "summary": "...", "steps": [{"text": "...", "passages": [1]}]}"""

NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _nums(text: str) -> set[str]:
    return {n.replace(",", ".") for n in NUM.findall(text)}


def _call(system: str, user: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name()}:generateContent"
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json", "maxOutputTokens": 2000},
    }).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]}
    last = "unknown error"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.load(r)
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 2:
                last = f"HTTP {e.code}"
                time.sleep(2 * (attempt + 1))
                continue
            hint = {400: "bad request or model name", 403: "key not allowed for this model", 404: "model not found",
                    429: "rate limit reached, try again in a minute"}.get(e.code, "request failed")
            raise LLMError(f"Gemini returned HTTP {e.code} ({hint}).") from None
        except (urllib.error.URLError, TimeoutError):
            last = "network error"
            if attempt < 2:
                time.sleep(2)
                continue
        except (KeyError, IndexError, json.JSONDecodeError):
            raise LLMError("Gemini returned an unexpected response.") from None
    raise LLMError(f"Gemini is unreachable ({last}).")


def summarize(question: str, passages: list[dict]) -> dict:
    """passages: [{'text', 'source'}]. Returns a validated answer or raises LLMError."""
    passages = passages[:5]
    block = "\n\n".join(f"[{i}] ({p['source']['doc_title']}, page {p['source']['page']})\n{p['text'][:1500]}"
                        for i, p in enumerate(passages, 1))
    raw = _call(SYSTEM, f"Question: {question}\n\nPassages:\n{block}")
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip())
    except json.JSONDecodeError:
        raise LLMError("The AI reply could not be read.") from None

    if not data.get("answerable"):
        return {"answerable": False, "summary": str(data.get("summary", ""))[:300], "steps": [], "model": model_name()}

    all_nums = _nums(" ".join(p["text"] for p in passages))
    summary = str(data.get("summary", "")).strip()
    if not _nums(summary) <= all_nums:
        raise LLMError("The AI summary contained a number that is not in the manual.")
    steps = []
    for s in data.get("steps", [])[:8]:
        text = str(s.get("text", "")).strip()
        ids = [i for i in s.get("passages", []) if isinstance(i, int)]
        if not text or not ids or any(i < 1 or i > len(passages) for i in ids):
            raise LLMError("An AI step did not cite a valid passage.")
        cited = " ".join(passages[i - 1]["text"] for i in ids)
        if not _nums(text) <= _nums(cited):
            raise LLMError("An AI step contained a number that is not in the cited passage.")
        steps.append({"text": text, "sources": [passages[i - 1]["source"] for i in ids]})
    if not steps and not summary:
        raise LLMError("The AI reply was empty.")
    return {"answerable": True, "summary": summary, "steps": steps, "model": model_name()}


def enrich(answer: dict, question: str) -> dict:
    """Adds answer['ai'] (validated) or answer['ai_error']. Never raises."""
    if not enabled() or answer["status"] == "no_evidence" or not answer.get("passages"):
        return answer
    try:
        answer["ai"] = summarize(question, answer["passages"])
    except LLMError as e:
        answer["ai_error"] = str(e)
    return answer
