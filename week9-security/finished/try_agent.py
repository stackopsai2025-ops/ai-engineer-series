"""Provided: talk to the agent from the terminal, and watch it choose tools.

    FAKE_LLM=1 python try_agent.py "Where is ORD-1001?"
    REFUND_TODAY=2026-10-05 FAKE_LLM=1 python try_agent.py "I want a refund for ORD-1001 because they are broken"
    python try_agent.py "Can I return opened headphones?"      (real model, needs ANTHROPIC_API_KEY)
    CUSTOMER_ID=CUST-002 FAKE_LLM=1 python try_agent.py "Where is ORD-1002?"   (pick who you are; default CUST-001)
"""

import asyncio
import os
import sys
from pathlib import Path

from agent import run_agent
from chunks import load_chunks
from fake_llm import fake_chat
from llm import LLMError, chat_model_async

message = " ".join(sys.argv[1:]) or "Where is ORD-1001?"
customer_id = os.environ.get("CUSTOMER_ID", "CUST-001")
chat = fake_chat if os.environ.get("FAKE_LLM") == "1" else chat_model_async
chunks = load_chunks(Path(__file__).resolve().parent.parent / "policy.md")

print(f"Customer {customer_id}: {message}\n")
try:
    reply = asyncio.run(run_agent(message, chat, chunks, customer_id))
except (LLMError, Exception) as error:
    raise SystemExit(f"Failed: {error}")

for call in reply.tool_calls:
    print(f"  tool: {call.name}({call.input})")
    print(f"        -> {call.result[:110]}")
print(f"\nAgent: {reply.answer}")
