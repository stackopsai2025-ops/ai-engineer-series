"""Provided: a pretend model, so you can run the service without an API key.

It is NOT smart. It does two jobs, picked by looking at the prompt:
  - a customer message to pull details from (Week 2 and 3): keyword rules
  - a question with policy excerpts (Week 4): it picks the excerpt, then the sentence, that
    shares the most words with the question

It waits before answering, like a real model. Change the wait with FAKE_DELAY.
"""

import asyncio
import json
import os
import re
from types import SimpleNamespace

PRODUCTS = ["headphones", "keyboard", "charger", "laptop stand"]
SKIP = {"what", "when", "does", "have", "with", "that", "this", "from", "your",
        "about", "which", "there", "their", "would", "could", "should", "many", "much"}


def _answer_from_excerpts(user: str) -> str:
    question = user.split("Question:")[-1].strip().lower()
    words = {w[:5] for w in re.findall(r"[a-z]{4,}", question) if w not in SKIP}

    def overlap(text: str) -> int:
        text = text.lower()
        return sum(1 for w in words if w in text)

    best_id, best_body, best_score = None, "", 0
    for match in re.finditer(r"\[(policy-\d+)\] (.+?)\n(.*?)(?=\n\[policy-|\nQuestion:)", user, re.S):
        chunk_id, title, body = match.groups()
        score = overlap(title + " " + body)
        if score > best_score:
            best_id, best_body, best_score = chunk_id, body.strip(), score

    if best_id is None:
        return json.dumps({"answer": "I couldn't find that in the refund policy.", "sources": []})

    sentences = re.split(r"(?<=[.!?])\s+", best_body.replace("\n", " "))
    wants_number = question.startswith("how")   # 'how long', 'how many'...
    best_sentence = max(
        sentences,
        key=lambda t: (overlap(t), wants_number and any(ch.isdigit() for ch in t)),
    )   # max keeps the first one on a full tie
    return json.dumps({"answer": best_sentence, "sources": [best_id]})


def _extract_from_message(user: str) -> str:
    text = user.lower()
    match = re.search(r"ord-\d{4}", text)
    order_id = match.group(0).upper() if match else None
    product = next((p for p in PRODUCTS if p in text), None)

    reason = None
    if "because" in text:
        reason = user[text.index("because") + len("because"):].split("\n")[0].strip(" .")

    if "return" in text or "refund" in text or "send back" in text:
        intent = "return"
    elif "where is" in text or "status" in text or "track" in text:
        intent = "order_status"
    else:
        intent = "other"

    return json.dumps(
        {"intent": intent, "order_id": order_id, "product": product, "reason": reason}
    )


async def fake_ask(system: str, user: str) -> str:
    await asyncio.sleep(float(os.environ.get("FAKE_DELAY", "1")))
    if "Policy excerpts" in user:
        return _answer_from_excerpts(user)
    return _extract_from_message(user)


# ---------- Week 6: a pretend model that uses tools ----------

POLICY_WORDS = ["return", "refund", "exchange", "policy", "shipping", "damaged", "gift card", "money back"]


def _blocks_and_results(messages):
    """Which tools were already asked for, and what they returned."""
    names_by_id, used, results = {}, [], {}
    for message in messages[1:]:
        if message["role"] == "assistant":
            for block in message["content"]:
                if block.type == "tool_use":
                    names_by_id[block.id] = block.name
                    used.append(block.name)
        else:
            for result in message["content"]:
                results[names_by_id[result["tool_use_id"]]] = json.loads(result["content"])
    return used, results


def _summary(results: dict) -> str:
    parts = []
    order = results.get("lookup_order")
    if order is not None:
        if "error" in order:
            parts.append("I couldn't find that order.")
        else:
            parts.append(f"Order {order['order_id']} is a {order['product']}, status: {order['status']}.")
    orders = results.get("list_orders")
    if orders is not None:
        ids = ", ".join(o["order_id"] for o in orders) or "none"
        parts.append(f"{len(orders)} matching orders: {ids}.")
    policy = results.get("search_policy")
    if policy is not None:
        excerpts = policy.get("excerpts", [])
        if excerpts:
            first = re.split(r"(?<=[.!?])\s+", excerpts[0]["text"])[0]
            parts.append(f"{first} [{excerpts[0]['id']}]")
        else:
            parts.append("I couldn't find that in the refund policy.")
    return " ".join(parts) or "I can help with orders and our refund policy. Try asking about an order number or a return."


async def fake_chat(system: str, messages: list, tools: list):
    """Decides which tools to use from keywords in the customer's message."""
    await asyncio.sleep(float(os.environ.get("FAKE_DELAY", "1")))

    message = messages[0]["content"]
    text = message.lower()
    used, results = _blocks_and_results(messages)

    wanted = []
    order = re.search(r"ord-\d{4}", text)
    if order:
        wanted.append(("lookup_order", {"order_id": order.group(0).upper()}))
    elif re.search(r"\b(orders|shipped|delivered)\b", text):
        status = "shipped" if "shipped" in text else "delivered" if "delivered" in text else None
        wanted.append(("list_orders", {"status": status} if status else {}))
    if any(word in text for word in POLICY_WORDS):
        wanted.append(("search_policy", {"question": message}))

    for name, arguments in wanted:
        if name not in used:
            block = SimpleNamespace(type="tool_use", id=f"toolu_{len(used) + 1}", name=name, input=arguments)
            return SimpleNamespace(stop_reason="tool_use", content=[block])

    reply = SimpleNamespace(type="text", text=_summary(results))
    return SimpleNamespace(stop_reason="end_turn", content=[reply])
