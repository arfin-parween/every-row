"""Describe one order (for pagewalk.py --describe)."""
import sqlite3
import sys

con = sqlite3.connect(sys.argv[2] if len(sys.argv) > 2 else "orders.db")
row = con.execute("SELECT customer, created_at FROM orders WHERE id = ?", (sys.argv[1],)).fetchone()
print("%s, created %s" % row if row else "deleted")
