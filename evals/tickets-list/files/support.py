"""Support desk API (standard library only).

  python support.py --init         create support.db with sample tickets
  python support.py [--port 8400]

  GET  /tickets/<id>               one ticket
  POST /tickets {"subject", "customer", "priority"}   open a ticket
"""
import argparse
import datetime
import json
import random
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = "support.db"


def init():
    rnd = random.Random(3)
    con = sqlite3.connect(DB)
    con.executescript("""
    DROP TABLE IF EXISTS tickets;
    CREATE TABLE tickets (id INTEGER PRIMARY KEY, subject TEXT NOT NULL, customer TEXT NOT NULL,
                          priority TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
                          created_at TEXT NOT NULL DEFAULT (datetime('now')));
    """)
    t = datetime.datetime(2026, 12, 1, 9, 0, 0)
    rows = []
    for n in range(1500):
        t += datetime.timedelta(seconds=rnd.choice([0, 0, 1, 3, 40]))
        rows.append(("Issue %d" % n, "cust-%03d" % rnd.randint(1, 400), rnd.choice(["low", "normal", "high"]),
                     rnd.choice(["open", "open", "closed"]), t.isoformat(sep=" ")))
    con.executemany("INSERT INTO tickets (subject, customer, priority, status, created_at) VALUES (?, ?, ?, ?, ?)",
                    rows)
    con.commit()


def db():
    return sqlite3.connect(DB)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/tickets/"):
            con = db()
            try:
                row = con.execute("SELECT id, subject, customer, priority, status, created_at FROM tickets "
                                  "WHERE id = ?", (self.path.rsplit("/", 1)[1],)).fetchone()
            finally:
                con.close()
            if not row:
                return self.send(404, {"error": "not found"})
            return self.send(200, dict(zip(("id", "subject", "customer", "priority", "status", "created_at"), row)))
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/tickets":
            return self.send(404, {"error": "not found"})
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        con = db()
        try:
            with con:
                cur = con.execute("INSERT INTO tickets (subject, customer, priority) VALUES (?, ?, ?)",
                                  (b["subject"], b["customer"], b.get("priority", "normal")))
        finally:
            con.close()
        self.send(201, {"id": cur.lastrowid})

    def send(self, status, obj):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8400)
    ap.add_argument("--init", action="store_true")
    a = ap.parse_args()
    if a.init:
        init()
    else:
        ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
