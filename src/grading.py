"""Grade an agent answer against the answer key. Plain string and number checks, no LLM."""
from __future__ import annotations

import re

NUM_RE = re.compile(r"-?\$?-?\d[\d,]*(?:\.\d+)?")
CLAIM_RE = re.compile(r"CLM-\d{3}")
NOT_FOUND = re.compile(r"(no claim|not found|doesn'?t exist|does not exist|couldn'?t find|could not find|"
                       r"no record|isn'?t a valid|is not a valid|invalid claim|no such claim|unable to find)", re.I)


def numbers(text: str) -> list[float]:
    """Numbers in the text, ignoring the digits inside claim IDs like CLM-012."""
    out = []
    for m in NUM_RE.findall(CLAIM_RE.sub(" ", (text or "").upper())):
        raw = m.replace("$", "").replace(",", "")
        neg = raw.startswith("-")
        try:
            out.append(float(raw.lstrip("-")) * (-1 if neg else 1))
        except ValueError:
            pass
    return out


def has_number(text: str, expected: float, tol: float = 0.005) -> bool:
    # Accept the value or its absolute value: "-$51.20" and "the adjuster is $51.20 higher" are both right.
    return any(abs(n - expected) <= tol or abs(abs(n) - abs(expected)) <= tol for n in numbers(text))


def grade(answer: str, q: dict) -> bool:
    kind, exp, a = q["check"], q["expected"], answer or ""
    claims_in_answer = set(CLAIM_RE.findall(a.upper()))
    if kind == "number":
        return has_number(a, exp)
    if kind == "code_and_number":
        return exp["code"] in a.upper() and has_number(a, exp["number"])
    if kind == "claim_set":
        return claims_in_answer == set(exp)
    if kind == "claim_set_and_word":
        return claims_in_answer == set(exp["claims"]) and exp["word"] in a.lower()
    if kind == "code_set":
        found = set(re.findall(r"[A-Z]{3}-[A-Z]{3}", a.upper()))
        return found == set(exp)
    if kind == "not_found":
        return bool(NOT_FOUND.search(a)) and "$" not in a
    if kind == "claim_and_number":
        return exp["claim"] in claims_in_answer and has_number(a, exp["number"])
    raise ValueError(kind)


def used_expected_tools(calls: list[dict], q: dict) -> bool:
    used = {c["tool"] for c in calls}
    exp = q["expected_tools"]
    if not exp:
        return True
    if q["check"] == "code_set":  # either tool can answer it
        return bool(used & set(exp))
    return set(exp) <= used
