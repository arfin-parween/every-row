"""Reset orders.db: 2,000 orders. 250 of them came from a bulk import and share one timestamp,
and some normal orders land in the same second, as real orders do.

  python seed.py [db]
"""
import datetime
import random
import sqlite3
import sys

DB = sys.argv[1] if len(sys.argv) > 1 else "orders.db"
rnd = random.Random(42)
con = sqlite3.connect(DB)
con.executescript("""
DROP TABLE IF EXISTS orders;
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT NOT NULL, total_cents INTEGER NOT NULL,
                     created_at TEXT NOT NULL);
CREATE INDEX orders_created ON orders (created_at, id);
""")
t = datetime.datetime(2026, 11, 1, 8, 0, 0)
rows = []
for n in range(1750):
    if n == 600:  # the import from the old shop system: 250 orders, one timestamp
        stamp = datetime.datetime(2026, 11, 3, 9, 0, 0)
        for k in range(250):
            rows.append(("import-%03d" % k, rnd.randint(500, 20000), stamp.isoformat(sep=" ")))
        t = stamp + datetime.timedelta(seconds=30)
    t += datetime.timedelta(seconds=rnd.choice([0, 0, 1, 2, 5, 20, 60, 120]))
    rows.append(("cust-%04d" % rnd.randint(1, 900), rnd.randint(500, 20000), t.isoformat(sep=" ")))
con.executemany("INSERT INTO orders (customer, total_cents, created_at) VALUES (?, ?, ?)", rows)
con.commit()
