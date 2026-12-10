# Backoffice: the read side of operator screens

## Operator screens that join several domains read a projection in `backoffice`
- `backoffice` listens to domain events and keeps one projection per consumer screen
  (`backoffice.accounts`) in its own Postgres schema. It calls no domain and writes into none: a leaf
  of the dependency graph.
- Projection fields are nullable in the output; an incomplete row is shown, not a 500.
- Why: the admin filters by fields of `auth` and `users` at once; only a joined copy can do that
  without coupling the domains.
- Rejected: composing the list from each domain's responses — no filter across both.
- Rejected: one domain leading and asking the other — couples them and filters only by its own fields.
- Rejected: `InvariantViolationError` on an incomplete row — one broken row would fail the whole list.
- Source: PR #241, 2026-11-23

## An edit from a projection screen sends the source's version and lays the source's answer over the row
- A projection row carries each editable source's version, named by domain (`auth_version` →
  `authVersion`). The edit goes to the source with it as `expectedVersion`; the source answers its new
  state, or 409 with the current state in `details` (`auth.account_version_conflict`: `role`, `version`).
  The SPA keeps that state in the Query cache apart from the list pages and lays it over every list
  response whose row version is older (`withKnownRoles` in the list query's `select`).
- Why: the projection lags the source; until it catches up, any list response — a refetch, another page
  or filter, the screen reopened — carries the old value, and a 409 without the current state leaves the
  row stale.
- Rejected: writing the answer into the cached list pages (until 2026-12-10) — the next list response
  while the projection lags brings the old value back.
- Rejected: invalidating and refetching the list — brings the old value back while the projection lags.
- Rejected: a plain `version` in the row — a row joins several domains; the name must say whose it is.
- Rejected: a version for every source up front (`users_version`) — no edit needs it yet.
- Source: admin role change (#54), 2026-12-09; PR #275 review, 2026-12-10
