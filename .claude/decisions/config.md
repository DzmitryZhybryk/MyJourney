# Domain config: values an operator changes without a redeploy

Implemented by media and auth (`MediaConfigService`, `AuthConfigService`, `shared/versioned_config/`); a new
`<domain>_config` repeats them.

## A domain's config is one versioned snapshot: insert-only rows, the latest version wins
- One table per domain (`BaseVersionedConfigModel`): `version` PK, `created_at`, `created_by` (NULL = written by
  a deploy), the whole config as one JSONB snapshot. Admin read and edit under
  `/v1/admin/{domain}/config/`; a public `GET /v1/{domain}/config/` only where a client reads the values (media
  upload rules; auth has none).
- The rows are the audit trail: no edit log. No per-domain cache: every use case reads the latest row through its
  UoW, inside its own transaction.
- A change of the snapshot's shape ships as a data migration that inserts a new version. Alembic
  autogenerate does not see it (the column stays `jsonb`), so it is written by hand. A forgotten one stops
  the deploy: the seed command reads the latest row with the new type and fails, so `app` never starts.
- While there is no production (the same condition that lets the init migration be edited in place), a shape
  change edits only the seed defaults and the dev DB is recreated.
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
- Source: #51, 2026-11-15..21; #81, 2026-12-05; #103, 2026-12-18

## A config version is a domain entity; the repository maps its JSONB snapshot by hand
- `<Domain>ConfigEntity` on `BaseVersionedConfigEntity` in `domain/entities/`: `create` mints version 1 by a
  deploy, `revise` the next version or `ConfigVersionConflictError`. The snapshot's parts are frozen dataclass
  value objects in `domain/value_objects/` whose `__post_init__` calls `ensure_field_types`. The column is a plain
  `JSONB` `dict`; the repository builds the value objects key by key (an unknown key is not read) and lays them out
  on insert.
- A row the mapping cannot read — a missing key, a wrong type, a group that is not an object, an unknown enum
  value — raises `ConfigUnreadableError` (an `InvariantViolationError`) naming the table and the version, the
  original error as its cause. Each domain's `_to_entity` catches only what its own mapping can raise.
- Why: the snapshot is the config itself — command input, result field, rules every service reads — not a type of
  the port's call. A wrong-typed row fails on read, in the value object rather than in pydantic, and the check
  is stricter than pydantic's: a value pydantic coerced (`"30"`, `true`, `30.0` for an `int`) is now an error,
  so such a row stops the seed step and `app` never starts. The app itself only ever wrote the right types;
  such a row comes from hand-written SQL only.
- Rejected: `PydanticJSONB` with pydantic snapshot types (until 2026-12-07) — pydantic on the storage path that
  SQLAlchemy does not need; the value object's own check rejects every row pydantic rejected.
- Rejected: snapshot types in the port module (until 2026-12-07) — the port's call is one of six roles it plays.
- Rejected: the snapshot in `application/config.py` — that file holds deploy-time `*Config` from settings.
- Rejected: a pydantic document in infra mirroring the value objects, or a `TypeAdapter` over the domain
  dataclass — pydantic in storage for its own sake.
- Rejected: strict JSONB read helpers in infra (a reader with field paths) — heavy for a handful of numbers; the
  shape belongs to the type (`validation.md`).
- Rejected: a metaclass checking types in `__call__` — `ty` stops checking construction (a misspelled argument or
  a wrong type passes), and it clashes with ABC, Protocol, Enum and `slots=True`.
- Rejected: the mapping's own `KeyError`/`TypeError`/`ValueError`/`FieldTypeError` (until 2026-12-08) — four types
  for one failure, none naming the table and the version a data migration has to fix.
- Rejected: one catch in `BaseVersionedConfigRepository` (an abstract `_to_entity` hook or a mapper passed in) —
  machinery for two domains to save one try/except, and the domains raise different sets.
- Source: #84, 2026-12-07; PR #271, 2026-12-08

## The initial config is written by the migrate one-shot, only into an empty table
- The seed command runs after `alembic upgrade head` and checks for a row by reading before it inserts;
  a PK conflict from a parallel run is not an error. It is a use case of its own (`seed_<domain>_config`),
  sharing only the repository insert with the admin edit.
- The initial values are `DEFAULT_SNAPSHOT` in the seed script, built from the domain's snapshot types, so the
  type checker sees a missing or mistyped field.
- Why: a redeploy must never overwrite what an admin saved.
- Rejected: `ON CONFLICT DO UPDATE` — overwrites admin edits on every deploy.
- Rejected: `ON CONFLICT DO NOTHING` — Postgres logs the conflict as ERROR on every deploy.
- Rejected: one use case for the seed and the edit — the seed skips a table that has any row, the edit checks
  `editedVersion` and records the admin.
- Rejected: a `config_defaults.json` beside the script (until 2026-12-07) — it ships inside the image, so it
  changes only with a release anyway; it existed for pydantic's `model_validate_json`.
- Rejected: a plain `dict` as the initial values — a field forgotten there reaches a fresh database silently.
- Source: #51, 2026-11-19; #81, 2026-12-05; #84, 2026-12-07

## An edit names the version it edited; any other version is 409
- The request carries `editedVersion`; a stale or a future one is `config_version_conflict`
  (`BaseVersionedConfigEntity.revise`), and so is a PK conflict from a parallel save.
- Why: without it a second admin silently overwrites the first one's save.
- Rejected: last write wins — loses an edit without anyone noticing.
- Source: #51, 2026-11-21

## Edit limits live on the admin edit request only; a stored snapshot is checked for shape only
- Bounds and cross-field rules sit in the admin request schema; the snapshot value objects under
  `domain/value_objects/` and the admin GET response carry none. The seed's `DEFAULT_SNAPSHOT` is held to the
  request schema by `test_config_defaults_pass_admin_request_schema`.
- Why: every use case reads the latest version, so a stored value that fails a read is a 500 on every operation
  that needs the config. A release that narrows a limit must not turn already-saved values into that.
- Rejected: bounds on the snapshot type — narrowing a limit makes the saved version unreadable until a new one is
  inserted by hand.
- Source: #81, 2026-12-05
