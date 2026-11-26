"""Week 5: the agent's memory, in a SQLite database.

SQLite is a full database that lives in one file. It comes with Python
(import sqlite3), so there is nothing to install and no server to run.
"""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from answer import Answer
from extract import CustomerRequest

DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).resolve().parent.parent / "agent.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id      TEXT PRIMARY KEY,
    customer_id   TEXT NOT NULL,
    product       TEXT NOT NULL,
    purchase_date TEXT NOT NULL,
    status        TEXT NOT NULL,
    price         REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    message    TEXT NOT NULL,
    intent     TEXT NOT NULL,
    order_id   TEXT,
    product    TEXT,
    reason     TEXT
);
CREATE TABLE IF NOT EXISTS answers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    question   TEXT NOT NULL,
    answer     TEXT NOT NULL,
    sources    TEXT NOT NULL,
    found      INTEGER NOT NULL
);
"""

SEED_ORDERS = [
    ("ORD-1001", "CUST-001", "Wireless Headphones", "2026-09-20", "delivered", 129.00),
    ("ORD-1002", "CUST-002", "Mechanical Keyboard", "2026-08-02", "delivered", 89.50),
    ("ORD-1003", "CUST-001", "USB-C Charger", "2026-10-12", "shipped", 24.99),
    ("ORD-6000", "CUST-003", "Laptop Stand", "2026-10-01", "delivered", 39.00),
]


def seed_orders(conn: sqlite3.Connection) -> None:
    """Provided: put the sample orders in, but only if the table is empty."""
    (count,) = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
    if count == 0:
        conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", SEED_ORDERS)
        conn.commit()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# TODO 2: write connect() -> sqlite3.Connection.
#   conn = sqlite3.connect(DB_PATH)
#   conn.row_factory = sqlite3.Row      (rows can then be read by column name)
#   conn.executescript(SCHEMA)          (creates the tables if they are missing)
#   seed_orders(conn)                   (provided above)
#   return conn
def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    seed_orders(conn)
    return conn


# TODO 3: write get_order(conn, order_id) -> dict | None.
#   row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
#   return dict(row) if there is a row, otherwise None.
# Use the ? placeholder. NEVER put order_id into the SQL text with an f-string.
def get_order(conn: sqlite3.Connection, order_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    return dict(row) if row else None


# TODO 4: write list_orders(conn, status=None) -> list[dict].
#   Start with sql = "SELECT * FROM orders" and params = [].
#   If status was given: add " WHERE status = ?" to sql, and append status to params.
#   Always finish with " ORDER BY order_id".
#   Run it with conn.execute(sql, params).fetchall() and return a list of dicts.
def list_orders(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    sql = "SELECT * FROM orders"
    params = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    sql += " ORDER BY order_id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


# TODO 5a: write save_request(conn, message, request) -> int.
#   INSERT INTO requests (created_at, message, intent, order_id, product, reason)
#   VALUES (?, ?, ?, ?, ?, ?)   with now(), message, and request.intent / order_id / product / reason.
#   Then conn.commit(), and return cursor.lastrowid (the new row's id).
def save_request(conn: sqlite3.Connection, message: str, request: CustomerRequest) -> int:
    cursor = conn.execute("INSERT INTO requests (created_at, message, intent, order_id, product, reason) "
        "VALUES (?, ?, ?, ?, ?, ?)", (now(), message,request.intent, request.order_id, request.product, request.reason),)
    conn.commit()
    return cursor.lastrowid


# TODO 5b: write save_answer(conn, question, answer) -> int.
#   INSERT INTO answers (created_at, question, answer, sources, found) VALUES (?, ?, ?, ?, ?)
#   sources is stored as text: json.dumps(answer.sources). found is stored as int(answer.found).
#   Commit, and return cursor.lastrowid.
def save_answer(conn: sqlite3.Connection, question: str, answer: Answer) -> int:
    cursor = conn.execute(
    "INSERT INTO answers (created_at, question, answer, sources, found) "
    "VALUES (?, ?, ?, ?, ?)",
    (now(), question, answer.answer, json.dumps(answer.sources), int(answer.found)),
    )
    conn.commit()
    return cursor.lastrowid

# TODO 6: write recent_history(conn, limit=10) -> dict.
#   Read the newest rows of each table:  SELECT * FROM requests ORDER BY id DESC LIMIT ?
#   and the same for answers.
#   Return {"requests": [dict, ...], "answers": [dict, ...]}
#   For answers, turn sources back into a list with json.loads(...) and found back into a bool.
def recent_history(conn: sqlite3.Connection, limit: int = 10) -> dict:
    requests = conn.execute("SELECT * FROM requests ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()

    answers = conn.execute("SELECT * FROM answers ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()

    return {
        "requests": [dict(r) for r in requests],
        "answers": [
            {**dict(a), "sources": json.loads(a["sources"]), "found": bool(a["found"])} for a in answers
        ]
    }
