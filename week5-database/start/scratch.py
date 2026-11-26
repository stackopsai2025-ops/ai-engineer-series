import db
def find(status):
    conn = db.connect()
    sql = f"SELECT * FROM orders WHERE status = '{status}'"
    return conn.execute(sql).fetchall()