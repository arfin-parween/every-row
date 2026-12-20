---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

some users say contacts are missing on their phone after a fresh sync, but they're definitely in the db. the app pages through /contacts/changes in contacts_api.py until next_since is null. can you figure out what's going on and fix it? the app update can change what it sends back as long as it's still one opaque value

Input files: contacts_api.py
