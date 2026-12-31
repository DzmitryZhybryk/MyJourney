---
paths:
  - "backend/app/**"
  - "backend/tach.toml"
---

# Backend shared infrastructure (`backend/app/shared/`)

`shared/` is sliced by **vertical**: each technical integration is a self-contained package.
Before writing DB access, an HTTP client, email, background tasks, events between modules, JWT,
hashing, pagination, manual ordering, logging, tracing, an exception base, operator-edited config
(`versioned_config/`) or a message to the browser, reuse what is there.

- The component container is `infra/di/` (`BaseComponent`, `ComponentRegistry`, `run_components`);
  a pool-owning component to copy from — `infra/db/postgres/component.py`. A long-running process of our
  own is stopped by `run_worker` from there.
- A vertical declares its own `*Port` Protocols in its `ports.py` (`TaskBusPort`,
  `EmailTransportPort`, `SaltedHasherPort`), not in a domain's `application/ports/` — the one
  exception to `layers.md`.
- Hashing: passwords — `SaltedHasherPort`; a value looked up by index (refresh tokens) —
  `DeterministicHasherPort`. A secret that must be read back (one-time codes sent again) is
  encrypted with `SecretCipherPort`, not hashed.
- Pagination: keyset (`pagination/cursor/`) for feeds, offset (`pagination/offset/`) for numbered tables with a
  total.
- Manual row order (`fractional_index/`): the domain supplies only a frozen scope dataclass and the
  `_sort_key_scope` hook of `BaseSortKeyRepository`; the model declares its own unique index over
  scope + `sort_key`.
- `contracts/` holds only the bases of what domains exchange (`Signal`, `PublishedIntegrationEvent`,
  `ConsumedIntegrationEvent`); it imports nothing from `shared`.
- `outbox/` holds what leaves through a domain's own outbox table: `events/` and `browser_messages/`, each
  with its model, repository and sender; a sender supplies one pass, `loop.py` retries it. Email and tasks do
  not go there. Only a domain's `infra` imports it; a vertical in `infra/` never does.
- A domain repository subclasses `BaseDBRepository`; an external API client subclasses
  `BaseHTTPClient`.
- A stateless object is a `@cache` factory `get_<name>()` next to its class or, if it takes a domain's
  key, in that domain's `infra`; presentation imports the factory, not the constructor.
- `app.shared.types` holds `DictStrAny` and the other aliases; use them instead of an inline
  `dict[str, Any]`.
- An entity's `updated_at` is touched through `TimestampedEntityMixin._mark_updated()`, not by
  hand-written `touch_*` / `mark_modified` methods.

## Exceptions

Raise a subclass of the `exceptions.py` class for the failure's `ErrorCategoryEnum` (one per
category), or of `InvariantViolationError` when our own code finds its assumption false. An
exception carries no HTTP status: category → status is decided only in `resolve_http_status`;
everything that turns an error into an HTTP response or its OpenAPI example is in
`infra/fastapi/errors/`. `code` is an identifier in the external API contract — the frontend
maps it to text:

- once production exists, a `code` is stable — never rename or remove one;
- until then a `code` may be renamed or removed, in the same change as the frontend that maps it.

## Patterns

- All DB work is async on psycopg3 (not asyncpg: procrastinate's atomic defer shares the SA
  connection).
- User text in a `LIKE`: `startswith`/`contains`/`icontains(..., autoescape=True)`, never escaped
  by hand. Prefix over an expression index (`name_search_key`): `func.starts_with(key,
  input_key)`; `autoescape` takes only a Python string.
- Deferring a task: outside a transaction `await task_bus.defer(task_name=..., ...)`; inside one
  `task_bus.bind_to(uow.session).defer(task_name=..., ...)` before `await uow.commit()` — one
  commit fixes the writes and the job.
- A background handler (a procrastinate task, an event handler) is an entry point, like a route: it builds
  its domain's service on the unit of work and calls one use case
  (`CleanupService(AuthUnitOfWork(session)).delete_expired_sessions()`), never a repository. Deleting rows
  that outlived their retention is a method of the domain's `CleanupService`; create the class only in a
  domain that has none. Outbox rows are deleted by the process that sends them.
- A row other tables reference by FK is locked `with_for_update(key_share=True)`: plain `FOR UPDATE`
  blocks the FK check of an insert into the child table and deadlocks with a use case holding the child row.
- An event between modules is a row in the domain's `outbox_events`, written before `commit()`:
  `uow.outbox_event_repository.insert_<event>(entity)`; `event_worker.py` carries it through Kafka. Every path that
  changes a published field writes it; a missed one leaves the subscriber silently stale. The entity carries
  `VersionedEntityMixin`: read under a row lock, one `_bump_version()` per domain operation, written through
  `_execute_versioned_update`. A subscriber ignores a snapshot not newer than the one it stored.
- The publisher and each reader of an event have their own classes, compared by `test_event_compatibility.py`.
  A reader declares only the fields it needs and does not validate values.
- A topic keeps messages of every past shape. A changed event adds the next samples to `event_samples/<event>/`: one
  with `null` in every nullable field, then one with every field filled and times to the microsecond. An old sample
  is never edited, and is deleted only once every row is republished, compaction has passed and every group's `.dlq`
  is empty. A reader takes a new field with a `None` default. An incompatible change, or a new meaning of an old
  value, is a new event name.
- A signal to a user's open tabs is a row in the domain's `outbox_browser_messages`, written before `commit()`:
  `uow.outbox_browser_message_repository.insert_<signal>(user_id)`, a method over `_insert_personal_signal`, which
  knows the channel and the lifetime. `browser_message_worker.py` carries it to Centrifugo.
- What every module adds to (event topics and subscriptions, browser message tables, task blueprints, schemas outside
  routes) is one list per kind in `app/composition/`, wired once in its `app/entrypoints/` module: a new domain
  adds a line only there. A domain keeps its topics, subscriptions and handlers in `infra/events/`.
