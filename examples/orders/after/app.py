"""Orders API (standard library only). Accounting exports all orders by walking the pages.

  python app.py [--port 8000] [--db ../orders.db]

  GET /orders?limit=50&cursor=      newest first; pass next_cursor to get the next page
"""
import argparse
import base64
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DB = "../orders.db"


def encode_cursor(created_at, order_id):
    return base64.urlsafe_b64encode(json.dumps([created_at, order_id]).encode()).decode()


def decode_cursor(cursor):
    created_at, order_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    return created_at, int(order_id)


def list_orders(limit, cursor):
    """Keyset pagination on (created_at, id): the sort key is unique, so no row is skipped at a page
    boundary, and rows added or deleted elsewhere don't shift the pages."""
    with closing(sqlite3.connect(DB)) as con:
        return _list(con, limit, cursor)


def _list(con, limit, cursor):
    if cursor:
        rows = con.execute(
            "SELECT id, customer, total_cents, created_at FROM orders WHERE (created_at, id) < (?, ?) "
            "ORDER BY created_at DESC, id DESC LIMIT ?", (*decode_cursor(cursor), limit)).fetchall()
    else:
        rows = con.execute(
            "SELECT id, customer, total_cents, created_at FROM orders ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,)).fetchall()
    items = [dict(zip(("id", "customer", "total_cents", "created_at"), r)) for r in rows]
    last = items[-1] if len(items) == limit else None
    return {"items": items, "next_cursor": encode_cursor(last["created_at"], last["id"]) if last else None}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/orders":
            return self.send(404, {"error": "not found"})
        q = parse_qs(u.query)
        limit = min(int(q.get("limit", ["50"])[0]), 200)
        try:
            if q.get("cursor", [""])[0]:
                decode_cursor(q["cursor"][0])
        except (ValueError, TypeError):
            return self.send(400, {"error": "bad cursor"})
        self.send(200, list_orders(limit, q.get("cursor", [""])[0]))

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
