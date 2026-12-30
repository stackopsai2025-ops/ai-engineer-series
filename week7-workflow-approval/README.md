# Week 7: Workflows and human approval

Part of the **AI Engineer** series. In Week 6 the agent got tools, but all of them only *read*. This week it gets a tool that *changes* things: asking for a refund. And money is exactly where you do not let a model act alone.

So the agent can only **request** a refund. Plain code checks the rules. A **person** approves or rejects it. Only then does anything change.

Watch the video: `https://youtu.be/gCQXYq6cScc?si=xNI8Gm2UnD6Yq_z-`

## What you build

```
customer message
      |
      v
   agent (model)  --- request_refund --->  rules (plain code)
                                             |
                          rejected  <--------+--------> saved as "pending"
                       (with the reason)                        |
                                                   a person calls /approve or /reject
                                                                |
                                                refund approved, order marked "refunded"
```

| Endpoint | What it does |
|---|---|
| `POST /agent` | Same as Week 6, plus the new `request_refund` tool |
| `GET /refunds?status=pending` | The refunds waiting for a person |
| `POST /refunds/{id}/approve` | A person approves. The order becomes `refunded` |
| `POST /refunds/{id}/reject` | A person rejects. The order is untouched |

The refund rules (in `workflow.py`): the order must be **delivered**, **not already refunded**, and bought within **30 days**. There is only ever one open refund per order.

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

No API key is needed to finish this week. `FAKE_LLM=1` turns on the pretend model.

**Pretend it is early October.** The sample orders are dated in the past, so by the real date every refund would be "too old". Set `REFUND_TODAY` and the demo behaves the same for everyone:

```bash
export REFUND_TODAY=2026-10-05      # Windows PowerShell: $env:REFUND_TODAY="2026-10-05"
```

With that date: ORD-1001 and ORD-6000 can be refunded, ORD-1002 is too old, ORD-1003 is not delivered yet.

## Folders

- `start/` has TODOs 1 to 6. This is where you work. Everything from Weeks 1 to 6 is provided.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It needs no key, no server and no internet.
- `policy.md` is the refund policy from Week 4.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `db.py` | `create_refund` and `decide_refund`. A refund can be decided once, and approving marks the order refunded in the same transaction |
| 2 | `workflow.py` | `check_refund_rules`: the business rules as plain code |
| 3 | `workflow.py` | `request_refund`: check the rules, save a pending refund |
| 4 | `workflow.py` | `decide`: a person approves or rejects |
| 5 | `tools.py` | Give the agent the `request_refund` tool (and no tool that approves) |
| 6 | `main.py` | `POST /refunds/{id}/approve` and `/reject` |

After TODO 5, try the agent from the terminal:

```bash
cd start
REFUND_TODAY=2026-10-05 FAKE_LLM=1 python try_agent.py "I want a refund for ORD-1001 because they are broken"
REFUND_TODAY=2026-10-05 FAKE_LLM=1 python try_agent.py "I want a refund for ORD-1002"
```

## Run the service

```bash
cd start        # or finished
REFUND_TODAY=2026-10-05 FAKE_LLM=1 uvicorn main:app --port 8001 --reload
# Windows PowerShell:  $env:REFUND_TODAY="2026-10-05"; $env:FAKE_LLM="1"; uvicorn main:app --port 8001 --reload
```

Open http://127.0.0.1:8001/docs and try this story:

1. `POST /agent` with `{"message": "I want a refund for ORD-1001 because they are broken"}`
2. `GET /refunds?status=pending` shows refund 1 waiting
3. `POST /refunds/1/approve`. Then `GET /orders/ORD-1001` shows `refunded`
4. `POST /agent` with the same message again: it is refused, the order was already refunded

If you delete `agent.db` you start with a clean database.

To use the real model, set your key and leave out `FAKE_LLM`. The real model is not covered by the checks, so expect its choices to differ a little from the pretend one.

## Rules for workflows

1. **The model proposes, code decides, a person approves.** Anything that moves money or changes data goes through a workflow with a human step.
2. **Put the rules in code, not in the prompt.** A prompt is a request. `check_refund_rules` is a guarantee.
3. **Never give the model an approve tool.** The agent can ask. It has no way to say yes, however it is asked.
4. **Make a decision happen once.** `UPDATE ... WHERE status = 'pending'` means two approvals at the same moment cannot both win.
5. **Change related data together.** Approving a refund and marking the order refunded happen in one transaction: both, or neither.
6. **Let the database back you up.** The unique index refuses a second open refund even if two requests race.

## Not done yet (on purpose)

The approval endpoints have **no login**. Anyone who can reach the service can approve a refund. That is fine on your own laptop and wrong in production. Week 9 (Security) adds the login. The "pay the customer" step is also only a comment in `decide`: a real shop would call its payment provider there.

## Next: Week 8

Evals: how to measure whether the agent is any good.
