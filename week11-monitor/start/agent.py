"""Week 11 (start): the agent loop. Now it also counts the tokens every model call uses."""

import asyncio
from typing import Awaitable, Callable

from pydantic import BaseModel

from chunks import Chunk
from tools import TOOLS, run_tool
from usage import Tally, Usage   # TODO 2: you will use Tally in run_agent below

MAX_STEPS = 5   # the most times we will go back to the model for one message

SYSTEM_PROMPT = """You are the customer operations assistant for Northwind Goods, an online shop.

You have tools. Use them to look things up. Never guess an order's details or
the refund policy from memory.

- For a specific order number, use lookup_order.
- For questions about returns, refunds, exchanges or shipping costs, use search_policy,
  and answer only from the excerpts it returns. Mention the excerpt id, like [policy-1].
- If the customer clearly asks for a refund or wants to return an item, use request_refund.
  You cannot approve refunds. If the tool says the request is waiting for approval, tell the
  customer that a person will review it. Never say the money has been sent.
- If a tool returns an error, or nothing relevant, say so plainly. Do not make something up.

- You are talking to one signed-in customer, and you can only see their orders. If they ask
  about someone else's orders, or about every order, say you can only help with their own.

Keep answers short and friendly.

(This prompt is a request, not a lock. The real protection is in our code: every tool is
given the customer's id by the server, so even a model that is tricked cannot read other
people's orders.)"""


class AgentError(Exception):
    """Raised with a message that is safe to show to a person.

    A failed request can still have cost money (the model ran, then we gave up),
    so the error carries what was used.
    """

    def __init__(self, message: str, usage: Usage | None = None):
        super().__init__(message)
        self.usage = usage


class ToolCall(BaseModel):
    name: str
    input: dict
    result: str


class AgentReply(BaseModel):
    answer: str
    tool_calls: list[ToolCall]
    usage: Usage = Usage()


def text_of(response) -> str:
    """All the text in a model response, joined."""
    return "".join(block.text for block in response.content if block.type == "text").strip()


async def tool_results(blocks, chunks: list[Chunk], customer_id: str) -> tuple[list[ToolCall], list[dict]]:
    """Run every tool the model asked for, at the same time.

    Returns (what we want to show people, what we send back to the model).
    """
    uses = [block for block in blocks if block.type == "tool_use"]
    outputs = await asyncio.gather(*(run_tool(b.name, b.input, chunks, customer_id) for b in uses))

    calls = [ToolCall(name=b.name, input=b.input, result=out) for b, out in zip(uses, outputs)]
    results = [
        {"type": "tool_result", "tool_use_id": b.id, "content": out}
        for b, out in zip(uses, outputs)
    ]
    return calls, results


async def run_agent(
    message: str,
    chat: Callable[[str, list, list], Awaitable],
    chunks: list[Chunk],
    customer_id: str,
) -> AgentReply:
    """Let the model use tools until it has an answer, for one signed-in customer."""
    if not message.strip():
        raise AgentError("Please type a message.")

    messages = [{"role": "user", "content": message}]
    calls: list[ToolCall] = []

    # TODO 2: make a Tally here, call tally.add(response) after EVERY model call,
    # and pass usage=tally.usage() when you build the AgentReply AND in both AgentError raises.
    # (A failed request can still cost money, so the errors carry the usage too.)
    tally = Tally()
    for _ in range(MAX_STEPS):
        response = await chat(SYSTEM_PROMPT, messages, TOOLS)
        tally.add(response)
    
        if response.stop_reason != "tool_use":
            answer = text_of(response)
            if not answer:
                raise AgentError("The agent sent back an empty reply.", usage=tally.usage())
            return AgentReply(answer=answer, tool_calls=calls, usage=tally.usage())

        # The model wants tools. Keep its request in the conversation,
        # run the tools, and send the results back as the next message.
        messages.append({"role": "assistant", "content": response.content})
        new_calls, results = await tool_results(response.content, chunks, customer_id)
        calls.extend(new_calls)
        messages.append({"role": "user", "content": results})

    raise AgentError(f"The agent did not finish within {MAX_STEPS} steps.", usage=tally.usage())
