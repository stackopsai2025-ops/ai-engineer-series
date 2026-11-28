"""Week 6: the tools the agent can use, and how to run them.

A tool has two halves:
  1. a DESCRIPTION the model reads, so it knows what the tool is for
  2. a FUNCTION we run, when the model asks for it
"""

import json

from chunks import Chunk
from db import get_order, in_db, list_orders
from search import retrieve

# TODO 1: describe the three tools to the model. Each tool is a dictionary with
#   "name":         what the model writes when it wants the tool
#   "description":  tells the model WHEN to use it. This is the most important part.
#   "input_schema": the arguments, as a JSON schema:
#       {"type": "object",
#        "properties": {"arg_name": {"type": "string", "description": "..."}},
#        "required": ["arg_name"]}
#
# 1. lookup_order   one argument, order_id (required). For a specific order number like ORD-1001.
# 2. list_orders    one OPTIONAL argument, status. For orders in general, e.g. "all shipped orders".
#                   (an optional argument is simply not listed under "required")
# 3. search_policy  one argument, question (required). For returns, refunds, exchanges, shipping
#                   costs, damaged items, gift cards. It returns excerpts with ids like policy-1.
#
# Write descriptions as if explaining to a new colleague: what it does, what it
# returns, and when to use it (and when NOT to).
TOOLS = [{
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


# TODO 2: write run_tool(name, arguments, chunks) -> str. It returns a JSON string and NEVER raises.
#
#   lookup_order:   order = await in_db(get_order, arguments["order_id"])
#                   no order?  return json.dumps({"error": f"Order {order_id} was not found."})
#                   otherwise  return json.dumps(order)
#   list_orders:    return json.dumps(await in_db(list_orders, arguments.get("status")))
#   search_policy:  hits = retrieve(arguments["question"], chunks)
#                   no hits? return json.dumps({"excerpts": [], "note": "Nothing relevant found in the policy."})
#                   otherwise return json.dumps({"excerpts": [{"id": h.chunk.id, "title": h.chunk.title,
#                                                              "text": h.chunk.text} for h in hits]})
#   anything else:  return json.dumps({"error": f"Unknown tool: {name}"})
#
# Wrap it all in try / except (KeyError, TypeError, ValueError) and return
# json.dumps({"error": "The tool was called with missing or wrong arguments."})
# so a bad call from the model becomes a message it can read, not a crash.
async def run_tool(name: str, arguments: dict, chunks: list[Chunk]) -> str:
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
