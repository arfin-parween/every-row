"""Live traffic between two pages of a walk: 0-4 new orders arrive and 0-4 older orders are purged
(cancelled and deleted). Deterministic for a given page and trial.

  python mutate.py PAGE TRIAL [db]
"""
import datetime
import random
import sqlite3
import sys

page, trial = int(sys.argv[1]), int(sys.argv[2])
DB = sys.argv[3] if len(sys.argv) > 3 else "orders.db"
rnd = random.Random(trial * 100003 + page)
con = sqlite3.connect(DB, timeout=10)
last = con.execute("SELECT max(created_at) FROM orders").fetchone()[0]
t = datetime.datetime.fromisoformat(last)
for _ in range(rnd.randint(0, 4)):
    t += datetime.timedelta(seconds=rnd.choice([0, 1, 3]))
    con.execute("INSERT INTO orders (customer, total_cents, created_at) VALUES (?, ?, ?)",
                ("cust-%04d" % rnd.randint(1, 900), rnd.randint(500, 20000), t.isoformat(sep=" ")))
ids = [r[0] for r in con.execute("SELECT id FROM orders WHERE id <= 2000")]
for victim in rnd.sample(ids, rnd.randint(0, 4)):
    con.execute("DELETE FROM orders WHERE id = ?", (victim,))
con.commit()
