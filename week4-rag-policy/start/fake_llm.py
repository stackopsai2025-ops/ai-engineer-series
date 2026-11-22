"""Provided: a pretend model, so you can run the service without an API key.

It is NOT smart. It does two jobs, picked by looking at the prompt:
  - a customer message to pull details from (Week 2 and 3): keyword rules
  - a question with policy excerpts (Week 4): it picks the excerpt that shares
    the most words with the question and answers with that excerpt's first sentence

It waits before answering, like a real model. Change the wait with FAKE_DELAY.
"""

import asyncio
import json
import os
import re

PRODUCTS = ["headphones", "keyboard", "charger", "laptop stand"]
SKIP = {"what", "when", "does", "have", "with", "that", "this", "from", "your",
        "about", "which", "there", "their", "would", "could", "should", "many", "much"}


def _answer_from_excerpts(user: str) -> str:
    question = user.split("Question:")[-1].strip().lower()
    words = {w for w in re.findall(r"[a-z]{4,}", question) if w not in SKIP}

    best_id, best_text, best_score = None, "", 0
    for match in re.finditer(r"\[(policy-\d+)\] (.+?)\n(.*?)(?=\n\[policy-|\nQuestion:)", user, re.S):
        chunk_id, title, body = match.groups()
        text = (title + " " + body).lower()
        score = sum(1 for w in words if w in text)
        if score > best_score:
            best_id, best_text, best_score = chunk_id, body.strip(), score

    if best_id is None:
        return json.dumps({"answer": "I couldn't find that in the refund policy.", "sources": []})
    first_sentence = re.split(r"(?<=[.!?])\s", best_text.replace("\n", " "), maxsplit=1)[0]
    return json.dumps({"answer": first_sentence, "sources": [best_id]})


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
