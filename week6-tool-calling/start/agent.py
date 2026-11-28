"""Week 6: the agent loop. The model decides which tools to use."""

import asyncio
from typing import Awaitable, Callable

from pydantic import BaseModel

from chunks import Chunk
from tools import TOOLS, run_tool

MAX_STEPS = 5   # the most times we will go back to the model for one message

SYSTEM_PROMPT = """You are the customer operations assistant for Northwind Goods, an online shop.

You have tools. Use them to look things up. Never guess an order's details or
the refund policy from memory.

- For a specific order number, use lookup_order.
- For questions about returns, refunds, exchanges or shipping costs, use search_policy,
  and answer only from the excerpts it returns. Mention the excerpt id, like [policy-1].
- If a tool returns an error, or nothing relevant, say so plainly. Do not make something up.

Keep answers short and friendly."""


class AgentError(Exception):
    """Raised with a message that is safe to show to a person."""


class ToolCall(BaseModel):
    name: str
    input: dict
    result: str


class AgentReply(BaseModel):
    answer: str
    tool_calls: list[ToolCall]


def text_of(response) -> str:
    """All the text in a model response, joined."""
    return "".join(block.text for block in response.content if block.type == "text").strip()


# TODO 3: write tool_results(blocks, chunks) -> (calls, results).
#   `blocks` is the model's response content. Some blocks are text, some are tool_use
#   (each tool_use block has .id, .name and .input).
#   1. uses = [block for block in blocks if block.type == "tool_use"]
#   2. outputs = await asyncio.gather(*(run_tool(b.name, b.input, chunks) for b in uses))
#      (all the tools run at the same time, like Week 3's /batch)
#   3. calls   = [ToolCall(name=b.name, input=b.input, result=out) for b, out in zip(uses, outputs)]
#      results = [{"type": "tool_result", "tool_use_id": b.id, "content": out} for ...same zip...]
#   4. return calls, results
async def tool_results(blocks, chunks: list[Chunk]) -> tuple[list[ToolCall], list[dict]]:
    uses = [block for block in blocks if block.type == "tool_use"]
    outputs = await asyncio.gather(*(run_tool(b.name, b.input, chunks) for b in uses))

    calls = [ToolCall(name=b.name, input=b.input, result=out) for b, out in zip(uses, outputs)]
    results = [
        {"type": "tool_result", "tool_use_id": b.id, "content": out}
        for b, out in zip(uses, outputs)
    ]
    return calls, results


# TODO 4: write run_agent(message, chat, chunks) -> AgentReply. The loop:
#   blank message -> raise AgentError("Please type a message.")
#   messages = [{"role": "user", "content": message}]
#   calls = []
#   repeat up to MAX_STEPS times:
#       response = await chat(SYSTEM_PROMPT, messages, TOOLS)
#       if response.stop_reason != "tool_use":          (the model is done)
#           answer = text_of(response)
#           empty answer -> raise AgentError("The agent sent back an empty reply.")
#           return AgentReply(answer=answer, tool_calls=calls)
#       messages.append({"role": "assistant", "content": response.content})
#       new_calls, results = await tool_results(response.content, chunks)
#       calls.extend(new_calls)
#       messages.append({"role": "user", "content": results})
#   after the loop -> raise AgentError(f"The agent did not finish within {MAX_STEPS} steps.")
async def run_agent(
    message: str,
    chat: Callable[[str, list, list], Awaitable],
    chunks: list[Chunk],
) -> AgentReply:
    if not message.strip():
        raise AgentError("Please type a message.")

    messages = [{"role": "user", "content": message}]
    calls: list[ToolCall] = []

    for _ in range(MAX_STEPS):
        response = await chat(SYSTEM_PROMPT, messages, TOOLS)

        if response.stop_reason != "tool_use":
            answer = text_of(response)
            if not answer:
                raise AgentError("The agent sent back an empty reply.")
            return AgentReply(answer=answer, tool_calls=calls)

        messages.append({"role": "assistant", "content": response.content})
        new_calls, results = await tool_results(response.content, chunks)
        calls.extend(new_calls)
        messages.append({"role": "user", "content": results})

    raise AgentError(f"The agent did not finish within {MAX_STEPS} steps.")
