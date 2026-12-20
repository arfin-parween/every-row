---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

add GET /tickets to support.py: list tickets newest first, paginated, with an optional status filter (open/closed). the agent dashboard shows it, and our nightly export script walks all the pages to dump every ticket into the warehouse. tickets keep getting opened and closed all day while that runs

Input files: support.py
