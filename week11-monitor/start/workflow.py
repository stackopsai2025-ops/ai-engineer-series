"""Week 9 (finished): the refund workflow.

The agent can only REQUEST a refund. This code applies the rules, saves the request,
and waits. A human approves or rejects it. Only then does anything change.

    customer message -> agent -> request_refund -> rules -> saved as "pending"
                                                               |
                                              a person calls /approve or /reject
"""

import os
import sqlite3
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel

from db import create_refund, decide_refund, find_open_refund, get_order_for_customer, get_refund, in_db

RETURN_WINDOW_DAYS = 30


class WorkflowError(Exception):
    """A problem with a message that is safe to show, and the HTTP status that fits it."""

    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


class RefundOut(BaseModel):
    """One refund, as the approval endpoints show it."""

    id: int
    order_id: str
    amount: float
    reason: str
    status: str
    created_at: str
    decided_at: Optional[str] = None


class RefundRequestResult(BaseModel):
    """What the agent gets back after asking for a refund."""

    status: Literal["pending_approval", "rejected"]
    order_id: str
    refund_id: Optional[int] = None
    amount: Optional[float] = None
    message: str


def today() -> date:
    """Provided: today's date.

    Our sample orders are dated in the past, so REFUND_TODAY lets you pretend it is
    another day (for example REFUND_TODAY=2026-10-05) and keep the demo the same.
    """
    pretend = os.environ.get("REFUND_TODAY")
    return date.fromisoformat(pretend) if pretend else date.today()


def check_refund_rules(order: dict, today: date) -> Optional[str]:
    """The business rules, in plain code. No model, no database.

    Returns None if the order can be refunded, otherwise the reason why not.
    """
    if order["status"] == "refunded":
        return f"Order {order['order_id']} was already refunded."
    if order["status"] != "delivered":
        return f"Order {order['order_id']} is {order['status']}, so it can't be refunded yet."

    days = (today - date.fromisoformat(order["purchase_date"])).days
    if days > RETURN_WINDOW_DAYS:
        return (
            f"Order {order['order_id']} was bought {days} days ago. "
            f"Refunds must be requested within {RETURN_WINDOW_DAYS} days."
        )
    return None


async def request_refund(order_id: str, reason: str, customer_id: str) -> RefundRequestResult:
    """Step 1 of the workflow: check the rules, and if they pass, save a PENDING request.

    Only the order's owner can ask. Somebody else's order looks exactly like a missing one.
    """
    order = await in_db(get_order_for_customer, order_id, customer_id)
    if order is None:
        return RefundRequestResult(
            status="rejected", order_id=order_id, message=f"Order {order_id} was not found."
        )

    problem = check_refund_rules(order, today())
    if problem:
        return RefundRequestResult(status="rejected", order_id=order_id, message=problem)

    # One open request per order. The database enforces it too (see the unique index in db.py).
    waiting = await in_db(find_open_refund, order_id)
    if waiting is None:
        try:
            refund_id = await in_db(create_refund, order_id, order["price"], reason)
        except sqlite3.IntegrityError:   # another request got in first
            waiting = await in_db(find_open_refund, order_id)
        else:
            return RefundRequestResult(
                status="pending_approval",
                order_id=order_id,
                refund_id=refund_id,
                amount=order["price"],
                message="Sent for approval. A person must approve it before any money moves.",
            )

    return RefundRequestResult(
        status="pending_approval",
        order_id=order_id,
        refund_id=waiting["id"],
        amount=waiting["amount"],
        message="A refund for this order is already waiting for approval.",
    )


async def decide(refund_id: int, approve: bool) -> RefundOut:
    """Step 2 of the workflow: a person approves or rejects a pending refund."""
    if await in_db(get_refund, refund_id) is None:
        raise WorkflowError(f"Refund {refund_id} was not found.", code=404)

    changed = await in_db(decide_refund, refund_id, "approved" if approve else "rejected")
    refund = await in_db(get_refund, refund_id)
    if not changed:
        raise WorkflowError(f"Refund {refund_id} was already {refund['status']}.", code=409)

    # This is where a real shop would call its payment provider to send the money.
    return RefundOut(**refund)
