# Pagination patterns

The rule: **order by a unique key, and continue from the last row, not from a position.**

## How each style fails

| style | without changes | with inserts/deletes between pages |
|---|---|---|
| `OFFSET n` / `page=n`, unique ORDER BY | OK | rows repeated (inserts before the position) and skipped (deletes before it) |
| `OFFSET n`, non-unique ORDER BY | Postgres/MySQL may return ties in a different order per query: rows repeated and skipped even with no changes | worse |
| cursor = last `created_at`, `WHERE created_at < ?` | every row that shares a timestamp with the last row of a page is skipped | same |
| cursor = last `created_at`, `<=` | the tied rows come back again; if more ties than a page, an endless loop | same |
| keyset on `(created_at, id)` | OK | OK for rows whose sort key doesn't change |
| cursor = last `id` only, ORDER BY id | OK | OK (and cheapest), but only if id order is the order you want |

## Keyset in SQL

```sql
-- descending
WHERE (created_at, id) < (:c, :id) ORDER BY created_at DESC, id DESC LIMIT :n
-- ascending
WHERE (created_at, id) > (:c, :id) ORDER BY created_at ASC,  id ASC  LIMIT :n
-- without row values
WHERE created_at < :c OR (created_at = :c AND id < :id)
-- index
CREATE INDEX orders_created_id ON orders (created_at DESC, id DESC);  -- or (created_at, id), scanned backwards
```

Mixed directions (`ORDER BY score DESC, id ASC`) can't use a row-value comparison: write it out, `score < :s OR (score = :s AND id > :id)`.

NULLs in the sort column break comparisons (`NULL < x` is unknown). Sort with `COALESCE` or `NULLS LAST` and put the same expression in the WHERE, or make the column NOT NULL.

Timestamps: compare the same type and precision that's stored. A cursor that round-trips through JSON as a float or a truncated ISO string (milliseconds lost) skips or repeats rows. Put the exact stored value in the cursor.

## Frameworks

**Django**: don't use `Paginator` / `page=` for exports or feeds. Use keyset:

```python
qs = Order.objects.order_by("-created_at", "-id")
if cursor:
    c, i = decode(cursor)
    qs = qs.filter(Q(created_at__lt=c) | Q(created_at=c, id__lt=i))
page = list(qs[:limit])
```

DRF has `CursorPagination`, but its `ordering` must be unique (or end with a unique field). The default `-created` is not, so set `ordering = ("-created", "-id")`.

**SQLAlchemy**: `select(Order).where(tuple_(Order.created_at, Order.id) < (c, i)).order_by(Order.created_at.desc(), Order.id.desc()).limit(n)`.

**Rails**: `Order.where("(created_at, id) < (?, ?)", c, i).order(created_at: :desc, id: :desc).limit(n)`. Kaminari/will_paginate are offset-based. `find_each` / `in_batches` walk by primary key and are safe for batch jobs, but they ignore your ORDER BY.

**Prisma**: `cursor: { id }` + `skip: 1` works only with a unique cursor field. With `orderBy: [{ createdAt: 'desc' }, { id: 'desc' }]`, use the compound cursor through a `@@unique([createdAt, id])` or a raw where.

**Node/SQL builders**: knex/kysely `.where(...)` with the expanded OR form. Never `.offset()` for exports.

**MongoDB**: `find({$or: [{createdAt: {$lt: c}}, {createdAt: c, _id: {$lt: id}}]}).sort({createdAt: -1, _id: -1}).limit(n)`. `skip()` has the offset problems and gets slower with depth.

**DynamoDB / Elasticsearch**: use the store's own continuation (`LastEvaluatedKey`, `search_after` with a tie-breaker field + point-in-time). `from`/`size` deep pages are offset.

## Sync and change feeds (`since=`)

`WHERE updated_at > :since ORDER BY updated_at LIMIT n` loses rows twice:

1. **ties**: the same-timestamp problem, as above. Fix it with `(updated_at, id) > (:since, :id)`.
2. **late commits**: transaction A gets `updated_at = 10:00:00.100` and commits at 10:00:00.900. Meanwhile the client already synced past 10:00:00.500 from rows committed by B. A's row is never seen. Timestamps are taken at write time, not commit time.

Robust options:

- A **monotonic change sequence** assigned at commit (an outbox/changes table with a bigserial written in the same transaction; replication log/CDC). The client syncs by sequence number.
- Or re-read a **safety window**: query `updated_at > since - 5 min` and dedupe on the client by `(id, version)`. Duplicates are then expected and harmless.
- Deletions: a feed of rows can't report deleted rows. Use soft deletes or tombstones in the changes table.

## Batch jobs that walk a table

```python
# wrong: rows marked processed leave the filter, so OFFSET skips half
for offset in range(0, total, 500):
    rows = q("SELECT * FROM jobs WHERE status='pending' ORDER BY id LIMIT 500 OFFSET ?", offset)
    process_and_mark_done(rows)
```

Walk by key instead: `WHERE status='pending' AND id > :last ORDER BY id LIMIT 500`. Or, for a queue, always take the first N pending rows (with `FOR UPDATE SKIP LOCKED` when several workers run).

## When offset is acceptable

- Small admin tables where users click "page 7" and nothing changes much.
- Even then: `ORDER BY ..., id` so pages are deterministic, a cap on the offset (deep offsets are slow: the database reads and discards every skipped row), and never for exports, syncs or batch processing.

"Jump to page N" with keyset: show "next/previous" only, or compute approximate page starts. Most UIs that think they need page numbers are fine with "load more".

## API shape

```json
{"items": [...], "next_cursor": "eyJjIjoiMjAyNi0xMS0wMyAwOTowMDowMCIsImkiOjYwMX0", "has_more": true}
```

- An opaque cursor (base64 JSON), so you can change what's inside later.
- `next_cursor: null` at the end. Don't make clients infer the end from `len(items) < limit`. A filter applied after the query can return short pages in the middle.
- Validate the cursor and return 400 on garbage. Optionally sign it, if its contents must not be forged.
- Changing an offset API to cursors is a breaking change: support both for a while, or version the endpoint.
