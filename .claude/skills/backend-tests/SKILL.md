---
name: backend-tests
description: Use when the user asks to write, add or extend backend tests, or to cover a domain, service or entity with them.
---

# Backend tests

The conventions are `.claude/rules/python/testing.md` and `testing-layout.md`; they load when Claude
reads anything under `backend/tests/`, so read both before the first test of a session.

- Write `unit/` tests. `integration/` and `api/` only when the user explicitly asks.
- Verify from `backend/`: the test file, `make lint`, `make typecheck` (catches fake and `Protocol`
  drift), then `make coverage`.
