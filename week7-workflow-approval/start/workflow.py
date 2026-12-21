"""Week 7 (start): the refund workflow.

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

from db import create_refund, decide_refund, find_open_refund, get_order, get_refund, in_db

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


# TODO 2: the business rules, as plain code. No model, no database.
#
# check_refund_rules(order, today) returns None if the order can be refunded,
# otherwise a sentence saying why not. Check in this order:
#   1. order["status"] == "refunded":     f"Order {order['order_id']} was already refunded."
#   2. order["status"] != "delivered":    f"Order {order['order_id']} is {order['status']}, so it can't be refunded yet."
#   3. days since purchase > RETURN_WINDOW_DAYS:
#        days = (today - date.fromisoformat(order["purchase_date"])).days
#        f"Order {order['order_id']} was bought {days} days ago. Refunds must be requested within {RETURN_WINDOW_DAYS} days."
#   otherwise: return None
def check_refund_rules(order: dict, today: date) -> Optional[str]:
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


# TODO 3: step 1 of the workflow. request_refund(order_id, reason) -> RefundRequestResult
#
#   1. order = await in_db(get_order, order_id)
#      None -> RefundRequestResult(status="rejected", order_id=order_id, message=f"Order {order_id} was not found.")
#   2. problem = check_refund_rules(order, today())
#      a problem -> RefundRequestResult(status="rejected", order_id=order_id, message=problem)
#   3. waiting = await in_db(find_open_refund, order_id)
#      if there is one -> status="pending_approval", refund_id=waiting["id"], amount=waiting["amount"],
#                         message="A refund for this order is already waiting for approval."
#   4. otherwise refund_id = await in_db(create_refund, order_id, order["price"], reason)
#      -> status="pending_approval", refund_id=refund_id, amount=order["price"],
#         message="Sent for approval. A person must approve it before any money moves."
#
#   Two requests can arrive at the same moment. The database refuses the second open refund
#   (the unique index), which raises sqlite3.IntegrityError. Catch it around step 4 and
#   answer with the refund that is already waiting, as in step 3.
async def request_refund(order_id: str, reason: str) -> RefundRequestResult:
    order = await in_db(get_order, order_id)
    if order is None:
        return RefundRequestResult(
            status="rejected", order_id=order_id, message=f"Order {order_id} was not found."
        )

    problem = check_refund_rules(order, today())
    if problem:
        return RefundRequestResult(status="rejected", order_id=order_id, message=problem)
    waiting = await in_db(find_open_refund, order_id)
    if waiting is None:
        try:
            refund_id = await in_db(create_refund, order_id, order["price"], reason)
        except sqlite3.IntegrityError:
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
    


# TODO 4: step 2 of the workflow. decide(refund_id, approve) -> RefundOut
#
#   1. No such refund (await in_db(get_refund, refund_id) is None)?
#        raise WorkflowError(f"Refund {refund_id} was not found.", code=404)
#   2. changed = await in_db(decide_refund, refund_id, "approved" if approve else "rejected")
#   3. refund = await in_db(get_refund, refund_id)   (read it again, it has changed)
#   4. Not changed (someone already decided it)?
#        raise WorkflowError(f"Refund {refund_id} was already {refund['status']}.", code=409)
#   5. return RefundOut(**refund)
async def decide(refund_id: int, approve: bool) -> RefundOut:
    if await in_db(get_refund, refund_id) is None:
        raise WorkflowError(f"Refund {refund_id} was not found.", code=404)

    changed = await in_db(decide_refund, refund_id, "approved" if approve else "rejected")
    refund = await in_db(get_refund, refund_id)
    if not changed:
        raise WorkflowError(f"Refund {refund_id} was already {refund['status']}.", code=409)

    return RefundOut(**refund)
