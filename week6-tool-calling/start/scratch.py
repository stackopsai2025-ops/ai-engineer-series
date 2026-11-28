import asyncio

from chunks import load_chunks
from tools import run_tool

chunks = load_chunks("../policy.md")
print(asyncio.run(run_tool("lookup_order", {"order_id": "ORD-1001"}, chunks)))
print(asyncio.run(run_tool("lookup_order", {"order_id": "ORD-9999"}, chunks)))
print(asyncio.run(run_tool("delete_everything", {}, chunks)))
print(asyncio.run(run_tool("lookup_order", {}, chunks)))