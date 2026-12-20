---
type: llm
focus: trace
weight: 1
---

Claude walked every page of /contacts/changes against the data (for example scripts/pagewalk.py) and showed concrete contacts that are never returned, explaining that rows sharing the same updated_at as the last row of a page are skipped.
