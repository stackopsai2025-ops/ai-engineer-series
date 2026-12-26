"""Week 9 (start): the tools the agent can use, and how to run them.

A tool has two halves:
  1. a DESCRIPTION the model reads, so it knows what the tool is for
  2. a FUNCTION we run, when the model asks for it
"""

import json

from chunks import Chunk
from db import get_order, get_order_for_customer, in_db, list_orders, list_orders_for_customer
from search import retrieve
from workflow import request_refund

TOOLS = [
    {
        "name": "lookup_order",
        "description": (
            "Look up one customer order by its order number (like ORD-1001). "
            "Returns the product, purchase date, status and price. "
            "Use this whenever the customer mentions a specific order number."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "The order number, for example ORD-1001",
                },
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "list_orders",
        "description": (
            "List the signed-in customer's own orders, optionally only those with a given status. "
            "Use this when the customer asks about their orders in general, "
            "for example all shipped orders. "
            "Do not use it when they gave a specific order number."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Only return orders with this status, for example shipped or delivered. Leave out for all orders.",
                },
            },
        },
    },
    {
        "name": "search_policy",
        "description": (
            "Search the shop's refund and returns policy. Returns the most relevant "
            "policy excerpts, each with an id like policy-1. "
            "Use this for any question about returns, refunds, exchanges, "
            "shipping costs, damaged items or gift cards."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "What to look up in the policy, in plain words",
                },
            },
            "required": ["question"],
        },
    },
    {
        "name": "request_refund",
        "description": (
            "Ask for a refund on one delivered order. This does NOT refund anything: "
            "it checks the refund rules and sends the request to a person for approval. "
            "Use it only when the customer clearly asks for a refund or wants to return an item. "
            "Do not use it for questions about the policy. "
            "Do not call it twice for the same order."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "The order number, for example ORD-1001",
                },
                "reason": {
                    "type": "string",
                    "description": "Why the customer wants the refund, in their own words",
                },
            },
            "required": ["order_id", "reason"],
        },
    },
]


async def run_tool(name: str, arguments: dict, chunks: list[Chunk], customer_id: str) -> str:
    """Run one tool for one signed-in customer and return its result as a JSON string. This never raises.

    customer_id comes from the login, passed in by our code. It is NOT one of the tool's
    arguments, so the model has no way to ask for somebody else's orders.

    If something goes wrong we return an {"error": ...} result instead, so the
    model can read it and decide what to do (try again, or tell the customer).
    """
    try:
        if name == "lookup_order":
            order_id = arguments["order_id"]
            # TODO 3: use get_order_for_customer(order_id, customer_id) instead, so that somebody
            # else's order looks exactly like a missing one. (get_order has no idea who is asking.)
            order = await in_db(get_order_for_customer, order_id, customer_id)
            if order is None:
                return json.dumps({"error": f"Order {order_id} was not found."})
            return json.dumps(order)

        if name == "list_orders":
            # TODO 3: use list_orders_for_customer(customer_id, status) so only THEIR orders come back.
            return json.dumps(await in_db(list_orders_for_customer, customer_id, arguments.get("status")))

        if name == "search_policy":
            hits = retrieve(arguments["question"], chunks)
            if not hits:
                return json.dumps({"excerpts": [], "note": "Nothing relevant found in the policy."})
            excerpts = [
                {"id": h.chunk.id, "title": h.chunk.title, "text": h.chunk.text} for h in hits
            ]
            return json.dumps({"excerpts": excerpts})

        if name == "request_refund":
            # (provided) request_refund already checks that the order belongs to this customer.
            result = await request_refund(arguments["order_id"], arguments["reason"], customer_id)
            return result.model_dump_json()

        return json.dumps({"error": f"Unknown tool: {name}"})

    except (KeyError, TypeError, ValueError):
        return json.dumps({"error": "The tool was called with missing or wrong arguments."})
