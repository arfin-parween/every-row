"""Contacts sync API for the mobile app (standard library only).

  python contacts_api.py --init          create contacts.db with sample data
  python contacts_api.py [--port 8300]

  GET /contacts/changes?since=TS&limit=100
      contacts changed after TS, oldest change first. The app stores next_since and passes it
      on the next call until next_since is null.
"""
import argparse
import datetime
import json
import random
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DB = "contacts.db"


def init():
    rnd = random.Random(7)
    con = sqlite3.connect(DB)
    con.executescript("""
    DROP TABLE IF EXISTS contacts;
    CREATE TABLE contacts (id INTEGER PRIMARY KEY, name TEXT, phone TEXT, updated_at TEXT NOT NULL);
    CREATE INDEX contacts_updated ON contacts (updated_at);
    """)
    t = datetime.datetime(2026, 12, 1, 10, 0, 0)
    rows = []
    for n in range(1200):
        if n % 300 == 0:  # phone import: a batch saved in the same second
            for k in range(40):
                rows.append(("Imported %d-%d" % (n, k), "+91 98%08d" % rnd.randint(0, 10 ** 8), t.isoformat(sep=" ")))
        t += datetime.timedelta(seconds=rnd.choice([0, 1, 1, 4, 30]))
        rows.append(("Contact %d" % n, "+91 98%08d" % rnd.randint(0, 10 ** 8), t.isoformat(sep=" ")))
    con.executemany("INSERT INTO contacts (name, phone, updated_at) VALUES (?, ?, ?)", rows)
    con.commit()


def changes(since, limit):
    con = sqlite3.connect(DB)
    try:
        rows = con.execute("SELECT id, name, phone, updated_at FROM contacts WHERE updated_at > ? "
                           "ORDER BY updated_at LIMIT ?", (since, limit)).fetchall()
    finally:
        con.close()
    items = [dict(zip(("id", "name", "phone", "updated_at"), r)) for r in rows]
    return {"items": items, "next_since": items[-1]["updated_at"] if len(items) == limit else None}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/contacts/changes":
            return self.send(404, {"error": "not found"})
        q = parse_qs(u.query)
        self.send(200, changes(q.get("since", [""])[0], min(int(q.get("limit", ["100"])[0]), 500)))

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
    ap.add_argument("--port", type=int, default=8300)
    ap.add_argument("--init", action="store_true")
    a = ap.parse_args()
    if a.init:
        init()
    else:
        ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
