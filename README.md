# every-row

**Day 17 of [30 Days of Claude Skills](https://github.com/arfin-parween/30-days-of-claude-skills)**

![Before and after: an export walking 41 pages of an orders API returned 2,001 rows for 2,000 orders, with 54 duplicates and 12 orders missing; the first cursor fix lost 255 orders even with no changes; keyset pagination returned every order exactly once in every walk](assets/before-after.png)

Accounting exports every order by walking the pages of `GET /orders?limit=50&offset=...`. The export has 2,001 rows for 2,000 orders. Looks right. It has **54 duplicates and 12 orders missing**.

`OFFSET` counts positions, and positions move. A new order arrives between page 2 and page 3, every row shifts down one, and the last row of page 2 comes back on page 3. An order is deleted and a row is never returned. Tests don't catch it, because tests don't change the data between pages. The obvious fix, "use a cursor: the last `created_at`", is worse. It loses every order that shares a timestamp with a page boundary, with no changes at all.

`every-row` makes Claude **walk every page while rows are inserted and deleted between pages**, and check that every row that existed for the whole walk came back exactly once. Then it fixes the pagination and walks again.

## The demo

An orders API ([`before/app.py`](examples/orders/before/app.py)), newest first, 2,000 orders. 250 of them came from a bulk import and share one timestamp, and normal orders often land in the same second. Between pages, [`mutate.py`](examples/orders/mutate.py) simulates the shop: 0 to 4 new orders, 0 to 4 old orders purged.

```
$ python ../../../scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&offset={offset}" \
    --serve "python app.py --port {port}" --setup "python ../seed.py ../orders.db" \
    --ids "python ../ids.py ../orders.db" --describe "python ../describe.py {id} ../orders.db" \
    --between "python ../mutate.py {page} {trial} ../orders.db" --trials 5

Without changes between pages: 41 pages, 2,000 rows returned for 2,000 rows in the data.
  every row exactly once. OK

With changes between pages (python ../mutate.py {page} {trial} ../orders.db), 5 walks:

  walk  pages  rows seen  stable rows  missing  twice
     1     41      2,001        1,919       12     54
     2     41      2,000        1,918       11     45
     3     40      1,999        1,926       16     52
     4     41      2,002        1,918       13     49
     5     40      1,987        1,919       24     45

Rows lost or repeated in 5 of 5 walks.
  missing: id 39 (cust-0225, created 2026-11-01 08:11:04)
  missing: id 40 (cust-0094, created 2026-11-01 08:13:04)
  twice:   id 1953 (cust-0537, created 2026-11-03 17:08:56), on pages 1 and 2

BROKEN: a client walking these pages gets an incomplete or repeated list.
```

With no traffic it's perfect, which is why it ships. "Stable rows" are the orders that existed before and after the walk. Each of those must come back exactly once.

### The first fix loses more

[`first-fix/`](examples/orders/first-fix/app.py) switches to a cursor, the way most tutorials show it. The cursor is the `created_at` of the last row, and the next page is `WHERE created_at < ?`:

```
Without changes between pages: 35 pages, 1,745 rows returned for 2,000 rows in the data.
  255 rows never returned, 0 returned more than once. The pagination itself loses rows.
  missing: id 46 (cust-0788, created 2026-11-01 08:15:14)
  missing: id 601 (import-000, created 2026-11-03 09:00:00)
```

When a page ends in the middle of rows that share a timestamp, `<` skips the rest of them. The 250 imported orders vanish in one page break, and same-second orders go one or two at a time. With traffic: about 235 missing per walk. A test with ten orders at distinct timestamps passes.

### The fix: keyset on a unique key

[`after/`](examples/orders/after/app.py) sorts by `created_at DESC, id DESC`, and the cursor carries both values of the last row (base64 JSON, a 400 if it's garbage):

```sql
SELECT ... FROM orders WHERE (created_at, id) < (?, ?)
ORDER BY created_at DESC, id DESC LIMIT 50
```

| | before (offset) | first fix (cursor = created_at) | after (keyset) |
|---|---|---|---|
| no changes between pages | OK | **255 of 2,000 never returned** | OK |
| with traffic, 5 walks | **11-24 missing, 45-54 twice** per walk | **~235 missing** per walk | every stable row exactly once, 5/5 |

Run it yourself (Python 3.8+, nothing to install; on Windows use `python`):

```bash
git clone https://github.com/arfin-parween/every-row
cd every-row/examples/orders/before
python3 ../../../scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&offset={offset}" \
  --serve "python3 app.py --port {port}" --setup "python3 ../seed.py ../orders.db" \
  --ids "python3 ../ids.py ../orders.db" --between "python3 ../mutate.py {page} {trial} ../orders.db"
# first-fix/ and after/ take cursors:
cd ../after
python3 ../../../scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&cursor={cursor}" \
  --serve "python3 app.py --port {port}" --setup "python3 ../seed.py ../orders.db" \
  --ids "python3 ../ids.py ../orders.db" --between "python3 ../mutate.py {page} {trial} ../orders.db"
```

The traffic is seeded per page and trial, so you'll get the same numbers.

## How it works

[`scripts/pagewalk.py`](scripts/pagewalk.py) walks the pages the way a client does. The placeholder in the URL picks the style: `{offset}`, `{page}`, or `{cursor}` (read from the `--next` field of each response, followed as is if it's a URL). It stops on an empty page, a short page, or a null cursor. Each walk starts from `--setup`, and `--ids` prints the ids in the data before and after.

1. **No changes**: every id must come back exactly once. Rows lost here are lost by the pagination itself.
2. **With traffic**: `--between` runs after every page (new rows, deletions, edits). Rows that exist before and after must come back exactly once. New or deleted rows may appear or not.

It prints per-walk counts and concrete rows (`--describe`), and exits 1 if anything was lost or repeated. It speaks plain HTTP + JSON, so the server can be any language or framework. The three helpers are ten-line scripts for your database: reset, list ids, simulate traffic.

Claude uses it to measure before touching anything. It seeds the hard cases (ties in the sort key, many pages) and fixes with keyset pagination on a unique key, an opaque cursor and a matching index. Then it walks again. [The reference](references/pagination.md) covers Django/DRF, SQLAlchemy, Rails, Prisma, MongoDB, Elasticsearch, change feeds (`since=` has a second bug: late commits), and batch jobs that page through a filter they're changing.

It triggers when you write or review list endpoints, "load more", exports, syncs and chunked batch jobs, on `LIMIT/OFFSET`, `page=` and cursors. It also triggers on *"the export has duplicates"*, *"records are missing"* or *"the sync skipped items"*.

## Install

**Claude Code** (all projects):

```bash
git clone https://github.com/arfin-parween/every-row ~/.claude/skills/every-row
```

For one project only, clone it into `.claude/skills/every-row` inside that project. To update: `git -C ~/.claude/skills/every-row pull`

**Claude.ai**: download the repo as a ZIP (Code → Download ZIP) and upload it under Settings → Capabilities → Skills.

## Requirements and limits

- Python 3.8+, standard library only. Works on Windows, Linux and macOS, against any HTTP + JSON API.
- You write the reset/ids/traffic helpers for your data (the demo's are in [`examples/orders`](examples/orders)). Run it against a local or staging database, never production: `--setup` resets data.
- Traffic runs between pages, not inside one query. That's what clients experience. A single SELECT already sees one consistent snapshot.
- Rows whose sort key changes mid-walk count as stable. If your API legitimately moves them (a sync feed resending edited rows), judge those separately.

## Contributing

Contributions are welcome, including your first one. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to set up and check a change.

## License

MIT
