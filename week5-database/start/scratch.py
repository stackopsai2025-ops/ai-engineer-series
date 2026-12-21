# demo_injection.py
import db

def find(status):
    conn = db.connect()
    return conn.execute(
        "SELECT * FROM orders WHERE \
        status = ?", (status,)
    ).fetchall()

print(len(find("x' OR '1'='1")))  


