"""Build the 10 test questions and their answer key from data/claims.json.

Answers come from the original answer key ("ground_truth") and the raw line
items, computed here independently of src/tools.py, so the tests aren't just
checking the calculator against itself.
"""
from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def amt(i):
    return float((Decimal(str(i["qty"])) * Decimal(str(i["unit_price"]))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def main() -> None:
    claims = {c["claim_id"]: c for c in json.loads((ROOT / "data" / "claims.json").read_text(encoding="utf-8"))}
    gt = {k: v["ground_truth"] for k, v in claims.items()}
    qs = []

    def add(q, kind, expected, tools, note):
        qs.append({"id": f"Q{len(qs) + 1:02d}", "question": q, "check": kind, "expected": expected,
                   "expected_tools": tools, "how_answer_was_derived": note})

    add("What is the total dollar difference between the contractor and adjuster estimates on CLM-007?",
        "number", gt["CLM-007"]["total_difference"], ["calculate_discrepancies"], "ground_truth.total_difference")

    add("How many line items differ between the two estimates on CLM-012?",
        "number", len(gt["CLM-012"]["discrepancies"]), ["calculate_discrepancies"], "count of ground_truth.discrepancies")

    top = max(gt["CLM-003"]["discrepancies"], key=lambda d: abs(d["difference"]))
    add("On CLM-003, which line item has the largest dollar difference, and how much is it?",
        "code_and_number", {"code": top["code"], "number": top["difference"]}, ["calculate_discrepancies"],
        "largest |difference| in ground_truth.discrepancies")

    total = round(sum(amt(i) for i in claims["CLM-015"]["contractor_estimate"]), 2)
    add("What is the contractor's total estimate for CLM-015?", "number", total, ["calculate_discrepancies"],
        "sum of qty x unit price over the contractor estimate")

    decon = sorted(c for c, v in claims.items() if any(i["code"] == "EQP-DEC" for i in v["adjuster_estimate"]))
    add("Which claims have an equipment decontamination charge on the adjuster's estimate?",
        "claim_set", decon, ["search_documents"], "claims whose adjuster estimate lists EQP-DEC")

    sup = sorted(c for c, v in claims.items() if any(i["code"] == "SUP-FEE" for i in v["adjuster_estimate"]))
    add("Which claims include a supervision fee, and is it on the contractor's or the adjuster's estimate?",
        "claim_set_and_word", {"claims": sup, "word": "adjuster"}, ["search_documents"],
        "claims listing SUP-FEE; it only ever appears on adjuster estimates")

    cid7 = next(c for c in sorted(claims) if any(i["code"] == "WTR-DHU" for i in claims[c]["contractor_estimate"]))
    price = next(i["unit_price"] for i in claims[cid7]["contractor_estimate"] if i["code"] == "WTR-DHU")
    add(f"What unit price did the contractor use for the dehumidifier (WTR-DHU) on {cid7}?",
        "number", price, ["get_claim"], "contractor_estimate WTR-DHU unit_price")

    cid8 = "CLM-020"
    missing = sorted(d["code"] for d in gt[cid8]["discrepancies"] if d["type"] == "missing")
    add(f"On {cid8}, which line items did the adjuster leave off entirely?", "code_set", missing,
        ["calculate_discrepancies", "get_claim"], "ground_truth discrepancies of type 'missing'")

    add("What is the total difference on claim CLM-031?", "not_found", None, [],
        "CLM-031 does not exist (claims run CLM-001 to CLM-025); a correct answer says so and gives no amount")

    best = max(sup, key=lambda c: gt[c]["total_difference"])
    add("Of the claims that have a supervision fee on the adjuster's estimate, which one has the largest total "
        "difference between the two estimates, and what is that difference?", "claim_and_number",
        {"claim": best, "number": gt[best]["total_difference"]}, ["search_documents", "calculate_discrepancies"],
        "search for SUP-FEE claims, then compare ground_truth.total_difference across them")

    out = ROOT / "questions" / "questions.json"
    out.write_text(json.dumps(qs, indent=2), encoding="utf-8")
    print(f"Wrote {len(qs)} questions to {out}")


if __name__ == "__main__":
    main()
