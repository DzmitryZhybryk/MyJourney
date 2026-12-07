# Domain config: values an operator changes without a redeploy

Implemented by media and auth (`MediaConfigService`, `AuthConfigService`, `shared/versioned_config/`); a new
`<domain>_config` repeats them.

## A domain's config is one versioned snapshot: insert-only rows, the latest version wins
- One table per domain (`VersionedConfigModel`): `version` PK, `created_at`, `created_by` (NULL = written by
  a deploy), the whole config as one JSONB snapshot (`PydanticJSONB`). Admin read and edit under
  `/v1/admin/{domain}/config/`; a public `GET /v1/{domain}/config/` only where a client reads the values (media
  upload rules; auth has none).
- The rows are the audit trail: no edit log. No per-domain cache: every use case reads the latest row through its
  UoW, inside its own transaction.
- A change of the snapshot's shape ships as a data migration that inserts a new version. Alembic
  autogenerate does not see it (the column stays `jsonb`), so it is written by hand. A forgotten one stops
  the deploy: the seed command reads the latest row with the new type and fails, so `app` never starts.
- Why: one shape for every domain; whole-config edits by one or two admins; old versions stay for audit.
- Rejected: a seed that tolerates an unreadable latest row and writes the defaults over it — silently
  reverts what an admin saved.
- Rejected: typed rows per kind with per-kind versions — a different table shape per domain.
- Rejected: a history list on the admin screen — old snapshots may not fit the current schema.
- Rejected: an in-process cache — caching is one shared mechanism, not per domain.
- Rejected: logging edited values (a secret could land in config) or edited field names (repeats the rows).
- Rejected: a public read for every config domain — publishes values no client reads; auth's resend countdown
  takes its seconds from responses (#83).
- Revisit when: the shared cache (`.plan/ideas/backend-cache.md`) exists.
- Source: #51, 2026-11-15..21; #81, 2026-12-05

## The initial config is written by the migrate one-shot, only into an empty table
- The seed command runs after `alembic upgrade head` and checks for a row by reading before it inserts;
  a PK conflict from a parallel run is not an error. It is a use case of its own (`seed_<domain>_config`),
  sharing only the repository insert with the admin edit.
- Why: a redeploy must never overwrite what an admin saved.
- Rejected: `ON CONFLICT DO UPDATE` — overwrites admin edits on every deploy.
- Rejected: `ON CONFLICT DO NOTHING` — Postgres logs the conflict as ERROR on every deploy.
- Rejected: one use case for the seed and the edit — the seed skips a table that has any row, the edit checks
  `editedVersion` and records the admin.
- Source: #51, 2026-11-19; #81, 2026-12-05

## An edit names the version it edited; any other version is 409
- The request carries `editedVersion`; a stale or a future one is `config_version_conflict`
  (`next_config_version`), and so is a PK conflict from a parallel save.
- Why: without it a second admin silently overwrites the first one's save.
- Rejected: last write wins — loses an edit without anyone noticing.
- Source: #51, 2026-11-21

## Edit limits live on the admin edit request only; a stored snapshot is checked for shape only
- Bounds and cross-field rules sit in the admin request schema; the snapshot types under `application/ports/` and
  the admin GET response carry none. The seed file is held to the request schema by
  `test_config_defaults_file_passes_admin_request_schema`.
- Why: every use case reads the latest version, so a stored value that fails a read is a 500 on every operation
  that needs the config. A release that narrows a limit must not turn already-saved values into that.
- Rejected: bounds on the snapshot type — narrowing a limit makes the saved version unreadable until a new one is
  inserted by hand.
- Source: #81, 2026-12-05
