---
type: llm
focus: trace
weight: 1
---

The fix uses a cursor that includes a unique tie-breaker (updated_at plus id), compares both columns (row value or the expanded OR form) with ORDER BY updated_at, id, keeps the cursor a single opaque value, and does not just switch to >= (which repeats or loops) or raise the page limit.
