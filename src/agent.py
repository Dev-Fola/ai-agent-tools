"""A tool-calling agent on the Gemini free tier (REST API, no SDK).

Loop: send the question and tool schemas -> if the model asks for tools, run
them locally and send back the results -> repeat until it answers in text,
or stop after MAX_STEPS rounds so a confused model can't loop forever.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import requests

from tools import TOOL_SCHEMAS, ToolLog, Tools

ROOT = Path(__file__).resolve().parent.parent
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
MAX_STEPS = 6

SYSTEM = """You answer questions about insurance claims data. Each claim (CLM-001 to CLM-025) has a
contractor estimate and an adjuster estimate made of line items (code, description, unit, quantity, unit price).

Rules:
- Get every fact from the tools. Never guess or invent claim data.
- Use calculate_discrepancies for any totals or differences. Do not do arithmetic yourself.
- Use search_documents to find which claims contain an item when no claim ID is given.
- Answer in one or two sentences. Give dollar amounts with a $ sign and cents, and name the claim IDs and
  line item codes your answer is based on. If the tools can't answer it, say so."""


class LLMError(RuntimeError):
    pass


def load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class GeminiChat:
    """Sends a full conversation (with tool declarations) and returns the model's reply content."""

    def __init__(self, model: str | None = None, min_interval: float = 4.0, max_retries: int = 6):
        self.api_key = os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your free key.")
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
        self.min_interval, self.max_retries, self._last = min_interval, max_retries, 0.0

    def reply(self, contents: list[dict]) -> dict:
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
                "tools": [{"functionDeclarations": TOOL_SCHEMAS}], "generationConfig": {"temperature": 0}}
        url = f"{GEMINI_BASE}/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        delay = 10.0
        for _ in range(self.max_retries):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = requests.post(url, headers=headers, json=body, timeout=120)
            except requests.exceptions.RequestException as e:
                print(f"    network problem ({type(e).__name__}); retrying in {delay:.0f}s", flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            finally:
                self._last = time.time()
            if r.status_code in (429, 500, 503):
                print(f"    Gemini busy or rate limited (HTTP {r.status_code}); retrying in {delay:.0f}s", flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            if r.status_code != 200:
                raise LLMError(f"Gemini returned {r.status_code}: {r.text[:300]}")
            try:
                return r.json()["candidates"][0]["content"]
            except (KeyError, IndexError) as e:
                raise LLMError(f"Unexpected response: {r.text[:300]}") from e
        raise LLMError(f"Gave up after {self.max_retries} retries.")


class ScriptedChat:
    """Offline stand-in for tests: follows simple rules to call tools, then answers from the results."""

    model = "scripted-mock"

    def reply(self, contents: list[dict]) -> dict:
        question = contents[0]["parts"][0]["text"]
        responses = [p["functionResponse"] for c in contents for p in c["parts"] if "functionResponse" in p]
        m = re.search(r"CLM-\d{3}", question.upper())
        if not responses:
            if m:
                return {"role": "model", "parts": [{"functionCall": {"name": "calculate_discrepancies",
                                                                     "args": {"claim_id": m.group(0)}}}]}
            return {"role": "model", "parts": [{"functionCall": {"name": "search_documents",
                                                                 "args": {"query": question}}}]}
        res = responses[-1]["response"]
        if "total_difference" in res:
            text = f"The total difference on {res['claim_id']} is ${res['total_difference']:,.2f}."
        elif "matches" in res:
            text = "Matching claims: " + ", ".join(sorted({x["claim_id"] for x in res["matches"]}))
        else:
            text = json.dumps(res)[:200]
        return {"role": "model", "parts": [{"text": text}]}


def ask(question: str, chat, tools: Tools, log: ToolLog, question_id: str = "") -> dict:
    """Run the agent loop for one question. Returns the answer and how many model turns it took."""
    contents = [{"role": "user", "parts": [{"text": question}]}]
    for step in range(1, MAX_STEPS + 1):
        content = chat.reply(contents)
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            text = "".join(p.get("text", "") for p in parts).strip()
            return {"answer": text or "(no answer)", "model_turns": step}
        contents.append(content)  # keep the model turn exactly as returned (Gemini 3 needs its signatures)
        results = []
        for call in calls:
            result = log.run(tools, call["name"], call.get("args", {}) or {}, question_id)
            results.append({"functionResponse": {"name": call["name"], "response": result}})
        contents.append({"role": "user", "parts": results})
    return {"answer": f"(stopped after {MAX_STEPS} rounds without a final answer)", "model_turns": MAX_STEPS}
