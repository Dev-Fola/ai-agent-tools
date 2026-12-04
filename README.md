# AI agent with tools: insurance claims Q&A

[![CI](https://github.com/Dev-Fola/ai-agent-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/Dev-Fola/ai-agent-tools/actions/workflows/ci.yml)

A small Python agent that answers questions about insurance claims data by calling three local tools, with every call logged. It runs on Gemini's free tier through the plain REST API (no SDK, no framework) and costs nothing to run.

**Status:** built and tested, not yet in production with paying customers. The claims data is fictional.

## What it does

Ask a question in plain English. The model decides which tools to call, the tools run locally on the data, and the model answers from what they returned. Every call is printed as it happens and saved to a log.

```mermaid
flowchart LR
    Q[Question] --> M[Gemini<br/>free tier]
    M -- function call --> T{Tools}
    T --> S[search_documents]
    T --> G[get_claim]
    T --> C[calculate_discrepancies]
    S & G & C --> L[(Tool-call log)]
    S & G & C -- results --> M
    M --> A[Answer]
```

| Tool | What it does |
|---|---|
| `search_documents(query, top_k)` | Keyword (TF-IDF) search over every line item on every claim. Returns which claims contain matching items and whether each one is on the contractor's estimate, the adjuster's, or both |
| `get_claim(claim_id)` | Returns both estimates for one claim: every line item's code, description, unit, quantity and unit price |
| `calculate_discrepancies(claim_id)` | Recomputes the claim from its line items in code: both totals, the total difference, and every line that differs, with its type and dollar difference |

### Design choices

- **Arithmetic lives in code, not in the model.** My [two-pass evaluation](https://github.com/Dev-Fola/llm-two-pass-eval) found that models make math slips even when asked to check their work. So the system prompt tells the model to use the calculator for any total, and the calculator uses exact decimal math rounded to the cent.
- **The answer key is invisible to the agent.** `claims.json` (reused from that evaluation) still contains the original answer key. The tools strip it out, and a test confirms it never reaches the model.
- **Errors are answers, not crashes.** Unknown claim IDs, unknown tools and bad arguments come back to the model as error messages it can explain, and all of them are logged.
- **A step limit.** The loop stops after 6 rounds, so a confused model can't call tools forever.
- **Parallel calls work.** If the model asks for several tools in one turn, all of them run and all results go back together.

## Test questions

10 questions with answers computed in [`questions/build_questions.py`](questions/build_questions.py) from the original answer key and raw line items, independently of the tools. Answers are graded by plain string and number checks, not by another model: numbers must match to the cent, and claim lists must match exactly (no extra claims).

| # | Question | Tests |
|---|---|---|
| Q01 | Total difference on CLM-007 | calculator |
| Q02 | How many line items differ on CLM-012 | calculator |
| Q03 | Largest dollar difference on CLM-003, and which item | calculator + reading results |
| Q04 | Contractor's total estimate for CLM-015 | calculator |
| Q05 | Which claims have equipment decontamination on the adjuster's estimate | search |
| Q06 | Which claims have a supervision fee, and on whose estimate | search + reading results |
| Q07 | Contractor's unit price for the dehumidifier on CLM-002 | claim lookup |
| Q08 | Which items the adjuster left off entirely on CLM-020 | calculator or lookup |
| Q09 | Total difference on CLM-031 (doesn't exist) | must say so and give no amount |
| Q10 | Of the claims with a supervision fee, which has the largest total difference | search, then calculator on each match |

## Results

Model: `gemini-3.1-flash-lite` (free tier) · one run

**10/10 answers correct · expected tools used on 10/10 · 14 tool calls in total**

| # | Correct | Tools called |
|---|---|---|
| Q01 | yes | `calculate_discrepancies` |
| Q02 | yes | `calculate_discrepancies` |
| Q03 | yes | `calculate_discrepancies` |
| Q04 | yes | `calculate_discrepancies` |
| Q05 | yes | `search_documents` |
| Q06 | yes | `search_documents` |
| Q07 | yes | `get_claim` |
| Q08 | yes | `get_claim` |
| Q09 | yes | `calculate_discrepancies` (returned an error; the agent said the claim doesn't exist) |
| Q10 | yes | `search_documents` -> `calculate_discrepancies` x4 |

### Tool-call log: the multi-step question

```
Q10: Of the claims that have a supervision fee on the adjuster's estimate, which one has the
     largest total difference between the two estimates, and what is that difference?

1. search_documents(query='supervision fee')  [ok, 1.6 ms]
   -> 4 matches in 4 claims: CLM-002, CLM-008, CLM-018, CLM-024
2. calculate_discrepancies(claim_id='CLM-002')  [ok, 0.2 ms]
   -> CLM-002: 7 differing lines, total difference $2,564.82
3. calculate_discrepancies(claim_id='CLM-008')  [ok, 0.4 ms]
   -> CLM-008: 9 differing lines, total difference $2,148.75
4. calculate_discrepancies(claim_id='CLM-018')  [ok, 0.2 ms]
   -> CLM-018: 7 differing lines, total difference $4,255.98
5. calculate_discrepancies(claim_id='CLM-024')  [ok, 0.2 ms]
   -> CLM-024: 6 differing lines, total difference $2,625.67

Answer: Of the claims containing a supervision fee (code SUP-FEE) on the adjuster's estimate,
CLM-018 has the largest total difference between the contractor and adjuster estimates,
with a difference of $4,255.98.
```

### Tool-call log: the claim that doesn't exist

```
Q09: What is the total difference on claim CLM-031?

1. calculate_discrepancies(claim_id='CLM-031')  [error, 0.0 ms]
   -> No claim with ID CLM-031.

Answer: I am unable to provide the total difference for claim CLM-031 because that claim ID
does not exist in the system.
```

Every question's full log and answer: [`results/RESULTS.md`](results/RESULTS.md). Raw call log: [`results/tool_calls.jsonl`](results/tool_calls.jsonl).

### What I noticed

- **It planned the multi-step question on its own:** one search, then the calculator on each of the four matches, then a comparison.
- **It didn't invent a number for a claim that doesn't exist.** The tool's error message reached the model, and the model passed it on.
- **Q08 was answered by reading, not calculating.** The model used `get_claim` and compared the two lists itself instead of using the calculator. The answer was right, but that's the model's reasoning, not code. On larger claims I'd expect the calculator route to be more reliable, and a stricter prompt could require it.
- **One run on one small model.** A second run, or a different model, could pick different tools or miss. Run it a few times before treating 10/10 as stable.

## Run it (free)

```bash
pip install -r requirements.txt
python -m pytest -q                 # 16 tests, no key needed
python src/run_tests.py --mock      # whole pipeline offline with a scripted stand-in model

copy .env.example .env              # macOS/Linux: cp .env.example .env
# paste a free key from https://aistudio.google.com/apikey after GEMINI_API_KEY=
python src/run_tests.py             # the 10 test questions
python src/ask.py "Which claims include a supervision fee?"
```

## Layout

```
src/tools.py        the three tools, their schemas, and the call log
src/agent.py        Gemini function-calling loop (REST), retries, step limit, scripted mock
src/ask.py          ask one question from the command line
src/run_tests.py    run the 10 questions, grade them, write results/RESULTS.md
src/grading.py      answer checks
questions/          question builder and questions.json
data/claims.json    25 fictional claims, reused from llm-two-pass-eval
tests/              pytest suite
```

## Limits

- **Keyword search, not semantic.** "Dehumidifier" finds `WTR-DHU`, but "drying equipment" may not.
- **10 questions** check that the tools and the loop work end to end. That's a smoke test, not a benchmark.
- **One small free model.** Results can change from run to run and between models.
- **Fictional data.** 25 synthetic claims with clean codes. Real estimates are messier.
