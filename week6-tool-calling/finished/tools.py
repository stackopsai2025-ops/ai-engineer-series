"""Week 6 (finished): the tools the agent can use, and how to run them.

A tool has two halves:
  1. a DESCRIPTION the model reads, so it knows what the tool is for
  2. a FUNCTION we run, when the model asks for it
"""

import json

from chunks import Chunk
from db import get_order, in_db, list_orders
from search import retrieve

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
            "List orders, optionally only those with a given status. "
            "Use this when the customer asks about orders in general, "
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
]


async def run_tool(name: str, arguments: dict, chunks: list[Chunk]) -> str:
    """Run one tool and return its result as a JSON string. This never raises.

    If something goes wrong we return an {"error": ...} result instead, so the
    model can read it and decide what to do (try again, or tell the customer).
    """
    try:
        if name == "lookup_order":
            order_id = arguments["order_id"]
            order = await in_db(get_order, order_id)
            if order is None:
                return json.dumps({"error": f"Order {order_id} was not found."})
            return json.dumps(order)

        if name == "list_orders":
            return json.dumps(await in_db(list_orders, arguments.get("status")))

        if name == "search_policy":
            hits = retrieve(arguments["question"], chunks)
            if not hits:
                return json.dumps({"excerpts": [], "note": "Nothing relevant found in the policy."})
            excerpts = [
                {"id": h.chunk.id, "title": h.chunk.title, "text": h.chunk.text} for h in hits
            ]
            return json.dumps({"excerpts": excerpts})

        return json.dumps({"error": f"Unknown tool: {name}"})

    except (KeyError, TypeError, ValueError):
        return json.dumps({"error": "The tool was called with missing or wrong arguments."})
