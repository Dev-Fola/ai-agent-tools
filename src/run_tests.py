"""Run the 10 test questions, log every tool call, grade the answers, and write results/RESULTS.md."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from agent import GeminiChat, LLMError, ScriptedChat, ask, load_env  # noqa: E402
from grading import grade, used_expected_tools  # noqa: E402
from tools import ToolLog, Tools  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mock", action="store_true", help="Offline scripted model (no key, no cost)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    load_env()

    questions = json.loads((ROOT / "questions" / "questions.json").read_text(encoding="utf-8"))
    out = Path(args.out) if args.out else ROOT / ("results-mock" if args.mock else "results")
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "tool_calls.jsonl"
    if log_path.exists():
        log_path.unlink()

    chat = ScriptedChat() if args.mock else GeminiChat(model=args.model)
    tools, log = Tools(), ToolLog(path=log_path, echo=True)
    rows = []
    for q in questions:
        print(f"\n{q['id']}: {q['question']}")
        try:
            r = ask(q["question"], chat, tools, log, q["id"])
        except LLMError as e:
            print(f"  stopped: {e}")
            r = {"answer": f"(error: {e})", "model_turns": 0}
        calls = [c for c in log.calls if c["question_id"] == q["id"]]
        ok = grade(r["answer"], q)
        tools_ok = used_expected_tools(calls, q)
        print(f"  A: {r['answer']}\n  correct: {ok} | expected tools used: {tools_ok}")
        rows.append({"id": q["id"], "question": q["question"], "answer": r["answer"], "correct": ok,
                     "tools_ok": tools_ok, "tool_calls": len(calls), "model_turns": r["model_turns"],
                     "calls": calls})

    (out / "answers.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    write_report(out, rows, chat.model)


def write_report(out: Path, rows: list[dict], model: str) -> None:
    correct = sum(r["correct"] for r in rows)
    tools_ok = sum(r["tools_ok"] for r in rows)
    n_calls = sum(r["tool_calls"] for r in rows)
    lines = [f"# Results: {model}", "",
             f"**{correct}/{len(rows)} answers correct** · expected tools used on {tools_ok}/{len(rows)} · "
             f"{n_calls} tool calls in total", "",
             "| # | Question | Correct | Tools called |", "|---|---|---|---|"]
    for r in rows:
        seq = " -> ".join(f"`{c['tool']}`" for c in r["calls"]) or "none"
        lines.append(f"| {r['id']} | {r['question']} | {'yes' if r['correct'] else '**no**'} | {seq} |")
    lines += ["", "## Full tool-call log", ""]
    for r in rows:
        lines += [f"### {r['id']}: {r['question']}", "```"]
        for c in r["calls"]:
            arg_txt = ", ".join(f"{k}={v!r}" for k, v in c["args"].items())
            lines.append(f"{c['step']}. {c['tool']}({arg_txt})  [{'ok' if c['ok'] else 'error'}, {c['ms']} ms]")
            lines.append(f"   -> {c['summary']}")
        if not r["calls"]:
            lines.append("(no tool calls)")
        lines += ["```", f"**Answer:** {r['answer']}", f"**Graded:** {'correct' if r['correct'] else 'incorrect'}", ""]
    (out / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{correct}/{len(rows)} correct. Wrote {out / 'RESULTS.md'}")


if __name__ == "__main__":
    main()
