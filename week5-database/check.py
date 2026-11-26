"""Check your Week 5 solution. No API key, no server and no internet needed.

    python check.py start       (checks the code in start/)
    python check.py finished    (checks the finished version)

Every check uses its own fresh, temporary database file, so your agent.db is
never touched.
"""

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

args = [a for a in sys.argv[1:] if not a.startswith("--")]
folder = Path(args[0]) if args else Path("start")
root = Path(__file__).resolve().parent

if not (folder / "main.py").exists():
    print(f"Can't find {folder}/main.py. Run this from the repo root: python check.py start")
    sys.exit(2)

sys.path.insert(0, str(folder.resolve()))
os.environ.pop("FAKE_LLM", None)
os.environ["POLICY_PATH"] = str(root / "policy.md")
TMP = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(TMP.name) / "import.db")

import httpx  # noqa: E402

import db  # noqa: E402
import llm  # noqa: E402
import main  # noqa: E402
from answer import Answer  # noqa: E402
from extract import CustomerRequest  # noqa: E402

results = []
counter = [0]


def check(name, test):
    try:
        passed, detail = test()
    except Exception as error:  # a crash in your code is a failed check, not a crash of the checker
        passed, detail = False, f"{type(error).__name__}: {error}"
    results.append(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    if not passed and detail:
        print(f"       got: {detail!r}")


# ---------- helpers ----------


def fresh():
    """Point the code at a brand new empty database file. Returns its path."""
    counter[0] += 1
    path = Path(TMP.name) / f"test{counter[0]}.db"
    db.DB_PATH = path
    return path


def table_names(path):
    raw = sqlite3.connect(path)
    names = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    raw.close()
    return names


def scripted(*replies):
    calls = []

    async def ask(system, user):
        calls.append(user)
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply

    ask.calls = calls
    return ask


def call(method, path, json=None, ask=None):
    async def go():
        main.app.dependency_overrides.clear()
        if ask is not None:
            main.app.dependency_overrides[main.get_ask] = lambda: ask
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, json=json)

    try:
        return asyncio.run(go())
    finally:
        main.app.dependency_overrides.clear()


RETURN = '{"intent": "return", "order_id": "ORD-1001", "product": "headphones", "reason": "too small"}'
UNKNOWN_ORDER = '{"intent": "order_status", "order_id": "ORD-9999", "product": null, "reason": null}'
NO_ORDER = '{"intent": "other", "order_id": null, "product": null, "reason": null}'
GOOD_ANSWER = '{"answer": "You can return most items within 30 days of delivery.", "sources": ["policy-1"]}'

# ---------- 1. the database and the schema ----------


def t_connect_tables():
    path = fresh()
    conn = db.connect()
    conn.close()
    names = table_names(path)
    return {"orders", "requests", "answers"} <= names, names


def t_connect_seed():
    fresh()
    conn = db.connect()
    conn.close()
    conn = db.connect()  # a second time must not add the orders again
    (count,) = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
    conn.close()
    return count == 4, count


def t_connect_rows():
    fresh()
    conn = db.connect()
    row = conn.execute("SELECT * FROM orders WHERE order_id = 'ORD-1001'").fetchone()
    conn.close()
    return row["product"] == "Wireless Headphones", None


def t_columns():
    path = fresh()
    db.connect().close()
    raw = sqlite3.connect(path)
    cols = {}
    for table in ("requests", "answers"):
        cols[table] = [r[1] for r in raw.execute(f"PRAGMA table_info({table})")]
    raw.close()
    ok = (
        cols["requests"] == ["id", "created_at", "message", "intent", "order_id", "product", "reason"]
        and cols["answers"] == ["id", "created_at", "question", "answer", "sources", "found"]
    )
    return ok, cols


check("connect() creates the orders, requests and answers tables", t_connect_tables)
check("connect() adds the sample orders once, not every time", t_connect_seed)
check("connect() rows can be read by column name", t_connect_rows)
check("requests and answers have the right columns, in order", t_columns)

# ---------- 2. reading orders ----------


def t_get_order():
    fresh()
    conn = db.connect()
    order = db.get_order(conn, "ORD-1002")
    conn.close()
    ok = isinstance(order, dict) and order["product"] == "Mechanical Keyboard" and order["price"] == 89.5
    return ok, order


def t_get_order_missing():
    fresh()
    conn = db.connect()
    got = db.get_order(conn, "ORD-9999")
    conn.close()
    return got is None, got


def t_list_all():
    fresh()
    conn = db.connect()
    orders = db.list_orders(conn)
    conn.close()
    ids = [o["order_id"] for o in orders]
    return ids == ["ORD-1001", "ORD-1002", "ORD-1003", "ORD-6000"], ids


