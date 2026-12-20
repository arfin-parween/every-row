"""Print every order id currently in the database (for pagewalk.py --ids)."""
import json
import sqlite3
import sys

con = sqlite3.connect(sys.argv[1] if len(sys.argv) > 1 else "orders.db")
print(json.dumps([r[0] for r in con.execute("SELECT id FROM orders")]))
