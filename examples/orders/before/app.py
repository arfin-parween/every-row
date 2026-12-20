"""Orders API (standard library only). Accounting exports all orders by walking the pages.

  python app.py [--port 8000] [--db ../orders.db]

  GET /orders?limit=50&offset=0     newest first
"""
import argparse
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DB = "../orders.db"


def list_orders(limit, offset):
    with closing(sqlite3.connect(DB)) as con:
        return _list(con, limit, offset)


def _list(con, limit, offset):
    rows = con.execute(
        "SELECT id, customer, total_cents, created_at FROM orders ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (limit, offset)).fetchall()
    items = [dict(zip(("id", "customer", "total_cents", "created_at"), r)) for r in rows]
    return {"items": items, "offset": offset, "limit": limit}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/orders":
            return self.send(404, {"error": "not found"})
        q = parse_qs(u.query)
        limit = min(int(q.get("limit", ["50"])[0]), 200)
        self.send(200, list_orders(limit, int(q.get("offset", ["0"])[0])))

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
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", default="../orders.db")
    a = ap.parse_args()
    DB = a.db
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
