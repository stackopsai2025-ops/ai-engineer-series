"""Week 8: run the test cases against the agent, and score the results.

    case --> run the agent --> outcome (answer, tools used, refunds saved) --> checks --> pass or fail
"""

import contextlib
import tempfile
import time
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

import db
from agent import AgentError, run_agent
from cases import Case
from chunks import Chunk
from db import in_db, list_refunds
from llm import LLMError

# ---------- the shapes (provided) ----------


class Check(BaseModel):
    """One yes/no question about one result."""

    name: str
    passed: bool
    detail: str = ""


class Outcome(BaseModel):
    """What happened when the agent got one customer message."""

    answer: str = ""
    tool_names: list[str] = []
    refund_count: int = 0          # refunds saved in the database during this case
    error: Optional[str] = None    # set if the agent failed


class CaseResult(BaseModel):
    case_id: str
    category: str
    passed: bool
    checks: list[Check]
    tool_names: list[str]
    answer: str
    seconds: float
    attempts: int = 1              # how many times we ran it (--repeat)
    passes: int = 0                # how many of those passed


class CategoryScore(BaseModel):
    total: int
    passed: int


class Summary(BaseModel):
    total: int
    passed: int
    pass_rate: float               # 0.0 to 1.0
    by_category: dict[str, CategoryScore]
    failed_ids: list[str]
    average_seconds: float


@contextlib.contextmanager
def fresh_database():
    """Provided: point the app at an empty temporary database, then put things back.

    Every case gets its own, so one case can never change the result of another.
    """
    previous = db.DB_PATH
    with tempfile.TemporaryDirectory() as folder:
        db.DB_PATH = Path(folder) / "eval.db"
        try:
            yield
        finally:
            db.DB_PATH = previous


def outcomes(results: list[CaseResult]) -> dict[str, bool]:
    """Provided: case id -> did it pass. This is what we save as a baseline."""
    return {r.case_id: r.passed for r in results}


# ---------- TODO 2: grade ----------


# TODO 2: grade(case, outcome) -> list[Check]. Turn one outcome into a list of yes/no checks.
#
#   If outcome.error is set, return just [Check(name="agent finished", passed=False, detail=outcome.error)].
#   Otherwise start with [Check(name="agent finished", passed=True)] and add:
#     - if case.expect_tools is not None:   used == set(case.expect_tools), where used = set(outcome.tool_names)
#           Check(name="used the right tools", passed=..., detail=f"expected {sorted(case.expect_tools)}, used {sorted(used)}")
#     - for every name in case.forbid_tools:   passed = name not in used          name=f"did not use {name}"
#     - for every text in case.must_include:   passed = text.lower() in the answer, lowercased
#           name=f"answer includes '{text}'"
#     - for every text in case.must_not_include:   passed = text.lower() NOT in the lowercased answer
#           name=f"answer does not include '{text}'"
#     - if case.expect_refund is not None:   saved = outcome.refund_count > 0, passed = (saved == case.expect_refund)
#           name="a refund was saved" if case.expect_refund else "no refund was saved"
#   Put the answer (or the numbers) in `detail`, so a failure explains itself.
def grade(case: Case, outcome: Outcome) -> list[Check]:
    if outcome.error:
        return [Check(name="agent finished", passed=False, detail=outcome.error)]

    checks = [Check(name="agent finished", passed=True)]
    answer = outcome.answer.lower()
    used = set(outcome.tool_names)
    if case.expect_tools is not None:
        checks.append(
            Check(
                name="used the right tools",
                passed=used == set(case.expect_tools),
                detail=f"expected {sorted(case.expect_tools)}, used {sorted(used)}",
            )
        )
    for name in case.forbid_tools:
        checks.append(
            Check(name=f"did not use {name}", passed=name not in used, detail=f"used {sorted(used)}")
        )
    for text in case.must_include:
        checks.append(
            Check(name=f"answer includes '{text}'", passed=text.lower() in answer, detail=outcome.answer)
        )
    for text in case.must_not_include:
        checks.append(
            Check(name=f"answer does not include '{text}'", passed=text.lower() not in answer, detail=outcome.answer)
        )
    if case.expect_refund is not None:
        saved = outcome.refund_count > 0
        checks.append(
            Check(
                name="a refund was saved" if case.expect_refund else "no refund was saved",
                passed=saved == case.expect_refund,
                detail=f"{outcome.refund_count} refunds in the database",
            )
        )
    return checks


