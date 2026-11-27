"""Run the 50-question benchmark against the real copilot (Claude + SQL Server).

Usage:
    uv run python eval/run_benchmark.py                     # all questions
    uv run python eval/run_benchmark.py --ids q01 q09       # just some
    uv run python eval/run_benchmark.py --model claude-haiku-5-5

Writes eval/results/<timestamp>_<model>.json (every detail) and prints a summary table.
Costs real money: roughly 50 questions x 1-3 Claude calls. Check the token totals printed.
"""

import argparse
import json
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from bi_copilot.agent.graph import build_agent
from bi_copilot.config import get_settings
from bi_copilot.evaluation import is_ordered, results_match
from bi_copilot.executor import run_query
from bi_copilot.llm import ClaudeLLM

QUESTIONS = Path("eval/questions.yaml")
RESULTS_DIR = Path("eval/results")


def run(ids: list[str] | None, model: str | None) -> None:
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    if ids:
        questions = [q for q in questions if q["id"] in ids]

    llm = ClaudeLLM(model=model)
    agent = build_agent(llm, run_query, max_attempts=get_settings().max_attempts, explain=False)
    records = []

    for q in questions:
        before_in, before_out = llm.usage.input_tokens, llm.usage.output_tokens
        start = time.perf_counter()
        state = agent.invoke({"question": q["question"]})
        seconds = round(time.perf_counter() - start, 1)

        if q.get("cannot_answer"):
            correct = state.get("status") == "cannot_answer"
        elif state.get("status") != "answered":
            correct = False
        else:
            gold = run_query(q["gold_sql"])
            if gold.error:
                raise SystemExit(f"{q['id']}: the GOLD query failed: {gold.error}")
            correct = results_match(state["rows"], gold.rows, ordered=is_ordered(q["gold_sql"]))

        record = {
            "id": q["id"], "category": q["category"], "question": q["question"],
            "correct": correct,
            "first_try": correct and state.get("attempts", 1) == 1,
            "attempts": state.get("attempts", 0), "status": state.get("status"),
            "sql": state.get("sql") or state.get("draft_sql"),
            "errors": state.get("errors", []),
            "input_tokens": llm.usage.input_tokens - before_in,
            "output_tokens": llm.usage.output_tokens - before_out,
            "seconds": seconds,
        }
        records.append(record)
        mark = "PASS" if correct else "FAIL"
        print(f"{q['id']} {mark} [{q['category']}] attempts={record['attempts']} "
              f"{seconds}s  {q['question'][:70]}")

    summarise(records, llm.model)


def summarise(records: list[dict], model: str) -> None:
    by_category = defaultdict(list)
    for r in records:
        by_category[r["category"]].append(r)

    def pct(items, key="correct"):
        return 100 * sum(r[key] for r in items) / len(items)

    n = len(records)
    corrected = [r for r in records if r["correct"] and r["attempts"] > 1]
    retried = [r for r in records if r["attempts"] > 1]
    print(f"\n=== {model}: {sum(r['correct'] for r in records)}/{n} correct "
          f"= {pct(records):.0f}% execution accuracy ===")
    print(f"First-try accuracy: {pct(records, 'first_try'):.0f}%   "
          f"Self-correction: {len(corrected)} of {len(retried)} retried questions fixed")
    print("\n| Category | Questions | Accuracy |\n|---|---|---|")
    for cat, items in by_category.items():
        print(f"| {cat} | {len(items)} | {pct(items):.0f}% |")
    tokens_in = sum(r["input_tokens"] for r in records)
    tokens_out = sum(r["output_tokens"] for r in records)
    print(f"\nTokens: {tokens_in:,} input + {tokens_out:,} output "
          f"(average {tokens_in // n:,} + {tokens_out // n:,} per question)")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{datetime.now():%Y%m%d_%H%M}_{model}.json"
    out.write_text(json.dumps({"model": model, "results": records}, indent=2, default=str),
                   encoding="utf-8")
    print(f"Details: {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ids", nargs="*", help="only these question ids, e.g. q01 q09")
    parser.add_argument("--model", help="Claude model id (default: LLM_MODEL from .env)")
    args = parser.parse_args()
    run(args.ids, args.model)
