"""Week 7: the agent can request refunds. A person approves them.

Run it:   FAKE_LLM=1 uvicorn main:app --port 8001 --reload
Docs:     http://127.0.0.1:8001/docs
Database: agent.db, created next to the start/ and finished/ folders on first run
Try it:   REFUND_TODAY=2026-10-05 FAKE_LLM=1 uvicorn main:app --port 8001
          POST /agent  with  {"message": "I want a refund for ORD-1001 because they are broken"}
          then POST /refunds/1/approve
"""

import asyncio
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import db
from agent import AgentError, AgentReply, run_agent
from answer import Answer, AnswerError, answer_question
from chunks import load_chunks
from extract import CustomerRequest, ExtractionError, extract_request
from db import in_db
from fake_llm import fake_ask, fake_chat
from llm import LLMError, ask_model_async, chat_model_async
from workflow import RefundOut, WorkflowError, decide

POLICY_PATH = Path(os.environ.get("POLICY_PATH", Path(__file__).resolve().parent.parent / "policy.md"))

app = FastAPI(title="AI Customer Operations Agent")


# ---------- what comes in, what goes out ----------


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("message must not be blank")
        return value.strip()


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class OrderOut(BaseModel):
    order_id: str
    customer_id: str
    product: str
    purchase_date: str
    status: str
    price: float


class HandleOut(BaseModel):
    request: CustomerRequest
    order: Optional[OrderOut] = None
    note: Optional[str] = None


class BatchIn(BaseModel):
    messages: list[str] = Field(min_length=1, max_length=20)


class BatchItem(BaseModel):
    message: str
    ok: bool
    request: Optional[CustomerRequest] = None
    error: Optional[str] = None


class BatchOut(BaseModel):
    results: list[BatchItem]


class RequestRow(BaseModel):
    id: int
    created_at: str
    message: str
    intent: str
    order_id: Optional[str] = None
    product: Optional[str] = None
    reason: Optional[str] = None


class AnswerRow(BaseModel):
    id: int
    created_at: str
    question: str
    answer: str
    sources: list[str]
    found: bool


class HistoryOut(BaseModel):
    requests: list[RequestRow]
    answers: list[AnswerRow]


# ---------- dependencies and helpers ----------


def get_ask():
    """The model function. FAKE_LLM=1 gives you the free pretend model."""
    return fake_ask if os.environ.get("FAKE_LLM") == "1" else ask_model_async


@lru_cache
def _load_policy():
    return load_chunks(POLICY_PATH)


def get_chunks():
    """The policy, split into chunks. Loaded once, then reused."""
    return _load_policy()


def get_chat():
    """The model function that can use tools. FAKE_LLM=1 gives you the free pretend one."""
    return fake_chat if os.environ.get("FAKE_LLM") == "1" else chat_model_async


# ---------- endpoints ----------


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/orders/{order_id}", response_model=OrderOut)
async def read_order(order_id: str):
    order = await in_db(db.get_order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {order_id} was not found.")
    return order


@app.get("/orders", response_model=list[OrderOut])
async def read_orders(status: Optional[str] = None):
    return await in_db(db.list_orders, status)


@app.post("/extract", response_model=CustomerRequest)
async def extract(body: MessageIn, ask=Depends(get_ask)):
    try:
        request = await extract_request(body.message, ask=ask)
    except (LLMError, ExtractionError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_request, body.message, request)
    return request


@app.post("/handle", response_model=HandleOut)
async def handle(body: MessageIn, ask=Depends(get_ask)):
    try:
        request = await extract_request(body.message, ask=ask)
    except (LLMError, ExtractionError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_request, body.message, request)

    if request.order_id is None:
        return HandleOut(request=request, note="No order number found in the message.")

    order = await in_db(db.get_order, request.order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {request.order_id} was not found.")
    return HandleOut(request=request, order=order)


@app.post("/batch", response_model=BatchOut)
async def batch(body: BatchIn, ask=Depends(get_ask)):
    outcomes = await asyncio.gather(
        *(extract_request(message, ask=ask) for message in body.messages),
        return_exceptions=True,
    )

    results = []
    for message, outcome in zip(body.messages, outcomes):
        if isinstance(outcome, CustomerRequest):
            results.append(BatchItem(message=message, ok=True, request=outcome))
        elif isinstance(outcome, (LLMError, ExtractionError)):
            results.append(BatchItem(message=message, ok=False, error=str(outcome)))
        else:
            results.append(BatchItem(message=message, ok=False, error="Something went wrong."))
    return BatchOut(results=results)


@app.post("/ask", response_model=Answer)
async def ask_policy(body: AskIn, ask=Depends(get_ask), chunks=Depends(get_chunks)):
    try:
        answer = await answer_question(body.question, chunks, ask=ask)
    except (LLMError, AnswerError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_answer, body.question, answer)
    return answer


@app.get("/history", response_model=HistoryOut)
async def history(limit: int = Query(10, ge=1, le=50)):
    return await in_db(db.recent_history, limit)


@app.post("/agent", response_model=AgentReply)
async def agent(body: MessageIn, chat=Depends(get_chat), chunks=Depends(get_chunks)):
    try:
        return await run_agent(body.message, chat, chunks)
    except (LLMError, AgentError) as error:
        raise HTTPException(status_code=502, detail=str(error))


@app.get("/refunds", response_model=list[RefundOut])
async def refunds(status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$")):
    return await in_db(db.list_refunds, status)


# TODO 6: add the two approval endpoints.
#
#   POST /refunds/{refund_id}/approve   (response_model=RefundOut)
#   POST /refunds/{refund_id}/reject    (response_model=RefundOut)
#
# Each takes `refund_id: int` and returns `await decide(refund_id, approve=True)` (False for reject).
# decide() raises WorkflowError. Turn it into
#     raise HTTPException(status_code=error.code, detail=str(error))
# so a missing refund is a 404 and one that was already decided is a 409.
@app.post("/refunds/{refund_id}/approve", response_model=RefundOut)
async def approve_refund(refund_id: int):
    try:
        return await decide(refund_id, approve=True)
    except WorkflowError as error:
        raise HTTPException(status_code=error.code, detail=str(error))


@app.post("/refunds/{refund_id}/reject", response_model=RefundOut)
async def reject_refund(refund_id: int):
    try:
        return await decide(refund_id, approve=False)
    except WorkflowError as error:
        raise HTTPException(status_code=error.code, detail=str(error))