def t_list_status():
    fresh()
    conn = db.connect()
    shipped = db.list_orders(conn, "shipped")
    nothing = db.list_orders(conn, "cancelled")
    conn.close()
    ok = [o["order_id"] for o in shipped] == ["ORD-1003"] and nothing == []
    return ok, (shipped, nothing)


def t_injection():
    fresh()
    conn = db.connect()
    trick = "x' OR '1'='1"
    one = db.get_order(conn, trick)
    many = db.list_orders(conn, trick)
    still_there = len(db.list_orders(conn))
    conn.close()
    return one is None and many == [] and still_there == 4, (one, many)


check("get_order returns one order as a dict", t_get_order)
check("get_order returns None for an unknown order", t_get_order_missing)
check("list_orders returns every order, sorted by id", t_list_all)
check("list_orders filters by status", t_list_status)
check("SQL tricks like  x' OR '1'='1  find nothing (you used ? placeholders)", t_injection)

# ---------- 3. saving ----------


def t_save_request():
    path = fresh()
    conn = db.connect()
    req = CustomerRequest(intent="return", order_id="ORD-1001", product="headphones", reason="too small")
    first = db.save_request(conn, "Return my headphones", req)
    second = db.save_request(conn, "Where is ORD-1003?", CustomerRequest(intent="order_status", order_id="ORD-1003"))
    conn.close()

    raw = sqlite3.connect(path)  # a different connection: only committed data is visible
    raw.row_factory = sqlite3.Row
    rows = raw.execute("SELECT * FROM requests ORDER BY id").fetchall()
    raw.close()

    ok = (
        (first, second) == (1, 2)
        and rows[0]["message"] == "Return my headphones"
        and rows[0]["intent"] == "return"
        and rows[0]["reason"] == "too small"
        and rows[0]["created_at"]
        and rows[1]["product"] is None
    )
    return ok, (first, second, [dict(r) for r in rows])


def t_save_answer():
    path = fresh()
    conn = db.connect()
    new_id = db.save_answer(conn, "How many days?", Answer(answer="30 days.", sources=["policy-1"], found=True))
    conn.close()

    raw = sqlite3.connect(path)
    raw.row_factory = sqlite3.Row
    row = raw.execute("SELECT * FROM answers").fetchone()
    raw.close()

    ok = (
        new_id == 1
        and row["question"] == "How many days?"
        and json.loads(row["sources"]) == ["policy-1"]
        and row["found"] == 1
    )
    return ok, dict(row)


def t_save_odd_text():
    path = fresh()
    conn = db.connect()
    nasty = "Robert'); DROP TABLE requests;-- \"quotes\" and 'apostrophes'"
    db.save_request(conn, nasty, CustomerRequest(intent="other"))
    conn.close()
    conn = db.connect()
    row = conn.execute("SELECT message FROM requests").fetchone()
    conn.close()
    return row["message"] == nasty, row["message"]


check("save_request stores the row, commits it, and returns its id", t_save_request)
check("save_answer stores sources as JSON and found as 1 or 0", t_save_answer)
check("Awkward text (quotes, SQL) is stored safely as plain text", t_save_odd_text)

# ---------- 4. history ----------


def t_history():
    fresh()
    conn = db.connect()
    for i in range(1, 4):
        db.save_request(conn, f"message {i}", CustomerRequest(intent="other"))
    db.save_answer(conn, "q1", Answer(answer="a1", sources=["policy-2", "policy-3"], found=True))
    db.save_answer(conn, "q2", Answer(answer="none", sources=[], found=False))
    history = db.recent_history(conn)
    limited = db.recent_history(conn, limit=2)
    conn.close()

    ok = (
        [r["message"] for r in history["requests"]] == ["message 3", "message 2", "message 1"]
        and history["answers"][0]["question"] == "q2"
        and history["answers"][0]["found"] is False
        and history["answers"][1]["sources"] == ["policy-2", "policy-3"]
        and history["answers"][1]["found"] is True
        and len(limited["requests"]) == 2
        and limited["requests"][0]["message"] == "message 3"
    )
    return ok, history


def t_history_empty():
    fresh()
    conn = db.connect()
    got = db.recent_history(conn)
    conn.close()
    return got == {"requests": [], "answers": []}, got


check("recent_history returns the newest rows first, and respects the limit", t_history)
check("recent_history on an empty database returns empty lists", t_history_empty)

# ---------- 5. the endpoints ----------


def t_get_order_endpoint():
    fresh()
    r = call("GET", "/orders/ORD-1001")
    body = r.json() if r.status_code == 200 else {}
    return r.status_code == 200 and body.get("product") == "Wireless Headphones", (r.status_code, r.text)


