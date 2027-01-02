# Backend process: cross-cutting choices

## Settings are one import-time singleton
- `app.shared.settings` builds `settings` (`get_app_settings()`) when first imported; entry points, scripts and the
  `@cache` factories in `infra` read it directly, a component takes its `*Settings` part through the constructor.
  `application` and `domain` never import it (`test_import_hygiene.py`). A deploy-time tunable reaches `application`
  only as a `*Config` built in `presentation/dependencies.py` (`layers.md`, "Domain config"); one an admin edits is
  stored config (`config.md`).
- Why: one process, one source of configuration. Tests never vary the global — unit tests build `*Settings` sub-models
  and `*Config` through constructors, api tests override the presentation dependency.
- Rejected: `Settings` built in the entrypoint and threaded through `create_app(settings=...)`, the component registry
  and a `settings_dependency` (the ai-recap pattern) — it solves per-test settings variation, which this project already
  gets from constructors, and costs a `Settings()` at every entrypoint, a `Depends(settings_dependency)` in every
  dependency that needs one field, and a second settings object whenever a factory reads the environment itself.
- Rejected: moving the `auth`, `media` and `geo` settings out of `shared/settings.py` into their domains — the owner
  leaves them for now, why not recorded. Known cost: every process needs the variables of every domain.
- Revisit when: a test must vary a setting that no `*Settings`/`*Config` constructor reaches, or two apps with different
  settings share one process.
