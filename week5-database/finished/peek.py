"""Provided: look inside the database, without any other tool.

    python peek.py            (counts, and the newest rows of each table)
"""

import sqlite3

from db import DB_PATH

if not DB_PATH.exists():
    print(f"No database yet at {DB_PATH}. Run the service once, or call db.connect().")
    raise SystemExit

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
print(f"Database: {DB_PATH}\n")

for table in ("orders", "requests", "answers"):
    (count,) = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()   # table names are ours, not user input
    print(f"{table}: {count} rows")
    for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT 3"):
        print("   ", dict(row))
    print()