def t_get_order_404():
    fresh()
    r = call("GET", "/orders/ORD-9999")
    return r.status_code == 404 and "not found" in r.text, (r.status_code, r.text)


def t_list_endpoint():
    fresh()
    everything = call("GET", "/orders")
    shipped = call("GET", "/orders?status=shipped")
    ok = (
        everything.status_code == 200
        and len(everything.json()) == 4
        and [o["order_id"] for o in shipped.json()] == ["ORD-1003"]
    )
    return ok, (everything.status_code, shipped.text)


def t_extract_saves():
    fresh()
    r = call("POST", "/extract", {"message": "Return my headphones ORD-1001"}, ask=scripted(RETURN))
    hist = call("GET", "/history").json()
    ok = (
        r.status_code == 200
        and len(hist["requests"]) == 1
        and hist["requests"][0]["message"] == "Return my headphones ORD-1001"
        and hist["requests"][0]["intent"] == "return"
    )
    return ok, (r.status_code, hist)


def t_extract_fail_not_saved():
    fresh()
    ask = scripted(llm.LLMError("The model took too long to respond. Try again."))
    r = call("POST", "/extract", {"message": "hello"}, ask=ask)
    hist = call("GET", "/history").json()
    return r.status_code == 502 and hist["requests"] == [], (r.status_code, hist)


def t_handle_db():
    fresh()
    r = call("POST", "/handle", {"message": "Return ORD-1001"}, ask=scripted(RETURN))
    body = r.json() if r.status_code == 200 else {}
    hist = call("GET", "/history").json()
    ok = (
        r.status_code == 200
        and body["order"]["product"] == "Wireless Headphones"
        and len(hist["requests"]) == 1
    )
    return ok, (r.status_code, r.text, hist)


def t_handle_unknown():
    fresh()
    r = call("POST", "/handle", {"message": "Where is ORD-9999?"}, ask=scripted(UNKNOWN_ORDER))
    hist = call("GET", "/history").json()
    ok = r.status_code == 404 and "not found" in r.text and len(hist["requests"]) == 1
    return ok, (r.status_code, r.text, hist)


def t_handle_no_order():
    fresh()
    r = call("POST", "/handle", {"message": "Hi there"}, ask=scripted(NO_ORDER))
    body = r.json() if r.status_code == 200 else {}
    return r.status_code == 200 and body.get("order") is None and bool(body.get("note")), (r.status_code, r.text)


def t_ask_saves():
    fresh()
    r = call("POST", "/ask", {"question": "How many days do I have to return an item?"}, ask=scripted(GOOD_ANSWER))
    hist = call("GET", "/history").json()
    ok = (
        r.status_code == 200
        and len(hist["answers"]) == 1
        and hist["answers"][0]["sources"] == ["policy-1"]
        and hist["answers"][0]["found"] is True
    )
    return ok, (r.status_code, hist)


def t_history_limit():
    fresh()
    for i in range(3):
        call("POST", "/extract", {"message": f"message {i}"}, ask=scripted(NO_ORDER))
    two = call("GET", "/history?limit=2").json()
    zero = call("GET", "/history?limit=0")
    big = call("GET", "/history?limit=51")
    ok = len(two["requests"]) == 2 and zero.status_code == 422 and big.status_code == 422
    return ok, (len(two["requests"]), zero.status_code, big.status_code)


def t_persists():
    path = fresh()
    call("POST", "/extract", {"message": "remember me"}, ask=scripted(NO_ORDER))
    raw = sqlite3.connect(path)
    (count,) = raw.execute("SELECT COUNT(*) FROM requests").fetchone()
    raw.close()
    return count == 1, count


check("GET /orders/{id} returns an order from the database", t_get_order_endpoint)
check("GET /orders/{id} answers 404 for an unknown order", t_get_order_404)
check("GET /orders lists orders and filters with ?status=", t_list_endpoint)
check("POST /extract saves the request", t_extract_saves)
check("A failed /extract saves nothing", t_extract_fail_not_saved)
check("POST /handle looks the order up in the database and saves the request", t_handle_db)
check("POST /handle answers 404 for an unknown order (and still saves the request)", t_handle_unknown)
check("POST /handle without an order number still works", t_handle_no_order)
check("POST /ask saves the answer with its sources", t_ask_saves)
check("GET /history respects limit, and rejects 0 and 51", t_history_limit)
check("Saved data is really in the database file", t_persists)

# ---------- done ----------

TMP.cleanup()
passed = sum(results)
print(f"\n{passed} of {len(results)} checks passed")
sys.exit(0 if passed == len(results) else 1)