- Source: plan D review, 2026-10-24; domain settings (#134), 2026-12-28

## SQLAlchemy is used directly in models, repositories, units of work and `infra/db`; no layer of ours sits over it
- Other code that reacts to a database failure takes the errors from `infra/db/postgres/failures.py`
  (`TRANSIENT_DATABASE_ERRORS`), not from SQLAlchemy.
- Why: our guarantees rest on `FOR UPDATE` and partial indexes, and a reader must see them in the query.
- Rejected: a wrapper of our own over the ORM — it hides exactly those locks and indexes.
- Source: #134, PR #332, 2026-12-29

## The backend version is static in `[project].version`
- The version is bumped by hand in the feature's commit (skill `git-workflow`); the app reads it from the installed
  package's metadata (`importlib.metadata.version`).
- Why: one source, visible in the diff of the change that earns it.
- Rejected: `hatch-vcs` (version from the git tag) — the `backend-vX.Y.Z` tag goes on `main` after the merge, so a
  feature branch would carry `X.Y.Z.devN+g…` and the bump rule would disappear.
- Source: PR #175, 2026-10-28

## Schema names and `info.version` in `openapi.json` are not part of the versioned contract
- Renaming a component with the wire values unchanged is a patch bump; the regenerated
  `frontend/src/api/generated/` lands in the same commit (`codegen-contract.md`). The committed snapshot carries a
  constant `info.version` (`_SNAPSHOT_VERSION`); the running app reports the package version.
- Why: the backend version tracks what an HTTP client observes — routes, payload shapes, wire values, error `code`s.
  The only consumer of component names and of the snapshot is the frontend SDK, whose generator ignores
  `info.version`.
- Rejected: major bump for a rename — treats every generator-visible rename as breaking while no client outside this
  repo generates code from `openapi.json`.
- Rejected: the real version in the snapshot (until 2026-10-30) — every bump turned the snapshot gate red and added
  an `openapi.json` diff to a commit that did not touch the API.
- Rejected: no `version` passed to `FastAPI` — OpenAPI requires `info.version`, so FastAPI fills in `0.1.0`, a
  misleading number in `/docs`.
- Revisit when: a client outside this repo generates code from or reads `openapi.json`.
- Source: PR #172, 2026-10-28; PR #176, 2026-10-30

## The exception tree branches by reaction (`ErrorCategoryEnum`) under one root, `AppError`; it knows nothing about HTTP
- A failure subclasses the category class for its reaction; a layer is not a level of the tree. A family of an
  external dependency (`ExternalAPIError`, `ObjectStorageError`) is a marker under `AppError` with no category; each
  leaf pairs it with a category base.
- The HTTP status is chosen from the category only in the HTTP adapter (`resolve_http_status`).
- Why: the category is the only axis anything branches on — HTTP status and log level. The transport is HTTP today
  and may be a queue, gRPC or a CLI tomorrow; an HTTP status on an exception leaks HTTP into the domain. The owner
  wants maximum flexibility and clean layers.
- Rejected: `status_code` on the exception — same reason.
- Rejected: `Internal`/`External` at the top, `External` split into temporary/persistent — nothing catches `External`;
  a temporary failure is not only external (exhausted pool, deadlock); a use case may translate a dependency failure
  into a 4xx.
- Rejected: one node per layer (`DomainError`/`RepositoryError`/`ServiceError`) — the layer is visible in the
  traceback, the node carries nothing to read, and the boundary blurs (a business rule checked in a service).
- Rejected: `Result` objects for business errors — no gain over exceptions in a web service; `find_* -> Entity | None`
  already covers an expected absence.
- Rejected: an own `code` per family leaf (`media.object_storage_temporary_error`, until 2026-11-02) — a client reacts
  the same to any provider's 500 or 503; a use case that needs the client to tell them apart catches the family and
  raises its own domain error.
- Rejected: the family as a category base (`ObjectStorageError(InternalError)`, until 2026-11-02) — its temporary
  leaf then answers 500.
- Source: PR #14, 2026-05-24; exception hierarchy review, 2026-10-31; external failure classification (#33), 2026-11-02

## A false assumption of our own code raises `InvariantViolationError`, outside the `AppError` tree
- Its subclasses carry no category and no `code`; their data goes into the message text. HTTP answers the generic
  500 `internal`, the log gets ERROR with a traceback.
- Why: the reaction is an alert and an investigation, not a client contract. A `code` would publish a bug as an API
  identifier, and the message would leak internals through the error envelope.
- Rejected: a subclass of `InternalError` with its own `code` (until 2026-11-01) — same reason.
- Rejected: one base for invariant violations and the persistent failures of adapters — a base defined by a missing
  trait has nothing to read, and a family whose temporary leaf needs a category (503, retry) would split across two roots.
- Source: exception hierarchy review, 2026-10-31

## An external call's adapter classifies a failure and passes on the dependency's retry delay; the caller decides the retry
- `TemporaryError` (category `TEMPORARY`: 503, WARNING) is the base of every transient failure of a dependency; a
  persistent one is an `InternalError`. A background task that calls an external dependency retries by
  `retry_exceptions={TemporaryError}`. An idempotent task that only writes our own database retries on any failure
  (plain `RetryStrategy`, no `retry_exceptions`): database failures are not classified, and a repeated idempotent
  write is harmless.
- Temporary: any 5xx, 408, 429, timeout, network failure, a broken response body, and the S3 retry codes; every other
  4xx is persistent (a provider overrides `BaseHTTPClient._TEMPORARY_CLIENT_ERROR_STATUSES`).
- A delay the dependency named travels as `TemporaryError.retry_after`: a task honours it with `RetryAfterStrategy`,
  and a 503 carries it as `Retry-After`. No named delay, no header.
- Why: the adapter knows what failed, only the caller knows what to do — a task retries in minutes, a request answers
  now. One base keeps every task's retry list from growing per provider, and the category gives the request path an
  honest 503 and a WARNING instead of a 500 that reads as our bug.
- Rejected: a marker mixin without a category — the request path still answers 500 and logs ERROR, and a second
  axis drifts from the category.
- Rejected: one shared temporary/persistent pair without families — ports lose a typed `Raises:`.
- Rejected: 500 and 429 persistent (until 2026-11-02) — "429 needs `Retry-After` and backoff" is weak while
  procrastinate backs off; S3 documents 500 and `SlowDown` as retryable.
- Rejected: retries inside the client (tenacity on provider methods, as in an earlier project) — the adapter would
  decide the retry, a request would wait tens of seconds, the worker sleeps, and a 60 s `Retry-After` outlasts the
  retries. A connect-only retry (nothing sent yet) is a separate question.
- Rejected: `retry_exceptions={TemporaryError}` on every task (until 2026-11-27) — no database failure is a
  `TemporaryError`, so a task over our own database would never retry a dropped connection or a deadlock.
- Rejected: a default `Retry-After` when no delay is known — an invented number is worse than none.
- Revisit when: database failures are classified into `TemporaryError` — every task then retries by
  `retry_exceptions`.
- Source: external failure classification (#33), 2026-10-31; retry delay (#40), 2026-11-03; PR #241, 2026-11-27

## A server-fault response carries only the `code` and the class message
- For a category with `ErrorCategoryEnum.is_server_fault` (`TEMPORARY`, `INTERNAL`) the envelope drops `details` and
  the instance message; both stay in the log.
- Why: instance data of a server fault describes our internals (storage keys carry the owner id), and the client's
  reaction does not depend on it. The flag sits on the category, so a gRPC or GraphQL adapter applies the same rule.
- Rejected: deciding by HTTP status ≥ 500 in the handler — every future transport would re-derive the rule in its
  own terms.
- Rejected: instance message and `details` on every error (until 2026-11-02) — leaked internals through a 500.
- Source: external failure classification (#33), 2026-11-02

## Log lines of one request are joined by the OpenTelemetry trace context, which the edge accepts from the client
- The API gives FastAPI's native telemetry a `TracerProvider` without an exporter (`app.shared.infra.telemetry`); a
  structlog processor writes `trace_id`/`span_id` into every line written during a request.
- `ops/Caddyfile` passes `traceparent`/`tracestate` to the API, so a request's trace may start in the client; the
  client's sampled flag is ignored.
- Why: FastAPI already opens a span per request and continues an incoming W3C `traceparent`; the same id will join the
  logs to exported traces and to a frontend trace. A client-chosen id only groups that client's own lines.
- Rejected: an own `request_id` (uuid in middleware, `X-Request-ID`) — a second correlation mechanism beside the one
  FastAPI ships, and it joins no trace.
- Rejected: stripping the headers in Caddy (proposed 2026-11-02) — closes front-to-back tracing for no real protection.
- Revisit when: traces are exported — the provider then becomes a component with shutdown; decide whether the
  client's sampled flag may switch tracing of its requests.
- Source: logging audit, 2026-11-02

## A handled error reaches the request log line through the request scope; only the logging middleware writes it
- An exception handler answers the client and hands the exception and its `code` to `remember_handled_error`;
  `HTTPLoggingMiddleware` writes one line per request.
- Why: the handler answers before the request returns to the middleware; without the hand-over the line knew only
  the status, and an INTERNAL error was logged as a bare 500. One writer keeps one line per request with its context.
- Rejected: logging in the handler — two lines per error, and the handler's line has no request fields.
- Rejected: a traceback on a TEMPORARY line to carry the chained cause — the failure is not our bug, our stack says
  nothing about it, and the adapter already knows the cause.
- Rejected: re-raising INTERNAL from the handler — the next reader "fixes" a handler that raises instead of answering;
  the error would go through `ServerErrorMiddleware`, which re-raises to the server after answering.
- Rejected: FastAPI's native telemetry logs instead of the middleware — they record only unhandled exceptions and
  validation failures, never a handled `AppError`, write no line per request, and need an OTLP log pipeline.
- Source: logging audit, 2026-11-02; `details` in the line — PR #197, 2026-11-03

## Integration tests run each in its own event loop; the Postgres schema is created synchronously
- An async fixture wider than a function declares its `loop_scope` explicitly and hands out only data, never a
  loop-bound object.
- Why: an async psycopg connection is bound to the loop it was opened in; a shared loop lets a task leaked by one
  test live into the next.
- Rejected: one async engine per session with tests in the session loop — weaker isolation and two loop
  conventions in one suite, for a speed-up nobody measured.
- Revisit when: integration time becomes a bottleneck and a measurement shows engine setup is the cost.
- Source: integration harness review, 2026-11-02

## The one-shot steps before the backend processes start are lines of `backend/bootstrap.sh`
- POSIX `sh`, one `step` line per idempotent step; the first failing step stops the rest.
- Why: a new step (a domain's config seed) must not touch the compose command, and a failure must name its
  step — a shell script does both with no app code.
- Rejected: a Python orchestrator `python -m app.bootstrap` — more code, and alembic run in-process calls
  `fileConfig` from `migrations/env.py`, which disables the loggers already configured; the language does not
  bring the one-shot container's lines into Loki either.
- Rejected: the gazetteer load as a bootstrap step — heavy and networked; a download failure would block migrations.
- Source: task #60, 2026-11-22

## A background process records its own heartbeat; the container's healthcheck reads it, no task watches the outbox tables
- `app/shared/heartbeat.py`: one file per independent part of the process. An outbox sender beats after each successful
  pass; a process whose main loop belongs to a library beats on a timer. `make prod-up` waits for every background
  process and fails when one is not healthy.
- A stopped container and a row that waits too long are for monitoring outside the application.
- Why: Docker already watches every container, and a broken check reads as unhealthy, not as silence.
- Rejected: a periodic procrastinate task that logs rows stuck in an outbox — the watcher is a process of the same stack
  and can be down with the others, and nobody reads its log.
- Rejected: an HTTP health endpoint in each process — a web server kept only for the check.
- Rejected: one heartbeat per process — a domain whose sending works would hide one whose sending stopped.
- Source: healthchecks of background processes, 2027-01-02

## A row version is an integer `version` column, only where a reader needs it
- Only tables whose events are projected, or whose screens need a 409 on a stale edit, get `version`.
  A write goes `WHERE version = <read>`; a miss raises `StaleRowVersionError`.
- Why: an integer does not depend on clocks, and a writer that forgot `FOR UPDATE` fails loudly.
- Rejected: `updated_at` as the version — clock-dependent, and a missed lock passes silently.
- Source: PR #241, 2026-11-23

## An entity mints its own id as `uuid7` in its factory; an id that is itself an access secret is not `uuid7`
- `Entity.create()` calls `uuid7()` directly. An id whose knowledge grants access (an invite link, a
  public share link) is `uuid4` or a `secrets` token: `uuid7` exposes its creation time.
  Gazetteer ids are `uuid5` of the provider key and are out of scope.
- Why: time-ordered ids append to the primary-key index instead of hitting random pages. Our ids are
  not secrets: access is owner-scoped, tokens and codes live in their own fields.
- Rejected: `DEFAULT uuidv7()` in Postgres — the entity must have its id before the insert, and `auth`
  hands the user id to other domains.
- Rejected: a shared id-minting function — the UUID version changes once in years; a direct call per factory is
  cheaper.
- Rejected: `uuid4` (until 2026-12-02) — random inserts into the primary-key index.
- Source: task #78, 2026-12-01

## A moment is an aware UTC `datetime`; in JSON it is ISO-8601 with an offset, an integer only where a protocol fixes it
- In the process: `dt.datetime.now(tz=dt.UTC)`, columns `DateTime(timezone=True)`; nothing creates a naive one. Events,
  task arguments and HTTP schemas carry it as ISO-8601 with an offset (pydantic `mode="json"` or `.isoformat()`); a
  reader that parses by hand rejects a value without one (`ChallengeExpiryWithoutTimezoneError`).
- An integer timestamp only where the format is not ours: JWT `iat`/`exp` (RFC 7519), the `timestamp` procrastinate
  passes to periodic tasks.
- Why: one form for every moment; an ISO string carries its unit and offset, an integer neither.
- Rejected: a Unix timestamp in our own payloads — seconds vs milliseconds or absolute vs relative goes wrong silently
  (the refresh cookie's `expires` was read as seconds from now, until 2026-12-13).
- Rejected: a naive `datetime` assumed to be UTC — nothing on the wire says so, and comparing it with an aware one
  raises `TypeError`.
- Source: PR #281, PR #285, 2026-12-13

## Feeds page by keyset, tables with page numbers page by offset
- `app/shared/pagination/cursor/` for feeds, `offset/` (with `total`) for tables.
- Why: an operator table needs page numbers and a total; a feed needs stable "load more".
- Rejected: keyset for the accounts list (until 2026-11-27) — a cursor over a `NULLS LAST` column needs
  an `OR` that breaks the index range, and gives no page numbers.
- Source: PR #241, 2026-11-27

## `transaction()` refuses to open while another block is open on the same session
- It raises `NestedTransactionError`. A partial rollback becomes a `savepoint()` on the unit of work when first
  needed; an independent write uses another session.
- Why: every unit of work of a request sits on one session, so an inner block's exit rolls back the outer one's
  pending writes and releases its locks, and an inner commit commits them early. No backend test sees it: fakes and
  the api level replace the unit of work.
- Rejected: the rule alone — the failure is silent loss or a half-commit, the same reason a missed `FOR UPDATE`
  fails loudly through the row version.
- Rejected: the flag on the unit of work — units of work of different domains share one session and would not see
  each other.
- Rejected: `session.in_transaction()` as the check — false between a mid-block `commit()` and the next statement,
  and commit-then-raise inside a block is in use.
- Source: task #106, 2026-12-18
