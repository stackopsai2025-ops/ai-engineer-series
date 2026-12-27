"""Week 10 (finished): the same service, now ready to be shipped in a container.

Run it:   STAFF_API_KEY=pick-a-long-secret FAKE_LLM=1 python -m uvicorn main:app --port 8001 --reload
Docs:     http://127.0.0.1:8001/docs   (click Authorize, paste a key)
Database: agent.db next to the code (in Docker: /data/agent.db, on a volume)
Health:   /health says the process is up. /ready says it can do work (the database answers).
Keys:     customers: demo-key-001 (CUST-001), demo-key-002 (CUST-002), demo-key-003 (CUST-003)
          staff:     whatever you set in STAFF_API_KEY. If you do not set it, nobody is staff.
Try it:   REFUND_TODAY=2026-10-05 STAFF_API_KEY=staff-secret FAKE_LLM=1 python -m uvicorn main:app --port 8001
          curl -H "X-API-Key: demo-key-001" -X POST localhost:8001/agent -H "Content-Type: application/json" \
               -d '{"message": "I want a refund for ORD-1001 because they are broken"}'
          curl -H "X-API-Key: staff-secret" -X POST localhost:8001/refunds/1/approve
"""

import asyncio
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator

import db
from auth import current_customer, require_staff
from agent import AgentError, AgentReply, run_agent
from answer import Answer, AnswerError, answer_question
from chunks import load_chunks
from config import check_settings
from extract import CustomerRequest, ExtractionError, extract_request
from db import in_db
from fake_llm import fake_ask, fake_chat
from llm import LLMError, ask_model_async, chat_model_async
from workflow import RefundOut, WorkflowError, decide

POLICY_PATH = Path(os.environ.get("POLICY_PATH", Path(__file__).resolve().parent / "policy.md"))

@asynccontextmanager
async def lifespan(app):
    check_settings()   # a bad setting stops the service before it takes any traffic
    yield


app = FastAPI(title="AI Customer Operations Agent", lifespan=lifespan)

# This only adds the Authorize button to /docs. The real checks are current_customer and require_staff.
_docs_button = APIKeyHeader(name="X-API-Key", auto_error=False)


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


# /ready is for the platform that runs us (a load balancer, ECS, Kubernetes). It asks one question:
# "can this copy do real work right now?" It needs no key. It says nothing about customers.
@app.get("/ready")
async def ready():
    try:
        await in_db(lambda conn: conn.execute("SELECT 1").fetchone())
    except Exception:
        raise HTTPException(status_code=503, detail="Database is not reachable.")
    return {"status": "ready"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/orders/{order_id}", response_model=OrderOut, dependencies=[Security(_docs_button)])
async def read_order(order_id: str, customer_id: str = Depends(current_customer)):
    order = await in_db(db.get_order_for_customer, order_id, customer_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {order_id} was not found.")
    return order


@app.get("/orders", response_model=list[OrderOut], dependencies=[Security(_docs_button)])
async def read_orders(status: Optional[str] = None, customer_id: str = Depends(current_customer)):
    return await in_db(db.list_orders_for_customer, customer_id, status)


@app.post("/extract", response_model=CustomerRequest, dependencies=[Security(_docs_button)])
async def extract(body: MessageIn, ask=Depends(get_ask), customer_id: str = Depends(current_customer)):
    try:
        request = await extract_request(body.message, ask=ask)
    except (LLMError, ExtractionError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_request, body.message, request)
    return request


@app.post("/handle", response_model=HandleOut, dependencies=[Security(_docs_button)])
async def handle(body: MessageIn, ask=Depends(get_ask), customer_id: str = Depends(current_customer)):
    try:
        request = await extract_request(body.message, ask=ask)
    except (LLMError, ExtractionError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_request, body.message, request)

    if request.order_id is None:
        return HandleOut(request=request, note="No order number found in the message.")

    order = await in_db(db.get_order_for_customer, request.order_id, customer_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order {request.order_id} was not found.")
    return HandleOut(request=request, order=order)


@app.post("/batch", response_model=BatchOut, dependencies=[Security(_docs_button)])
async def batch(body: BatchIn, ask=Depends(get_ask), customer_id: str = Depends(current_customer)):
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


@app.post("/ask", response_model=Answer, dependencies=[Security(_docs_button)])
async def ask_policy(
    body: AskIn,
    ask=Depends(get_ask),
    chunks=Depends(get_chunks),
    customer_id: str = Depends(current_customer),
):
    try:
        answer = await answer_question(body.question, chunks, ask=ask)
    except (LLMError, AnswerError) as error:
        raise HTTPException(status_code=502, detail=str(error))

    await in_db(db.save_answer, body.question, answer)
    return answer


@app.get("/history", response_model=HistoryOut, dependencies=[Security(_docs_button), Depends(require_staff)])
async def history(limit: int = Query(10, ge=1, le=50)):
    return await in_db(db.recent_history, limit)


@app.post("/agent", response_model=AgentReply, dependencies=[Security(_docs_button)])
async def agent(
    body: MessageIn,
    chat=Depends(get_chat),
    chunks=Depends(get_chunks),
    customer_id: str = Depends(current_customer),
):
    try:
        return await run_agent(body.message, chat, chunks, customer_id)
    except (LLMError, AgentError) as error:
        raise HTTPException(status_code=502, detail=str(error))


# Refunds are staff only. A customer key gets 403, no key or a wrong key gets 401.
STAFF = [Security(_docs_button), Depends(require_staff)]


@app.get("/refunds", response_model=list[RefundOut], dependencies=STAFF)
async def refunds(status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$")):
    return await in_db(db.list_refunds, status)


@app.post("/refunds/{refund_id}/approve", response_model=RefundOut, dependencies=STAFF)
async def approve_refund(refund_id: int):
    try:
        return await decide(refund_id, approve=True)
    except WorkflowError as error:
        raise HTTPException(status_code=error.code, detail=str(error))


@app.post("/refunds/{refund_id}/reject", response_model=RefundOut, dependencies=STAFF)
async def reject_refund(refund_id: int):
    try:
        return await decide(refund_id, approve=False)
    except WorkflowError as error:
        raise HTTPException(status_code=error.code, detail=str(error))
