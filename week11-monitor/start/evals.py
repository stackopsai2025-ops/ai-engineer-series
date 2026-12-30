"""Week 9 (finished): run the test cases against the agent, and score the results.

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


# ---------- Week 8: grade ----------


def grade(case: Case, outcome: Outcome) -> list[Check]:
    """Turn one outcome into a list of checks. The case passes if every check passes."""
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


# ---------- Week 8: run one case ----------


async def run_case(case: Case, chat, chunks: list[Chunk]) -> CaseResult:
    """Give the agent one customer message, on a fresh database, and grade what happened."""
    with fresh_database():
        outcome = Outcome()
        started = time.perf_counter()
        try:
            reply = await run_agent(case.message, chat, chunks, case.customer_id)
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


# ---------- Week 8: score, and compare with last time ----------


def summarize(results: list[CaseResult]) -> Summary:
    """Count how many cases passed, overall and per category."""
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


def find_regressions(baseline: dict[str, bool], current: dict[str, bool]) -> list[str]:
    """The cases that passed in the baseline and fail now. Sorted by id."""
    return sorted(
        case_id for case_id, was_ok in baseline.items() if was_ok and current.get(case_id) is False
    )


# ---------- Week 8: pass or fail the whole run ----------


def exit_code(summary: Summary, min_pass: float, regressions: list[str]) -> int:
    """0 if the run is good enough, 1 if not. Later, a robot (CI) can use this to block a bad change."""
    if regressions or summary.pass_rate < min_pass:
        return 1
    return 0
