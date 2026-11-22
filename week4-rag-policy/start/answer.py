"""Week 4: answer a question using only the retrieved policy text."""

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


# TODO 4: write build_prompt(question, hits) -> str.
# It must produce exactly this shape (one block per hit, best first):
#
#   Policy excerpts:
#
#   [policy-1] Return window
#   You can return most items within 30 days...
#
#   [policy-3] How refunds are paid
#   Refunds go back to...
#
#   Question: How many days do I have to return an item?
#
# Build a list of lines and "\n".join() them. Each hit has hit.chunk.id,
# hit.chunk.title and hit.chunk.text.
def build_prompt(question: str, hits: list[Hit]) -> str:
    parts = ["Policy excerpts:", ""]
    for hit in hits:
        parts.append(f"[{hit.chunk.id}] {hit.chunk.title}")
        parts.append(hit.chunk.text)
        parts.append("")
    parts.append(f"Question: {question}")
    return "\n".join(parts)

# TODO 5: write parse_answer(text, allowed_ids) -> ModelAnswer.
#   1. json.loads(clean_json(text))      bad JSON       -> AnswerError("The model's reply was not valid JSON.")
#   2. ModelAnswer.model_validate(data)  wrong shape    -> AnswerError("The model's reply did not have the right shape.")
#   3. every id in parsed.sources must be in allowed_ids. If the model cited one
#      it was NOT given, raise AnswerError(f"The model cited a source it was not given: {...}.")
#      (This is how you catch a made-up citation.)
def parse_answer(text: str, allowed_ids: set[str]) -> ModelAnswer:
    try:
        data = json.loads(clean_json(text))
    except ValueError:
        raise AnswerError("The model's reply wasnt valid JSON")

    try: 
        parsed = ModelAnswer.model_validate(data)
    except ValidationError:
        raise AnswerError("The models reply didn't have theright shape")

    unknown = [s for s in parsed.sources if s not in allowed_ids]
    if unknown:
        raise AnswerError(f"The model cited a source that it wasn't given: {', '.join(unknown)}.")
    return parsed

# TODO 6: write answer_question(question, chunks, ask) -> Answer.
#   1. a blank question          -> AnswerError("Please type a question.")
#   2. hits = retrieve(question, chunks)
#   3. no hits                   -> return Answer(answer=NOT_FOUND, sources=[], found=False)
#                                   WITHOUT calling the model (no cost, no guessing)
#   4. reply = await ask(SYSTEM_PROMPT, build_prompt(question, hits))
#   5. parsed = parse_answer(reply, allowed_ids={h.chunk.id for h in hits})
#   6. return Answer(answer=parsed.answer, sources=parsed.sources, found=bool(parsed.sources))
async def answer_question(
    question: str,
    chunks: list[Chunk],
    ask: Callable[[str, str], Awaitable[str]],
) -> Answer:
    if not question.strip():
        raise AnswerError("Please type a question")

    hits = retrieve(question, chunks)
    if not hits:
        return Answer(answer=NOT_FOUND, sources=[], found=False)

    reply = await ask(SYSTEM_PROMPT, build_prompt(question, hits))
    parsed = parse_answer(reply, allowed_ids={h.chunk.id for h in hits})

    return Answer(answer=parsed.answer, sources=parsed.sources, found=bool(parsed.sources))
