"""Week 4 (finished): answer a question using only the retrieved policy text."""

import json
from typing import Awaitable, Callable

from pydantic import BaseModel, Field, ValidationError

from extract import clean_json
from search import Hit, retrieve
from chunks import Chunk

NOT_FOUND = "I couldn't find that in the refund policy."


class AnswerError(Exception):
    """Raised with a message that is safe to show to a person."""


class ModelAnswer(BaseModel):
    """What we ask the model to send back."""
    answer: str = Field(min_length=1)
    sources: list[str] = []


class Answer(BaseModel):
    """What our service sends back."""
    answer: str
    sources: list[str]
    found: bool


SYSTEM_PROMPT = """You answer customer questions about a shop's refund policy.

Use ONLY the policy excerpts you are given. Never use outside knowledge.

Reply with ONE JSON object and nothing else. No explanation, no code fences.
The object has exactly these keys:
- "answer": a short, plain answer in one to three sentences.
- "sources": the ids of the excerpts you used, like ["policy-2"].

If the excerpts do not answer the question, set "answer" to
"I couldn't find that in the refund policy." and "sources" to []."""


def build_prompt(question: str, hits: list[Hit]) -> str:
    """Put the retrieved excerpts, then the question, into one prompt."""
    parts = ["Policy excerpts:", ""]
    for hit in hits:
        parts.append(f"[{hit.chunk.id}] {hit.chunk.title}")
        parts.append(hit.chunk.text)
        parts.append("")
    parts.append(f"Question: {question}")
    return "\n".join(parts)


def parse_answer(text: str, allowed_ids: set[str]) -> ModelAnswer:
    """Turn the model's reply into a ModelAnswer, or raise AnswerError."""
    try:
        data = json.loads(clean_json(text))
    except ValueError:
        raise AnswerError("The model's reply was not valid JSON.")

    try:
        parsed = ModelAnswer.model_validate(data)
    except ValidationError:
        raise AnswerError("The model's reply did not have the right shape.")

    unknown = [s for s in parsed.sources if s not in allowed_ids]
    if unknown:
        raise AnswerError(f"The model cited a source it was not given: {', '.join(unknown)}.")
    return parsed


async def answer_question(
    question: str,
    chunks: list[Chunk],
    ask: Callable[[str, str], Awaitable[str]],
) -> Answer:
    """Find the relevant policy text, ask the model, and check what it says."""
    if not question.strip():
        raise AnswerError("Please type a question.")

    hits = retrieve(question, chunks)
    if not hits:
        # Nothing relevant. Don't pay for a model call, and don't let it guess.
        return Answer(answer=NOT_FOUND, sources=[], found=False)

    reply = await ask(SYSTEM_PROMPT, build_prompt(question, hits))
    parsed = parse_answer(reply, allowed_ids={h.chunk.id for h in hits})

    return Answer(answer=parsed.answer, sources=parsed.sources, found=bool(parsed.sources))
