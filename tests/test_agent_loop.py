import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from agent import MAX_STEPS, ScriptedChat, ask
from tools import ToolLog, Tools


class TwoCallsThenAnswer:
    """Asks for two tools in one turn, then answers."""
    def reply(self, contents):
        if len(contents) == 1:
            return {"role": "model", "parts": [
                {"functionCall": {"name": "get_claim", "args": {"claim_id": "CLM-001"}}},
                {"functionCall": {"name": "calculate_discrepancies", "args": {"claim_id": "CLM-001"}}}]}
        names = [p["functionResponse"]["name"] for p in contents[-1]["parts"]]
        assert names == ["get_claim", "calculate_discrepancies"]
        return {"role": "model", "parts": [{"text": "done"}]}


class NeverStops:
    def reply(self, contents):
        return {"role": "model", "parts": [{"functionCall": {"name": "get_claim", "args": {"claim_id": "CLM-001"}}}]}


def test_parallel_calls_are_all_answered():
    log = ToolLog(echo=False)
    r = ask("q", TwoCallsThenAnswer(), Tools(), log, "t")
    assert r["answer"] == "done" and len(log.calls) == 2


def test_step_cap_stops_runaway_loops():
    log = ToolLog(echo=False)
    r = ask("q", NeverStops(), Tools(), log, "t")
    assert "stopped" in r["answer"] and len(log.calls) == MAX_STEPS


def test_mock_end_to_end(tmp_path):
    import subprocess
    subprocess.run([sys.executable, str(ROOT / "src/run_tests.py"), "--mock", "--out", str(tmp_path)], check=True)
    rows = json.loads((tmp_path / "answers.json").read_text())
    assert len(rows) == 10 and (tmp_path / "RESULTS.md").exists()
    assert sum(1 for _ in open(tmp_path / "tool_calls.jsonl")) >= 10
