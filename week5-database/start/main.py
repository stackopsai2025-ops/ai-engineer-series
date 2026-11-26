"""Week 5: the agent now remembers, in a database.

Run it:   FAKE_LLM=1 uvicorn main:app --port 8001 --reload
Docs:     http://127.0.0.1:8001/docs
Database: agent.db, created next to the start/ and finished/ folders on first run
"""

import asyncio
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import db
from answer import Answer, AnswerError, answer_question
from chunks import load_chunks
from extract import CustomerRequest, ExtractionError, extract_request
from fake_llm import fake_ask
from llm import LLMError, ask_model_async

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


async def in_db(function, *args):
    """Run one database function without freezing the service.

    sqlite3 is blocking code (Week 3: blocking code freezes everything), so we
    run it in a helper thread. Each call opens its own connection and closes it.
    """

    def run():
        conn = db.connect()
        try:
            return function(conn, *args)
        finally:
            conn.close()

    return await asyncio.to_thread(run)


# ---------- endpoints ----------


@app.get("/health")
async def health():
    return {"status": "ok"}


# TODO 7: add two read endpoints for orders.
#
#   GET /orders/{order_id}   (response_model=OrderOut)
#       order = await in_db(db.get_order, order_id)
#       no order? raise HTTPException(status_code=404, detail=f"Order {order_id} was not found.")
#
#   GET /orders               (response_model=list[OrderOut])
#       takes an optional query parameter  status: Optional[str] = None
#       return await in_db(db.list_orders, status)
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

    await in_db(db.save_request, body.message, answer)
    return answer


# TODO 9: add GET /history (response_model=HistoryOut).
# It takes a query parameter  limit: int = Query(10, ge=1, le=50)
# and returns  await in_db(db.recent_history, limit)
@app.get("/history", response_model=HistoryOut)
async def history(limit: int = Query(10, ge=1, le=50)):
    return await in_db(db.recent_history, limit)
