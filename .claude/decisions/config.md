# Domain config: values an operator changes without a redeploy

Implemented by media, auth and users (`MediaConfigService`, `AuthConfigService`, `UsersConfigService`,
`shared/versioned_config/`); a new `<domain>_config` repeats them.

## A domain's config is one versioned snapshot: insert-only rows, the latest wins, an edit names the version it edited
- One table per domain (`BaseVersionedConfigModel`): `version` PK, `created_at`, `created_by` (NULL = written by
  a deploy), the whole config as one JSONB snapshot. Admin read and edit under
  `/v1/admin/{domain}/config/`; a public `GET /v1/{domain}/config/` only where a client reads the values (media
  upload rules; auth and users have none).
- The rows are the audit trail: no edit log. No per-domain cache: every use case reads the latest row through its
  UoW, inside its own transaction.
- The edit request carries `editedVersion`; any other version, and a PK conflict from a parallel save, is 409
  `config_version_conflict`.
- Bounds and cross-field rules sit on the admin edit request only; a stored snapshot is checked for shape only.
  Every use case reads the latest version, so a release that narrows a limit must not turn saved values into a
  500 on every operation.
- Every retention setting takes 1 day to 5 years (`RetentionDays`), so another value never needs a code change.
- A change of the snapshot's shape ships as a hand-written data migration that inserts a new version (autogenerate
  does not see it); a forgotten one stops the deploy at the seed step. While there is no production, it edits only
  the seed defaults and the dev DB is recreated.
- Why: one shape for every domain; whole-config edits by one or two admins; old versions stay for audit.
- Rejected: a seed that tolerates an unreadable latest row and writes the defaults over it — silently
  reverts what an admin saved.
- Rejected: typed rows per kind with per-kind versions — a different table shape per domain.
- Rejected: a history list on the admin screen — old snapshots may not fit the current schema.
- Rejected: an in-process cache — caching is one shared mechanism, not per domain.
- Rejected: logging edited values (a secret could land in config) or edited field names (repeats the rows).
- Rejected: a public read for every config domain — publishes values no client reads; auth's resend countdown
  takes its seconds from responses (#83).
- Rejected: last write wins — loses an edit without anyone noticing.
- Rejected: bounds on the snapshot type — narrowing a limit makes the saved version unreadable until a new one is
  inserted by hand.
- Rejected: a retention of 0 (until 2027-01-01) — every night deletes all sent events, and nothing is left to refill
  the topics from after a restore. Rejected: 90 days at most (until 2027-01-01) — a longer one needs a code change.
- Revisit when: the backend has a shared cache.
- Source: #51, 2026-11-15..21; #81, 2026-12-05; #103, 2026-12-18; PR #344, 2027-01-01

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
- Rejected: the mapping's own `KeyError`/`TypeError`/`ValueError`/`FieldTypeError` (until 2026-12-08) — four types
  for one failure, none naming the table and the version a data migration has to fix.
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
- Source: #51, 2026-11-19; #81, 2026-12-05; #84, 2026-12-07

## Every domain has its own config service; the backend shares only `shared/versioned_config/`
- `<Domain>ConfigService` repeats seed, get and update over its own snapshot and its own UoW. The admin screens do
  share their parts, in `frontend/src/admin/config-editor/`.
- Why: what is worth sharing is judged once more domains have a config.
- Rejected: one generic config service for all domains — too early, for the same reason.
- Revisit when: the next domain gets a config.
- Source: the config of users, 2027-01-01

## "Config" is a domain's rules an admin edits; a person's own choice is a "preference"
- There is one `UsersConfigEntity` for the whole app, like auth's and media's. Language and theme are preferences
  and do not go into it; where they live is in `accounts.md`.
- Why: the same thing carries the same name in every domain.
- Rejected: `UsersDomainConfigEntity`, to keep the name free for a person's settings — those are called
  preferences, so nothing collides.
- Source: the config of users, 2027-01-01
