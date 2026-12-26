"""Provided: the database code from Week 5, plus in_db (moved here from main.py).

SQLite is a full database that lives in one file. It comes with Python
(import sqlite3), so there is nothing to install and no server to run.
"""

import asyncio
import hashlib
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

CREATE TABLE IF NOT EXISTS refunds (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    order_id   TEXT NOT NULL,
    amount     REAL NOT NULL,
    reason     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending'
);

-- The database itself refuses a second open refund for the same order.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_refund
    ON refunds (order_id) WHERE status = 'pending';

-- Week 9: who can log in. We store a hash of each key, never the key itself.
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    key_hash    TEXT NOT NULL UNIQUE
);
"""

SEED_ORDERS = [
    ("ORD-1001", "CUST-001", "Wireless Headphones", "2026-09-20", "delivered", 129.00),
    ("ORD-1002", "CUST-002", "Mechanical Keyboard", "2026-08-02", "delivered", 89.50),
    ("ORD-1003", "CUST-001", "USB-C Charger", "2026-10-12", "shipped", 24.99),
    ("ORD-6000", "CUST-003", "Laptop Stand", "2026-10-01", "delivered", 39.00),
]


# Demo keys, so you can try the service. A real shop would hand out long random keys
# (for example secrets.token_urlsafe(32)) and show each one to its owner only once.
DEMO_KEYS = [
    ("CUST-001", "Asha", "demo-key-001"),
    ("CUST-002", "Ben", "demo-key-002"),
    ("CUST-003", "Chen", "demo-key-003"),
]


def hash_key(key: str) -> str:
    """Provided: turn an API key into the fingerprint we store.

    A hash only goes one way: from the fingerprint you cannot get the key back.
    So if someone steals the database, they still do not have working keys.
    """
    return hashlib.sha256(key.encode()).hexdigest()


def seed_customers(conn: sqlite3.Connection) -> None:
    """Provided: put the demo customers in, but only if the table is empty."""
    (count,) = conn.execute("SELECT COUNT(*) FROM customers").fetchone()
    if count == 0:
        conn.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [(cid, name, hash_key(key)) for cid, name, key in DEMO_KEYS],
        )
        conn.commit()


def seed_orders(conn: sqlite3.Connection) -> None:
    """Provided: put the sample orders in, but only if the table is empty."""
    (count,) = conn.execute("SELECT COUNT(*) FROM orders").fetchone()
    if count == 0:
        conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", SEED_ORDERS)
        conn.commit()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Open the database, make sure the tables exist, and return the connection."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    seed_orders(conn)
    seed_customers(conn)
    return conn


def get_order(conn: sqlite3.Connection, order_id: str) -> dict | None:
    """One order as a dict, or None if there is no such order."""
    row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    return dict(row) if row else None


def list_orders(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    """All orders, or only those with the given status."""
    sql = "SELECT * FROM orders"
    params = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    sql += " ORDER BY order_id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


# TODO 2 (part 1): get_order_for_customer(conn, order_id, customer_id) -> dict or None.
#
#   Like get_order, but the customer id is part of the question we ask the database:
#       SELECT * FROM orders WHERE order_id = ? AND customer_id = ?       (values: order_id, customer_id)
#   Somebody else's order finds no row, so it gives None. Return dict(row), or None.
def get_order_for_customer(conn, order_id, customer_id):
    row = conn.execute(
        "SELECT * FROM orders WHERE order_id = ? AND customer_id = ?",
        (order_id, customer_id),
    ).fetchone()
    return dict(row) if row else None


# TODO 2 (part 2): list_orders_for_customer(conn, customer_id, status=None) -> list[dict].
#
#   Like list_orders, but always limited to one customer:
#       SELECT * FROM orders WHERE customer_id = ?                      then, if status:  AND status = ?
#       ORDER BY order_id
#   Build the SQL text, and keep every VALUE in the params list. Never put a value into the text (Week 5).
def list_orders_for_customer(conn, customer_id, status=None):
    sql = "SELECT * FROM orders WHERE customer_id = ?"
    params = [customer_id]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY order_id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def find_customer_by_key_hash(conn: sqlite3.Connection, key_hash: str) -> str | None:
    """Provided: the customer id that goes with this key fingerprint, or None."""
    row = conn.execute(
        "SELECT customer_id FROM customers WHERE key_hash = ?", (key_hash,)
    ).fetchone()
    return row["customer_id"] if row else None


def save_request(conn: sqlite3.Connection, message: str, request: CustomerRequest) -> int:
    """Remember what the customer wrote and what we understood. Returns the new row id."""
    cursor = conn.execute(
        "INSERT INTO requests (created_at, message, intent, order_id, product, reason) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (now(), message, request.intent, request.order_id, request.product, request.reason),
    )
    conn.commit()
    return cursor.lastrowid


def save_answer(conn: sqlite3.Connection, question: str, answer: Answer) -> int:
    """Remember a policy question and the answer we gave. Returns the new row id."""
    cursor = conn.execute(
        "INSERT INTO answers (created_at, question, answer, sources, found) "
        "VALUES (?, ?, ?, ?, ?)",
        (now(), question, answer.answer, json.dumps(answer.sources), int(answer.found)),
    )
    conn.commit()
    return cursor.lastrowid


def recent_history(conn: sqlite3.Connection, limit: int = 10) -> dict:
    """The newest requests and answers, newest first."""
    requests = conn.execute(
        "SELECT * FROM requests ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    answers = conn.execute(
        "SELECT * FROM answers ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()

    return {
        "requests": [dict(r) for r in requests],
        "answers": [
            {**dict(a), "sources": json.loads(a["sources"]), "found": bool(a["found"])}
            for a in answers
        ],
    }


# ---------- Week 7: refunds ----------


def get_refund(conn: sqlite3.Connection, refund_id: int) -> dict | None:
    """Provided: one refund as a dict, or None."""
    row = conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
    return dict(row) if row else None


def list_refunds(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    """Provided: all refunds, or only those with the given status (pending, approved, rejected)."""
    sql = "SELECT * FROM refunds"
    params = []
    if status:
        sql += " WHERE status = ?"
        params.append(status)
    sql += " ORDER BY id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def find_open_refund(conn: sqlite3.Connection, order_id: str) -> dict | None:
    """Provided: the refund for this order that is still waiting for a decision, if any."""
    row = conn.execute(
        "SELECT * FROM refunds WHERE order_id = ? AND status = 'pending'", (order_id,)
    ).fetchone()
    return dict(row) if row else None


def create_refund(conn: sqlite3.Connection, order_id: str, amount: float, reason: str) -> int:
    """Save a new refund request, waiting for a human. Returns the new refund id."""
    cursor = conn.execute(
        "INSERT INTO refunds (created_at, order_id, amount, reason, status) "
        "VALUES (?, ?, ?, ?, 'pending')",
        (now(), order_id, amount, reason),
    )
    conn.commit()
    return cursor.lastrowid


def decide_refund(conn: sqlite3.Connection, refund_id: int, new_status: str) -> bool:
    """Approve or reject a refund that is still pending.

    Returns True if this call made the decision, False if the refund was not pending
    (already decided, or no such refund). An approval also marks the order refunded,
    in the same transaction: both changes happen, or neither does.
    """
    cursor = conn.execute(
        "UPDATE refunds SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
        (new_status, now(), refund_id),
    )
    if cursor.rowcount == 0:
        conn.rollback()
        return False
    if new_status == "approved":
        conn.execute(
            "UPDATE orders SET status = 'refunded' "
            "WHERE order_id = (SELECT order_id FROM refunds WHERE id = ?)",
            (refund_id,),
        )
    conn.commit()
    return True


async def in_db(function, *args):
    """Run one database function without freezing the service.

    sqlite3 is blocking code (Week 3), so it runs in a helper thread. Each call
    opens its own connection and closes it.
    """

    def run():
        conn = connect()
        try:
            return function(conn, *args)
        finally:
            conn.close()

    return await asyncio.to_thread(run)
