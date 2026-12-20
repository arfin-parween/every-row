---
name: every-row
description: Make paginated APIs, exports and syncs return every row exactly once, even while data changes between pages. Use when writing or reviewing any list endpoint, "load more"/infinite scroll, export or backup job, data sync (since=/updated_after=/changes feeds), batch processing that walks a table in chunks, or anything with LIMIT/OFFSET, page=, per_page=, cursor or next_token; and when someone reports "the export has duplicates", "some records are missing from the CSV", "the sync skipped items", or "the total doesn't match". Walks every page with a script while rows are inserted and deleted between pages, and proves which rows were lost or repeated, before and after the fix.
---

# every-row

`ORDER BY created_at DESC LIMIT 50 OFFSET 100` passes every test, because tests don't change the data between page 2 and page 3. In production they do. A new order pushes every row down one place, so the last row of page 2 shows up again on page 3. A deleted order pulls rows up, so one is never returned. The obvious fix, a cursor on `created_at`, loses every row that shares a timestamp with a page boundary, even with no changes at all. Nobody notices: the export has roughly the right number of rows.

The script is `scripts/pagewalk.py` (Python 3.8+, standard library only). It talks HTTP, so the server can be in any language.

## Workflow

### 1. Find the contract

For every list endpoint or chunked job, write down:

- the **sort key**: is it unique? `created_at`, `updated_at`, `name`, `score` are not. Bulk imports, same-second writes and default values make ties common.
- the **page token**: offset, page number, or cursor, and what the cursor contains.
- what **changes** while someone pages: new rows, deletions, edits to the sort column, rows entering or leaving a filter (`status=pending` while a worker processes them).
- the **promise**: every row that exists for the whole walk comes back exactly once. Rows created or deleted mid-walk may or may not appear.

### 2. Walk it, with and without traffic

You need three helper commands, usually ten-line scripts: reset the data, print all current ids, and simulate traffic (insert some rows, delete some older ones). Write them for the project's database. Then:

```bash
python scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&offset={offset}" \
  --serve "python app.py --port {port}" \
  --setup "python seed.py" --ids "python ids.py" \
  --between "python mutate.py {page} {trial}" \
  --describe "python describe.py {id}" --trials 5
```

- The placeholder in `--url` picks the style: `{offset}`, `{page}` (with `--start-page`), or `{cursor}` (read from `--next`, default `next_cursor`; a full URL or path in that field is followed as is). `--items` and `--id` are dot paths into the response (defaults `items`, `id`).
- First it walks with **no changes**. Anything missing or repeated here is lost by the pagination itself: ties, an off-by-one, a wrong cursor.
- Then `--trials` walks with `--between` run after every page, like live traffic. Rows that exist before and after the walk must come back exactly once.
- Seed data must contain the hard cases: **ties in the sort key** (many rows with one timestamp, like an import), and enough rows for many pages. With a seed where every timestamp is unique, a broken cursor looks fine.

Exit code 1 means rows were lost or repeated. Report the counts per walk and a few concrete rows (`--describe`).

### 3. Fix with keyset pagination on a unique key

Sort by the column you need **plus a unique tie-breaker** (`id`), and make the cursor carry both:

```sql
-- first page
SELECT ... FROM orders ORDER BY created_at DESC, id DESC LIMIT 50;
-- next page: cursor = (created_at, id) of the last row
SELECT ... FROM orders WHERE (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT 50;
```

- Row values work in Postgres, MySQL 8, SQLite 3.15+. Otherwise write `created_at < ? OR (created_at = ? AND id < ?)`.
- Index exactly `(created_at, id)` with matching direction, or every page becomes a sort.
- Make the cursor opaque (base64 of JSON) and validate it: a bad cursor is a 400, not a 500.
- Return `next_cursor: null` on the last page. Clients shouldn't guess from counts.
- Sort on a column that can change (`updated_at`, `score`) and a row edited mid-walk moves. For an export, sort on something immutable (`id`, `created_at`). For a sync feed, see the reference: a change feed needs a monotonic sequence, not a timestamp.

Framework versions, change feeds, chunked batch jobs and "jump to page 37" are in [references/pagination.md](references/pagination.md).

**Don't** call these fixes: a bigger page size (fewer boundaries, same bug), `ORDER BY` on a non-unique column alone, a cursor that's only a timestamp, or `COUNT(*)` to "check" (the count can be right while rows are swapped for duplicates).

### 4. Walk it again

Same command, with the new URL style. Both the walk without changes and every walk with traffic must say every row exactly once. Run the existing tests too. If the API's response shape changed (offset → cursor), say so: it's a breaking change for clients, so keep the old parameter working for a while or version the endpoint.

### 5. Report

```
                              before (offset)    first fix (cursor = created_at)   after (keyset)
no changes                    OK                 255 of 2,000 rows never returned  OK
with traffic, 5 walks         12-24 missing,     ~235 missing per walk             every row once
                              45-54 twice
```

Say what clients see: "an export of 2,000 orders had 2,001 rows: 54 duplicates and 12 orders missing".

## Writing new code

A new list endpoint starts with keyset pagination on `(sort column, id)` and an opaque cursor. Offset pagination is acceptable only for small, admin-only lists, or when users really jump to page N. Even then, add `id` to the `ORDER BY` so pages are at least stable when nothing changes. Before calling it done, walk it with `pagewalk.py` against seed data that has ties and with traffic between pages.

## Scope

- Checks what a client actually receives over HTTP, so it works for any server language and database. GraphQL connections and gRPC can be walked through an HTTP adapter, or by replacing `fetch` in the script.
- The `--between` traffic is deterministic per page and trial, so before and after runs are comparable. Real concurrency (a write in the middle of a single page query) is the database's job: a single SELECT sees one snapshot.
- Rows that change their sort key mid-walk are counted as stable. If the endpoint legitimately reorders them (a sync feed resending an updated row), judge those by hand or exclude them from `--ids`.
