import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tools import Tools, ToolLog

T = Tools()
GT = {c["claim_id"]: c["ground_truth"] for c in json.loads((ROOT / "data/claims.json").read_text(encoding="utf-8"))}


def test_calculator_matches_original_answer_key_on_every_claim():
    for cid, gt in GT.items():
        r = T.calculate_discrepancies(cid)
        assert abs(r["total_difference"] - gt["total_difference"]) < 0.005, cid
        assert {d["code"]: round(d["difference"], 2) for d in r["discrepancies"]} == \
               {d["code"]: round(d["difference"], 2) for d in gt["discrepancies"]}, cid


def test_totals_are_consistent():
    r = T.calculate_discrepancies("CLM-001")
    assert abs(r["contractor_total"] - r["adjuster_total"] - r["total_difference"]) < 0.005


def test_tools_never_expose_the_answer_key():
    outputs = [T.get_claim("CLM-001"), T.calculate_discrepancies("CLM-001"), T.search_documents("drywall")]
    assert all("ground_truth" not in json.dumps(o) for o in outputs)


def test_search_finds_rare_items():
    r = T.search_documents("equipment decontamination")
    assert {m["claim_id"] for m in r["matches"]} == {"CLM-007", "CLM-009"}
    assert all(m["on_adjuster_estimate"] and not m["on_contractor_estimate"] for m in r["matches"])


def test_search_by_code():
    assert T.search_documents("SUP-FEE")["matches"][0]["code"] == "SUP-FEE"


def test_unknown_claim_is_an_error_not_a_guess():
    assert "error" in T.get_claim("CLM-999") and "error" in T.calculate_discrepancies("nope")


def test_lookup_is_case_insensitive():
    assert T.get_claim("clm-003")["claim_id"] == "CLM-003"


def test_log_records_every_call(tmp_path):
    log = ToolLog(path=tmp_path / "log.jsonl", echo=False)
    log.run(T, "get_claim", {"claim_id": "CLM-002"}, "q1")
    log.run(T, "delete_everything", {}, "q1")
    log.run(T, "get_claim", {"wrong_arg": 1}, "q1")
    lines = [json.loads(l) for l in open(tmp_path / "log.jsonl")]
    assert [l["step"] for l in lines] == [1, 2, 3]
    assert lines[0]["ok"] and not lines[1]["ok"] and not lines[2]["ok"]
