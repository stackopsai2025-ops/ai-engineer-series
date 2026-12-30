# Week 11: See it, and cap it (monitoring and cost)

Part of the **AI Engineer** series. Last week we shipped the agent. Now it is running, and two questions come up that nothing in the code answers yet: *what is it doing?* and *what is it costing me?* This week we add logs a machine can read, a count of every token, a speed limit, and a daily spending cap for each customer.

Watch the video: `WEEK_11_VIDEO_LINK`

## The one idea

**Every request is a bill, and every bill needs a name on it.** A model call costs money in proportion to the tokens it reads and writes. If you do not count them, you find out at the end of the month. If you do not cap them, one customer (or one script) can decide the size of your bill.

```
request ──> rate limit ──> budget ──> run the agent ──> count tokens ──> log it
              too fast?     too much?     (model calls)     (even if it failed)
              429           429
```

## What you build

| Piece | What it does |
|---|---|
| `usage.py` | `cost_usd` (tokens to dollars), `tokens_of`, and a `Tally` that adds up every model call in one request |
| `agent.py` | every reply carries its `usage`. A failed request carries it too, because it still cost money |
| `limits.py` | `RateLimiter` (how fast) and `Budget` (how much per day) |
| `logs.py` | one JSON line per event, and the rule: never log what a customer typed, what the agent said, or a key |
| `main.py` | `/agent` checks both limits, counts the cost, writes the log lines. `/usage` shows staff the totals |

| Situation | Result |
|---|---|
| more than 20 requests a minute from one customer (`RATE_LIMIT_PER_MINUTE`) | `429` with a `Retry-After` header |
| a customer has spent today's budget (`DAILY_BUDGET_USD`, default 1.00) | `429` until tomorrow |
| a request fails after the model already ran | `502`, and the tokens still count toward the budget |

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r start/requirements-dev.txt
```

Use `python -m pip` and `python -m uvicorn` so the commands use your virtual environment. No API key is needed this week.

## Folders

- `start/` has TODOs 1 to 6. This is where you work. Everything from Weeks 1 to 10 is provided, including the Docker and CI files. As in Week 10, give `start/` its own Git repo (copy it to a new folder first), so CI can run.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It needs no key, no server, no Docker and no internet.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `usage.py` | `cost_usd` and `tokens_of` |
| 2 | `usage.py`, `agent.py` | the `Tally`, and using it in `run_agent` (also on the error paths) |
| 3 | `limits.py` | `RateLimiter.check`, a sliding window |
| 4 | `limits.py` | `Budget.allowed` and `Budget.record` |
| 5 | `logs.py` | `redact` and `build_log_line` |
| 6 | `main.py` | wire it all into `/agent`, and write `/usage` |

The untouched `start/` passes 204 of 246 checks. After each TODO you should see about 210, 218, 224, 229, 237 and 246. `finished/` passes all 246.

## Try it

```bash
cd start        # or finished
STAFF_API_KEY=pick-a-long-secret-value FAKE_LLM=1 RATE_LIMIT_PER_MINUTE=3 python -m uvicorn main:app --port 8001
```

On Windows PowerShell, set the variables first: `$env:STAFF_API_KEY="pick-a-long-secret-value"`.

```bash
# Four quick calls: the fourth is 429, with a Retry-After header
for i in 1 2 3 4; do
  curl -s -i -H "X-API-Key: demo-key-001" -H "Content-Type: application/json" \
       -d '{"message": "Where is ORD-1001?"}' localhost:8001/agent | grep -E "HTTP|retry-after"
done

# What has it used so far? (staff only)
curl -s -H "X-API-Key: pick-a-long-secret-value" localhost:8001/usage
```

Watch the terminal where uvicorn runs. Each request writes lines like this, with no message text in them:

```
{"time": "...", "event": "agent_call", "request_id": "12de9d5e84c2", "customer_id": "CUST-001", "steps": 2, "input_tokens": 714, "output_tokens": 22, "cost_usd": 0.000824, "tools": ["lookup_order"], "ms": 1}
```

The same `request_id` is in the `X-Request-ID` response header, so a customer who reports a problem can give you one id and you find every line about it. Try a daily budget too: `DAILY_BUDGET_USD=0.001`.

To run it in Docker: `docker compose up --build` (compose now passes `RATE_LIMIT_PER_MINUTE` and `DAILY_BUDGET_USD` through).

## Where the money goes

Look at the numbers above: 714 input tokens and 22 output tokens for a one-line question. That is the shape of every agent. Each trip to the model sends the system prompt, the tool descriptions and the whole conversation again, so **input tokens dominate, and every extra step repeats them**. The pretend model estimates tokens at about 4 characters each, so the exact numbers are not real, but the shape is. The ways to lower the bill are: a shorter prompt, fewer steps, a cheaper model for easy questions, and caching the repeated part of the prompt. We measure first. That is what this week is for.

## What this does, and does not, give you

1. **A name on every bill.** Each call is logged with its customer, tokens and cost, and `/usage` adds them up.
2. **A speed limit and a spending cap.** Both are per customer, and a blocked call never reaches the model, so it costs nothing.
3. **Failures are counted.** The model can run and then the request can still fail. The tokens are spent either way.
4. **Safe logs.** Logs are copied to other systems and read by more people than the database. The message, the answer, the refund reason and every key are replaced with `[hidden]`.
5. **A request id** that ties a response to its log lines.

## Not built yet (on purpose)

- **The prices are examples.** `usage.py` ships placeholder prices (1.00 and 5.00 dollars per million tokens). Look up the real price of your model and set `PRICE_INPUT_PER_MTOK` and `PRICE_OUTPUT_PER_MTOK`.
- **State is in memory.** The counters live inside the running process. A restart resets every limit (a free reset for anyone who can crash the service), and two copies each keep their own count, so the real limit is doubled. A real deployment keeps them in a shared store (Redis, DynamoDB) or enforces them at an API gateway.
- **The cap is checked before the call.** A customer at 0.99 of a 1.00 budget can still make one more call, and that call can cost more than the one cent left.
- **Only `/agent` is limited and counted.** `/ask` and `/extract` also call the model and are not. Add the same guard to them as a good exercise.
- **Logs only go to the console.** In a container, what you print is collected by the platform (on AWS, usually into CloudWatch Logs; I have not checked how Express Mode sets this up for you). Searching, dashboards, alerts ("cost today is above X") and tracing are the next step, and we do not build them here.
- **Real token numbers.** Real responses carry `usage.input_tokens` and `usage.output_tokens`, and `check.py` tests that your code reads that exact type. I have not run it against the live API.

## Next: Week 12

The portfolio. Put the whole project together, tell its story, and show it to the people who might hire you or use it.
