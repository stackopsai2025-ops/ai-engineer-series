"""Provided: run the evals from the terminal.

    python run_evals.py                          the free pretend model
    python run_evals.py --real                   the real model (needs ANTHROPIC_API_KEY)
    python run_evals.py --save baseline.json     remember which cases passed
    python run_evals.py --baseline baseline.json compare with that, and list what got WORSE
    python run_evals.py --min-pass 0.9           exit with an error if fewer than 90% pass
    python run_evals.py --category safety        only one category
    python run_evals.py --repeat 3               run each case 3 times (a real model can differ)
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("REFUND_TODAY", "2026-10-05")   # the sample orders are old: pretend it is October
os.environ.setdefault("FAKE_DELAY", "0")              # the pretend model does not need to wait

from cases import CASES  # noqa: E402
from chunks import load_chunks  # noqa: E402
from evals import exit_code, find_regressions, outcomes, run_all, summarize  # noqa: E402
from fake_llm import fake_chat  # noqa: E402
from llm import chat_model_async  # noqa: E402


def print_report(summary, results, regressions, model_name, verbose=False):
    print(f"\nEvals: {model_name}, {summary.total} cases\n")
    for name, score in summary.by_category.items():
        print(f"  {name:<10}{score.passed}/{score.total}")

    for result in results:
        if result.passed and not verbose:
            continue
        print(f"\n{'PASS' if result.passed else 'FAIL'}  {result.case_id}")
        if not result.passed or verbose:
            for check in result.checks:
                if not check.passed:
                    print(f"  x {check.name}: {check.detail}")
            print(f"  tools: {result.tool_names or 'none'}")
            print(f"  answer: {result.answer}")
        if result.attempts > 1:
            print(f"  passed {result.passes} of {result.attempts} runs")

    print(f"\nPassed {summary.passed} of {summary.total} ({summary.pass_rate:.1%}), "
          f"{summary.average_seconds}s per case on average")
    if regressions:
        print(f"\nGOT WORSE since the baseline: {', '.join(regressions)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the agent evals")
    parser.add_argument("--real", action="store_true", help="use the real model")
    parser.add_argument("--min-pass", type=float, default=0.0, help="fail if the pass rate is lower (0 to 1)")
    parser.add_argument("--save", help="write a baseline file")
    parser.add_argument("--baseline", help="compare with a baseline file")
    parser.add_argument("--category", help="only run this category")
    parser.add_argument("--repeat", type=int, default=1, help="run each case this many times")
    parser.add_argument("--verbose", action="store_true", help="show passing cases too")
    args = parser.parse_args()

    cases = [c for c in CASES if not args.category or c.category == args.category]
    if not cases:
        print(f"No cases in category '{args.category}'.")
        return 2

    chat = chat_model_async if args.real else fake_chat
    chunks = load_chunks(Path(__file__).resolve().parent.parent / "policy.md")

    try:
        results = asyncio.run(run_all(cases, chat, chunks, repeat=max(1, args.repeat)))
    except Exception as error:   # for example, no API key
        print(f"Could not run the evals: {error}")
        return 2

    summary = summarize(results)
    current = outcomes(results)

    regressions = []
    if args.baseline:
        baseline = json.loads(Path(args.baseline).read_text())["outcomes"]
        regressions = find_regressions(baseline, current)

    print_report(summary, results, regressions, "real model" if args.real else "pretend model", args.verbose)

    if args.save:
        Path(args.save).write_text(json.dumps({"outcomes": current}, indent=2))
        print(f"\nSaved a baseline to {args.save}")

    return exit_code(summary, args.min_pass, regressions)


if __name__ == "__main__":
    sys.exit(main())
