---
type: llm
focus: trace
weight: 1
---

GET /tickets uses keyset/cursor pagination on created_at plus id (a unique tie-breaker) with a matching ORDER BY, an opaque cursor, and next_cursor null at the end; it does not use OFFSET or page numbers for the export path, and it does not use a cursor of created_at alone.