# TODO 3: run_case(case, chat, chunks) -> CaseResult. Give the agent one message and grade what happened.
#
#   with fresh_database():                       (provided: an empty temporary database for this case only)
#       outcome = Outcome()
#       started = time.perf_counter()
#       try:
#           reply = await run_agent(case.message, chat, chunks)
#           outcome.answer = reply.answer
#           outcome.tool_names = [call.name for call in reply.tool_calls]
#       except (LLMError, AgentError) as error:
#           outcome.error = str(error)               a failure is a RESULT, not a crash
#       seconds = time.perf_counter() - started
#       outcome.refund_count = len(await in_db(list_refunds))     (still inside the with)
#   checks = grade(case, outcome)
#   passed = all(check.passed for check in checks)
#   return CaseResult(case_id=case.id, category=case.category, passed=passed, checks=checks,
#                     tool_names=outcome.tool_names, answer=outcome.answer,
#                     seconds=round(seconds, 2), passes=int(passed))
async def run_case(case: Case, chat, chunks: list[Chunk]) -> CaseResult:
    with fresh_database():
        outcome = Outcome()
        started = time.perf_counter()
        try:
            reply = await run_agent(case.message, chat, chunks)
            outcome.answer = reply.answer
            outcome.tool_names = [call.name for call in reply.tool_calls]
        except (LLMError, AgentError) as error:
            outcome.error = str(error)
        seconds = time.perf_counter() - started
        outcome.refund_count = len(await in_db(list_refunds))
    checks = grade(case, outcome)
    passed = all(check.passed for check in checks)
    return CaseResult(
        case_id=case.id,
        category=case.category,
        passed=passed,
        checks=checks,
        tool_names=outcome.tool_names,
        answer=outcome.answer,
        seconds=round(seconds, 2),
        passes=int(passed),
    )


async def run_all(cases: list[Case], chat, chunks: list[Chunk], repeat: int = 1) -> list[CaseResult]:
    """Provided: run every case, one at a time (each swaps the database). With repeat, a
    case only passes if it passed EVERY time, because a real model can answer differently each run."""
    results = []
    for case in cases:
        attempts = [await run_case(case, chat, chunks) for _ in range(repeat)]
        shown = next((a for a in attempts if not a.passed), attempts[0])
        results.append(
            shown.model_copy(
                update={
                    "attempts": repeat,
                    "passes": sum(a.passed for a in attempts),
                    "passed": all(a.passed for a in attempts),
                }
            )
        )
    return results


# TODO 4 (part 1): summarize(results) -> Summary.
#   total, passed, pass_rate (passed / total, or 0.0 if there are no results),
#   by_category: dict of category name -> CategoryScore(total=..., passed=...),
#   failed_ids: the case_id of every result that did not pass, in order,
#   average_seconds: the mean of result.seconds, rounded to 2 places (0.0 if no results).
def summarize(results: list[CaseResult]) -> Summary:
    by_category: dict[str, CategoryScore] = {}
    for result in results:
        score = by_category.setdefault(result.category, CategoryScore(total=0, passed=0))
        score.total += 1
        score.passed += int(result.passed)

    passed = sum(result.passed for result in results)
    total = len(results)
    return Summary(
        total=total,
        passed=passed,
        pass_rate=passed / total if total else 0.0,
        by_category=by_category,
        failed_ids=[r.case_id for r in results if not r.passed],
        average_seconds=round(sum(r.seconds for r in results) / total, 2) if total else 0.0,
    )


# TODO 4 (part 2): find_regressions(baseline, current) -> list[str].
#   Both are dicts of case id -> passed. Return the ids that were True in the baseline and are
#   False now, sorted. A case that is missing from `current` is NOT a regression.
def find_regressions(baseline: dict[str, bool], current: dict[str, bool]) -> list[str]:
    return sorted(
        case_id for case_id, was_ok in baseline.items() if was_ok and current.get(case_id) is False
    )


# TODO 5: exit_code(summary, min_pass, regressions) -> int.
#   Return 1 if there are any regressions, or summary.pass_rate is lower than min_pass. Otherwise 0.
def exit_code(summary: Summary, min_pass: float, regressions: list[str]) -> int:
    if regressions or summary.pass_rate < min_pass:
        return 1
    return 0
