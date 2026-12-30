# Week 6: Tool calling, let the model choose

Part of the **AI Engineer** series. Until now, our code decided which function to run: if the message had an order number we looked it up, if it was a policy question we searched. This week the **model decides**. We give it tools, and it chooses which to use, in what order, and when it has enough to answer. That is the step from a chatbot to an **agent**.

Watch the video: `https://youtu.be/V42wHByyI_o?si=yl03bu_PYP0zOeV2`

## What you build

`POST /agent` takes a customer message and returns the answer plus a record of every tool the model used:

```json
{ "answer": "Order ORD-1001 is a Wireless Headphones, status: delivered. You can return most items within 30 days of the delivery date. [policy-1]",
  "tool_calls": [
    { "name": "lookup_order",  "input": {"order_id": "ORD-1001"}, "result": "{...}" },
    { "name": "search_policy", "input": {"question": "..."},      "result": "{...}" } ] }
```

The three tools:

| Tool | What it does |
|---|---|
| `lookup_order` | One order by its number (from the Week 5 database) |
| `list_orders` | Orders, optionally filtered by status |
| `search_policy` | Policy excerpts that match a question (the Week 4 search) |

How it works: **the loop**

1. We send the model the message and the tool descriptions.
2. The model either answers, or replies "I want to use this tool with these arguments".
3. We run the tool and send the result back.
4. Repeat until the model answers, or we hit a step limit.

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

You do **not** need an API key to finish this week. `FAKE_LLM=1` turns on a pretend model that picks tools from keywords.

## Folders

- `policy.md` is the refund policy from Week 4.
- `start/` has TODOs 1 to 5. This is where you work. The database, search and answer code from earlier weeks is provided.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It plays the part of the model, and uses temporary databases.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `tools.py` | `TOOLS`: describe the three tools to the model |
| 2 | `tools.py` | `run_tool`: run a tool, and turn problems into error messages |
| 3 | `agent.py` | `tool_results`: run the requested tools at the same time |
| 4 | `agent.py` | `run_agent`: the loop, with a step limit |
| 5 | `main.py` | `POST /agent` |

After TODO 4, try the agent from the terminal:

```bash
cd start
FAKE_LLM=1 python try_agent.py "Where is ORD-1002?"
FAKE_LLM=1 python try_agent.py "Can I still return ORD-1001? It was delivered"
```

## Run the service

```bash
cd start        # or finished
FAKE_LLM=1 uvicorn main:app --port 8001 --reload
# Windows PowerShell:  $env:FAKE_LLM="1"; uvicorn main:app --port 8001 --reload
```

Open http://127.0.0.1:8001/docs and try `POST /agent`.

To use the real model, set your key and leave out `FAKE_LLM`:

```bash
export ANTHROPIC_API_KEY="your-key"   # Windows PowerShell: $env:ANTHROPIC_API_KEY="your-key"
uvicorn main:app --port 8001 --reload
```

Never put your key in the code or in git. The real model is not covered by the checks, so expect its choices to differ a little from the pretend one.

## Rules for tools

1. **The description is the product.** The model only knows a tool through its description. Say what it does, what it returns, and when to use it (and when not to).
2. **Tools never crash the agent.** Return an `{"error": ...}` message, so the model can read it and recover.
3. **Always set a step limit.** A model that keeps asking for tools must be stopped.
4. **Start read-only.** All three tools here only read. Tools that change things (refunds, emails) need a human to approve them, which is Week 7.
5. **Never trust the arguments.** The model's arguments are input like any other: they go through the `?` placeholders from Week 5.

## Next: Week 7

Workflows and human approval: tools that change things, with a person who must say yes first.
