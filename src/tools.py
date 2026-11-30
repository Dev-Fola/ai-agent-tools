"""The agent's three tools, their schemas, and the call log.

Tools only ever see the two estimates on each claim. The answer key stored in
claims.json ("ground_truth", from the earlier evaluation project) is never
passed to the agent; it's used only by the tests.

All money math uses Decimal and rounds half up to the cent, so the calculator
gives the same answer a careful person with a calculator would.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENT = Decimal("0.01")
TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOP = set("a an and the of for to in on per up with from by or is are was were do does did any which what how "
           "many much claim claims item items line estimate estimates".split())


def load_claims(path: Path = ROOT / "data" / "claims.json") -> dict[str, dict]:
    claims = json.loads(Path(path).read_text(encoding="utf-8"))
    return {c["claim_id"]: {k: v for k, v in c.items() if k != "ground_truth"} for c in claims}


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def line_amount(item: dict) -> Decimal:
    return (Decimal(str(item["qty"])) * Decimal(str(item["unit_price"]))).quantize(CENT, rounding=ROUND_HALF_UP)


class Tools:
    def __init__(self, claims: dict[str, dict] | None = None):
        self.claims = claims if claims is not None else load_claims()
        self._build_search_index()

    # ---------- tool 1: document search ----------
    def _build_search_index(self) -> None:
        """One searchable document per line item per claim, describing which estimates include it."""
        self.docs = []
        for cid, c in self.claims.items():
            c_by = {i["code"]: i for i in c["contractor_estimate"]}
            a_by = {i["code"]: i for i in c["adjuster_estimate"]}
            for code in sorted(set(c_by) | set(a_by)):
                item = c_by.get(code) or a_by[code]
                self.docs.append({"claim_id": cid, "code": code, "description": item["description"],
                                  "on_contractor_estimate": code in c_by, "on_adjuster_estimate": code in a_by})
        toks = [self._tokens(f'{d["code"]} {d["description"]}') for d in self.docs]
        n = len(toks)
        df = Counter(t for ts in toks for t in set(ts))
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vecs = [self._vec(ts) for ts in toks]

    @staticmethod
    def _tokens(text: str) -> list[str]:
        out = []
        for t in TOKEN_RE.findall(text.lower()):
            if t not in STOP:
                out.append(t)
                if "-" in t:
                    out.extend(p for p in t.split("-") if p not in STOP)
        return out

    def _vec(self, toks: list[str]) -> dict[str, float]:
        cnt = Counter(t for t in toks if t in self.idf)
        v = {t: (1 + math.log(c)) * self.idf[t] for t, c in cnt.items()}
        norm = math.sqrt(sum(x * x for x in v.values()))
        return {t: x / norm for t, x in v.items()} if norm else {}

    def search_documents(self, query: str, top_k: int = 10) -> dict:
        q = self._vec(self._tokens(query))
        scored = [(sum(w * v.get(t, 0.0) for t, w in q.items()), d) for d, v in zip(self.docs, self.vecs)]
        hits = [dict(d, score=round(s, 3)) for s, d in sorted(scored, key=lambda x: (-x[0], x[1]["claim_id"]))
                if s > 0][: max(1, min(int(top_k), 25))]
        return {"query": query, "matches": hits, "match_count": len(hits)}

    # ---------- tool 2: claim lookup ----------
    def get_claim(self, claim_id: str) -> dict:
        cid = str(claim_id).strip().upper()
        if cid not in self.claims:
            return {"error": f"No claim with ID {cid}. Valid IDs look like CLM-001 to CLM-{len(self.claims):03d}."}
        c = self.claims[cid]
        return {"claim_id": cid, "contractor_estimate": c["contractor_estimate"],
                "adjuster_estimate": c["adjuster_estimate"],
                "contractor_line_count": len(c["contractor_estimate"]),
                "adjuster_line_count": len(c["adjuster_estimate"])}

    # ---------- tool 3: discrepancy calculator ----------
    def calculate_discrepancies(self, claim_id: str) -> dict:
        cid = str(claim_id).strip().upper()
        if cid not in self.claims:
            return {"error": f"No claim with ID {cid}."}
        c = self.claims[cid]
        c_by = {i["code"]: i for i in c["contractor_estimate"]}
        a_by = {i["code"]: i for i in c["adjuster_estimate"]}
        rows = []
        for code in sorted(set(c_by) | set(a_by)):
            ca = line_amount(c_by[code]) if code in c_by else Decimal("0.00")
            aa = line_amount(a_by[code]) if code in a_by else Decimal("0.00")
            if ca == aa:
                continue
            if code not in a_by:
                kind = "missing_from_adjuster"
            elif code not in c_by:
                kind = "adjuster_only"
            else:
                qd = c_by[code]["qty"] != a_by[code]["qty"]
                pd = c_by[code]["unit_price"] != a_by[code]["unit_price"]
                kind = "quantity_and_price" if qd and pd else ("quantity" if qd else "price")
            rows.append({"code": code, "type": kind, "contractor_amount": float(ca),
                         "adjuster_amount": float(aa), "difference": float(ca - aa)})
        c_total = sum((line_amount(i) for i in c["contractor_estimate"]), Decimal("0.00"))
        a_total = sum((line_amount(i) for i in c["adjuster_estimate"]), Decimal("0.00"))
        return {"claim_id": cid, "contractor_total": float(c_total), "adjuster_total": float(a_total),
                "total_difference": float(c_total - a_total), "discrepancy_count": len(rows),
                "discrepancies": rows,
                "note": "Amounts are quantity x unit price, rounded half up to the cent. Difference = contractor - adjuster."}


# Function declarations in the format the Gemini API expects.
TOOL_SCHEMAS = [
    {"name": "search_documents",
     "description": "Keyword search across every line item on every claim (codes like WTR-DHU and descriptions "
                    "like 'Dehumidifier'). Returns which claims contain matching items and whether each item is on "
                    "the contractor's estimate, the adjuster's estimate, or both. Use it to find claims by item.",
     "parameters": {"type": "OBJECT", "properties": {
         "query": {"type": "STRING", "description": "Words or a line item code to search for"},
         "top_k": {"type": "INTEGER", "description": "Max results, 1-25 (default 10)"}},
         "required": ["query"]}},
    {"name": "get_claim",
     "description": "Look up one claim by ID (e.g. CLM-007). Returns both estimates with every line item's code, "
                    "description, unit, quantity and unit price.",
     "parameters": {"type": "OBJECT", "properties": {
         "claim_id": {"type": "STRING", "description": "Claim ID such as CLM-007"}},
         "required": ["claim_id"]}},
    {"name": "calculate_discrepancies",
     "description": "Recompute a claim from its line items in code: contractor total, adjuster total, total "
                    "difference, and every line whose amount differs (with type and dollar difference). Use this "
                    "for any arithmetic instead of adding numbers yourself.",
     "parameters": {"type": "OBJECT", "properties": {
         "claim_id": {"type": "STRING", "description": "Claim ID such as CLM-007"}},
         "required": ["claim_id"]}},
]


class ToolLog:
    """Records every tool call and prints a one-line trace as it happens."""

    def __init__(self, path: Path | None = None, echo: bool = True):
        self.path, self.echo, self.calls = path, echo, []

    def run(self, tools: Tools, name: str, args: dict, question_id: str = "") -> dict:
        start = time.perf_counter()
        fn = getattr(tools, name, None) if name in {s["name"] for s in TOOL_SCHEMAS} else None
        try:
            result = fn(**args) if fn else {"error": f"Unknown tool {name}"}
        except TypeError as e:
            result = {"error": f"Bad arguments for {name}: {e}"}
        ms = round((time.perf_counter() - start) * 1000, 1)
        entry = {"question_id": question_id, "step": len([c for c in self.calls if c["question_id"] == question_id]) + 1,
                 "tool": name, "args": args, "ms": ms, "ok": "error" not in result, "summary": summarize(name, result)}
        self.calls.append(entry)
        if self.echo:
            arg_txt = ", ".join(f"{k}={v!r}" for k, v in args.items())
            print(f"    -> TOOL {name}({arg_txt})  [{'ok' if entry['ok'] else 'error'}, {ms} ms]  {entry['summary']}", flush=True)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        return result


def summarize(name: str, r: dict) -> str:
    if "error" in r:
        return r["error"]
    if name == "search_documents":
        ids = sorted({m["claim_id"] for m in r["matches"]})
        return f"{r['match_count']} matches in {len(ids)} claims: {', '.join(ids[:8])}{'...' if len(ids) > 8 else ''}"
    if name == "get_claim":
        return f"{r['claim_id']}: {r['contractor_line_count']} contractor lines, {r['adjuster_line_count']} adjuster lines"
    if name == "calculate_discrepancies":
        return f"{r['claim_id']}: {r['discrepancy_count']} differing lines, total difference ${r['total_difference']:,.2f}"
    return ""
