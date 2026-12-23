---
paths:
  - "backend/app/**"
  - "backend/tach.toml"
---

# Backend shared infrastructure (`backend/app/shared/`)

`shared/` is sliced by **vertical**: each technical integration is a self-contained package.
Before writing DB access, an HTTP client, email, background tasks, events between modules, JWT,
hashing, pagination, manual ordering, logging, tracing, an exception base, operator-edited config
(`versioned_config/`) or a signal to the browser (`infra/centrifugo/`), reuse what is there.

- The component container is `infra/di/` (`BaseComponent`, `ComponentRegistry`, `run_components`);
  a pool-owning component to copy from — `infra/db/postgres/component.py`.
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
- A domain repository subclasses `BaseDBRepository`; an external API client subclasses
  `BaseHTTPClient`.
- A stateless object is a `@cache` factory `get_<name>()` next to its class; a presentation
  dependency imports the factory, not the constructor.
- `app.shared.types` holds `DictStrAny` and the other aliases; use them instead of an inline
  `dict[str, Any]`.
- An entity's `updated_at` is touched through `TimestampedEntityMixin._mark_updated()`, not by
  hand-written `touch_*` / `mark_modified` methods.

## Exceptions

Raise a subclass of the `exceptions/base.py` class for the failure's `ErrorCategoryEnum` (one per
category), or of `InvariantViolationError` when our own code finds its assumption false. An
exception carries no HTTP status: category → status is decided only in `resolve_http_status`
(`exceptions/mappings.py`). `code` is an identifier in the external API contract — the frontend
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
- A row other tables reference by FK is locked `with_for_update(key_share=True)`: plain `FOR UPDATE`
  blocks the FK check of an insert into the child table and deadlocks with a use case holding the child row.
- An event between modules goes through the domain's `<Domain>EventPublisherPort` before `commit()`:
  `event_publisher.bind_to(uow.session).publish_<event>(entity)`. Every path that changes a published
  field publishes it; a missed one leaves the subscriber silently stale. The entity carries `VersionedEntityMixin`: read
  under a row lock, one `_bump_version()` per domain operation, written through
  `_execute_versioned_update`. A subscriber ignores a snapshot not newer than the one it stored.
- What every module adds to (event subscriptions, task blueprints, schemas outside routes) is one
  list per kind in `app/composition/`, wired once in `main.py` / `worker.py`: a new module adds a
  line there, not in the entry points.
