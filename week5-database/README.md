# Week 5: Databases, give the agent a memory

Part of the **AI Engineer** series. Until now, everything our agent did was forgotten the moment a request ended, and orders lived in a fake API. This week the agent gets a **database**: it stores orders, remembers every request it understood, and keeps every answer it gave.

Watch the video: `https://youtu.be/JbBnXQTfhKo?si=ZnSjmMYuMpnMRcX1`

## What you build

A SQLite database (one file, `agent.db`) with three tables, and new endpoints:

| Table | What it holds |
|---|---|
| `orders` | The orders (replaces the Week 1 mock API for lookups) |
| `requests` | Every customer message we understood: message, intent, order, product, reason |
| `answers` | Every policy question we answered: question, answer, sources, found |

| Endpoint | What it does |
|---|---|
| `GET /orders/{order_id}` | One order from the database (404 if missing) |
| `GET /orders?status=shipped` | List orders, optionally by status |
| `POST /extract`, `/handle` | As before, and now they **save the request** |
| `POST /ask` | As before, and now it **saves the answer** |
| `GET /history?limit=10` | The newest requests and answers |

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

SQLite comes with Python, so there is nothing new to install, and **no API key is needed**.

## Folders

- `policy.md` is the refund policy from Week 4.
- `start/` has TODOs 1 to 9. This is where you work.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It uses temporary databases, so your `agent.db` is never touched.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `db.py` | `SCHEMA`: the `requests` and `answers` tables |
| 2 | `db.py` | `connect()` |
| 3 | `db.py` | `get_order` |
| 4 | `db.py` | `list_orders` with an optional status filter |
| 5 | `db.py` | `save_request` and `save_answer` |
| 6 | `db.py` | `recent_history` |
| 7 | `main.py` | `GET /orders/{id}` and `GET /orders` |
| 8 | `main.py` | Save the request or answer in `/extract`, `/handle` and `/ask` |
| 9 | `main.py` | `GET /history` |

Look inside the database any time:

```bash
cd start
python peek.py
```

## Run the service

```bash
cd start        # or finished
FAKE_LLM=1 uvicorn main:app --port 8001 --reload
# Windows PowerShell:  $env:FAKE_LLM="1"; uvicorn main:app --port 8001 --reload
```

Open http://127.0.0.1:8001/docs. Send a few messages to `/handle` and `/ask`, then call `GET /history`. Stop the service, start it again, and call `/history` again: the data is still there. The mock order API from Week 1 is no longer needed.

To reset everything, stop the service and delete `agent.db`.

## Two rules worth remembering

1. **Never build SQL with an f-string.** Always use `?` placeholders and pass the values separately. Otherwise a customer can type SQL into a message. The checks try a classic trick (`x' OR '1'='1`) on your code.
2. **Database code is blocking.** In an async service, run it with `asyncio.to_thread` (provided as `in_db` in `main.py`), or it freezes every other request, just like `time.sleep` in Week 3.

## Next: Week 6

Tool calling: instead of us deciding which function to run, the model decides which tool to use.
