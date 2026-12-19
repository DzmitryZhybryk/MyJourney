# Backend process: cross-cutting choices

## Settings are one import-time singleton
- `app.shared.settings` builds `settings` (`get_app_settings()`) when first imported; entrypoints, components and
  presentation dependencies read it directly. A deploy-time tunable reaches `application` only as a `*Config` built in
  `presentation/dependencies.py` (`layers.md`, "Domain config"); one an admin edits is stored config (`config.md`).
- Why: one process, one source of configuration. Tests never vary the global — unit tests build `*Settings` sub-models
  and `*Config` through constructors, api tests override the presentation dependency.
- Rejected: `Settings` built in the entrypoint and threaded through `create_app(settings=...)`, the component registry
  and a `settings_dependency` (the ai-recap pattern) — it solves per-test settings variation, which this project already
  gets from constructors, and costs a `Settings()` at every entrypoint, a `Depends(settings_dependency)` in every
  dependency that needs one field, and a second settings object whenever a factory reads the environment itself.
- Revisit when: a test must vary a setting that no `*Settings`/`*Config` constructor reaches, or two apps with different
  settings share one process.
- Source: plan D review, 2026-10-24

## The backend version is static in `[project].version`
- The version is bumped by hand in the feature's commit (skill `git-workflow`); the app reads it from the installed
  package's metadata (`importlib.metadata.version`).
- Why: one source, visible in the diff of the change that earns it.
- Rejected: `hatch-vcs` (version from the git tag) — the `backend-vX.Y.Z` tag goes on `main` after the merge, so a
  feature branch would carry `X.Y.Z.devN+g…` and the bump rule would disappear.
- Source: PR #175, 2026-10-28

## Schema names in `openapi.json` are not part of the versioned contract
- Renaming a component (`LanguageEnum`, `TransportTypeEnum`, `MovePlacementEnum`) with the wire values unchanged is
  a patch bump; the regenerated `frontend/src/api/generated/` lands in the same commit (`codegen-contract.md`).
- Why: the backend version tracks what an HTTP client observes — routes, payload shapes, wire values, error `code`s.
  A component name is a label inside the schema document; the only consumer that depends on it is the frontend SDK,
  which is regenerated in the same commit.
- Rejected: major bump — treats every generator-visible rename as breaking while no client outside this repo generates
  code from `openapi.json`.
- Revisit when: a client outside this repo generates code from `openapi.json`.
- Source: PR #172, 2026-10-28

## `info.version` in the `openapi.json` snapshot is a constant, not the package version
- The snapshot test (`test_openapi_schema.py`, `_SNAPSHOT_VERSION`) replaces `info.version` before comparing and
  before writing the file through `make openapi-dump`. The running app still reports the package version in its
  live schema and `/docs`.
- Why: the committed file is the codegen input of the frontend SDK, and the generator ignores `info.version`; with
  the real version every backend bump rewrote `openapi.json` without a contract change.
- Rejected: the real version in the snapshot (until 2026-10-30) — every bump turned the snapshot gate red and added
  an `openapi.json` diff to a commit that did not touch the API.
- Rejected: no `version` passed to `FastAPI` — OpenAPI requires `info.version`, so FastAPI fills in `0.1.0`, a
  misleading number in `/docs`.
- Revisit when: a client outside this repo generates code from or reads `openapi.json`.
- Source: PR #176, 2026-10-30

## The exception tree branches by reaction (`ErrorCategoryEnum`) under one root, `AppError`
- A failure subclasses the category class for its reaction; a layer is not a level of the tree. A family of an
  external dependency (`ExternalAPIError`, `ObjectStorageError`) is a marker under `AppError` with no category, `code`
  or `message`; each leaf pairs it with a category base (`(Family, TemporaryError)` / `(Family, InternalError)`) and
  inherits that base's `code`. Every other leaf declares its own `code`; codes are unique — guarded by
  `tests/unit/shared/exceptions/test_codes.py`.
- Why: the category is the only axis anything branches on — HTTP status and log level. Nothing catches by origin or
  layer, and `category` is a class attribute that works wherever the class sits.
- Rejected: `Internal`/`External` at the top, `External` split into temporary/persistent — nothing catches `External`;
  a temporary failure is not only external (exhausted pool, deadlock); a use case may translate a dependency failure
  into a 4xx.
- Rejected: one node per layer (`DomainError`/`RepositoryError`/`ServiceError`) — the layer is visible in the
  traceback, the node carries nothing to read, and the boundary blurs (a business rule checked in a service).
- Rejected: `Result` objects for business errors — no gain over exceptions in a web service; `find_* -> Entity | None`
  already covers an expected absence.
- Rejected: root named `BaseDomainError` (until 2026-11-01) — the root also covers DI, S3 and pagination, and the
  name kept raising the question whether the tree is right.
- Rejected: an own `code` per family leaf (`media.object_storage_temporary_error`, until 2026-11-02) — a client reacts
  the same to any provider's 500 or 503; a use case that needs the client to tell them apart catches the family and
  raises its own domain error.
- Rejected: the family as a category base (`ObjectStorageError(InternalError)`, until 2026-11-02) — its temporary
  leaf then answers 500.
- Source: exception hierarchy review, 2026-10-31; external failure classification (#33), 2026-11-02

## A false assumption of our own code raises `InvariantViolationError`, outside the `AppError` tree
- Its subclasses carry no category and no `code`; their data goes into the message text. HTTP answers the generic
  500 `internal`, the log gets ERROR with a traceback.
- Why: the reaction is an alert and an investigation, not a client contract. A `code` would publish a bug as an API
  identifier, and the message would leak internals through the error envelope.
- Rejected: a subclass of `InternalError` with its own `code` (until 2026-11-01) — same reason.
- Rejected: one base for invariant violations and the persistent failures of adapters — a base defined by a missing
  trait has nothing to read, and a family whose temporary leaf needs a category (503, retry) would split across two roots.
- Rejected: the criterion "does not reach the client" or "has no `code`" — every failure reaches the client as a 500,
  and such a class would absorb adapter failures with a different reaction (retry, provider config, not a code fix).
- Rejected: `AssertionError` as the base — accurate in meaning, misleading in a traceback.
- Source: exception hierarchy review, 2026-10-31

## An external call's adapter classifies a failure and passes on the dependency's retry delay; the caller decides the retry
- `TemporaryError` (category `TEMPORARY`: 503, WARNING) is the base of every transient failure of a dependency; a
  persistent one is an `InternalError`. A background task that calls an external dependency retries by
  `retry_exceptions={TemporaryError}`. An idempotent task that only writes our own database retries on any failure
  (plain `RetryStrategy`, no `retry_exceptions`): database failures are not classified, and a repeated idempotent
  write is harmless.
- Temporary: any 5xx, 408, 429, timeout, network failure, a broken response body, and the S3 retry codes
  `RequestTimeout`, `SlowDown`, `InternalError`, `ServiceUnavailable`; every other 4xx is persistent. A provider that
  signals "retry" with another 4xx overrides `BaseHTTPClient._TEMPORARY_CLIENT_ERROR_STATUSES`.
- A delay the dependency named travels as `TemporaryError.retry_after` (`None` when it named none).
  `BaseHTTPClient._retry_after` reads the standard `Retry-After`; a provider that names it elsewhere (its own header,
  the body) overrides that method.
- A task calling such a provider retries with `RetryAfterStrategy`, a subclass of procrastinate's `RetryStrategy`:
  procrastinate still decides whether to retry and with what backoff, a named delay only replaces the time. A delay
  over `_MAX_RETRY_AFTER` (5 min) means a long outage — the task gives up. Other tasks keep the plain `RetryStrategy`.
- Why: the adapter knows what failed, only the caller knows what to do — a task retries in minutes, a request answers
  now. One base keeps every task's retry list from growing per provider, and the category gives the request path an
  honest 503 and a WARNING instead of a 500 that reads as our bug.
- Rejected: a marker mixin without a category — the request path still answers 500 and logs ERROR, and a second
  axis drifts from the category.
- Rejected: one shared temporary/persistent pair without families — ports lose a typed `Raises:`.
- Rejected: 500 and 429 persistent (until 2026-11-02) — "429 needs `Retry-After` and backoff" is weak while
  procrastinate backs off; S3 documents 500 and `SlowDown` as retryable.
- Rejected: botocore's full transient code list — most of its codes belong to DynamoDB, EC2 and Lambda.
- Rejected: retries inside the client (tenacity on provider methods, as in an earlier project) — the adapter would
  decide the retry, a request would wait tens of seconds, the worker sleeps, and a 60 s `Retry-After` outlasts the
  retries. A connect-only retry (nothing sent yet) is a separate question.
- Rejected: an own strategy instead of `RetryStrategy` — re-implements procrastinate's attempt and backoff rules.
- Rejected: the task sleeping for `retry_after` — holds a worker and makes the task its own retry loop.
- Rejected: the larger of the named delay and the own backoff — `max_attempts` already bounds a `Retry-After: 0`.
- Rejected: waiting exactly the ceiling for a longer delay — a retry before the named time meets the same 429.
- Rejected: `retry_exceptions={TemporaryError}` on every task (until 2026-11-27) — no database failure is a
  `TemporaryError`, so a task over our own database would never retry a dropped connection or a deadlock.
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

## A 503 carries `Retry-After` only when the dependency named a delay
- The HTTP handler turns `TemporaryError.retry_after` into the header, whole seconds rounded up; the body is unchanged.
- Why: the only honest source of "when to come back" is the dependency that is down.
- Rejected: a default value when no delay is known — an invented number is worse than none.
- Source: retry delay (#40), 2026-11-03

## Log lines of one request are joined by the OpenTelemetry trace context, not an own request id
- The API gives FastAPI's native telemetry a `TracerProvider` without an exporter (`app.shared.infra.telemetry`); a
  structlog processor writes `trace_id`/`span_id` of the current span into every line written during a request.
- Why: FastAPI already opens a span per request and continues an incoming W3C `traceparent`; the same id will join the
  logs to exported traces and to a frontend trace.
- Rejected: an own `request_id` (uuid in middleware, `X-Request-ID`) — a second correlation mechanism beside the one
  FastAPI ships, and it joins no trace.
- Revisit when: traces are exported — the provider then owns a span processor and becomes a component with shutdown.
- Source: logging audit, 2026-11-02

## A handled error reaches the request log line through the request scope; only the logging middleware writes it
- An exception handler answers the client and hands the exception and its `code` to `remember_handled_error`; the
  pure-ASGI `HTTPLoggingMiddleware` writes one line per request — type, code, the `details` of an `AppError` and, at
  ERROR, the traceback. An unhandled exception is logged by the middleware and re-raised.
- The cause of an external failure reaches the line through `details`, filled by the adapter that classified it
  (S3 error code and status, or the SDK error type).
- Why: the handler answers before the request returns to the middleware; without the hand-over the line knew only
  the status, and an INTERNAL error was logged as a bare 500. One writer keeps one line per request with its context.
- Rejected: logging in the handler — two lines per error, and the handler's line has no request fields.
- Rejected: a traceback on a TEMPORARY line to carry the chained cause — the failure is not our bug, our stack says
  nothing about it, and the adapter already knows the cause.
- Rejected: re-raising INTERNAL from the handler — the next reader "fixes" a handler that raises instead of answering;
  the error would go through `ServerErrorMiddleware`, which re-raises to the server after answering.
- Rejected: FastAPI's native telemetry logs instead of the middleware — they record only unhandled exceptions and
  validation failures, never a handled `AppError`, write no line per request, and need an OTLP log pipeline.
- Rejected: `BaseHTTPMiddleware` as the base — it runs the app in a separate task, so context bound deeper in the
  request (`user_id`) never reaches the line.
- Source: logging audit, 2026-11-02; `details` in the line — PR #197, 2026-11-03

## An incoming `traceparent` is accepted at the edge
- `ops/Caddyfile` passes `traceparent`/`tracestate` to the API, so a request's trace may start in the client.
- The client's sampled flag is ignored: the provider samples every request (`ALWAYS_ON`).
- Why: a frontend trace joins the backend's through this header. A client-chosen id only groups that client's own
  lines: the format is validated and our ids are not exposed.
- Rejected: stripping the headers in Caddy (proposed 2026-11-02) — closes front-to-back tracing for no real protection.
- Rejected: honouring the sampled flag (until 2026-11-02) — an unsampled span is not recorded, so a client's `-00`
  dropped `route` from the request log line.
- Revisit when: traces are exported — decide whether the client's sampled flag may switch tracing of its requests.
- Source: logging audit, 2026-11-02

## Integration tests run each in its own event loop; the Postgres schema is created synchronously
- The async engine is function-scoped (`db_engine` in `tests/integration/conftest.py`); the schema is built once
  per session by `alembic upgrade head` in a subprocess. `asyncio_default_fixture_loop_scope = "function"`: an async fixture wider
  than a function declares its `loop_scope` explicitly and hands out only data, never a loop-bound object
  (`media_storage_settings`).
- Why: an async psycopg connection is bound to the loop it was opened in; a shared loop lets a task leaked by one
  test live into the next.
- Rejected: building the schema with an async engine in a session-loop fixture, for symmetry with RustFS — the
  RustFS fixture is async because it reuses the dev stack's async `bootstrap_buckets`; Postgres has no such code.
- Rejected: one async engine per session with tests in the session loop — weaker isolation and two loop
  conventions in one suite, for a speed-up nobody measured.
- Revisit when: integration time becomes a bottleneck and a measurement shows engine setup is the cost.
- Source: integration harness review, 2026-11-02

## The one-shot steps before app and worker start are lines of `backend/bootstrap.sh`
- POSIX `sh`, one `step` line per idempotent step; the first failing step stops the rest. Its own log lines
  mimic the structlog JSON shape (`event`, `level`, `logger`, `timestamp`), so Alloy treats them like app lines.
- Why: a new step (a domain's config seed) must not touch the compose command, and a failure must name its
  step — a shell script does both with no app code.
- Rejected: a Python orchestrator `python -m app.bootstrap` — more code, and alembic run in-process calls
  `fileConfig` from `migrations/env.py`, which disables the loggers already configured; the language does not
  bring the one-shot container's lines into Loki either.
- Rejected: the gazetteer load as a bootstrap step — heavy and networked; a download failure would block migrations.
- Source: task #60, 2026-11-22

## A row version is an integer `version` column, only where a reader needs it
- Only tables whose events are projected, or whose screens need a 409 on a stale edit, get `version`.
  A write goes `WHERE version = <read>`; a miss raises `StaleRowVersionError`. It assumes one mutating
  entity method between the read and the write (`entity.version - 1` is the read version).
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
- Rejected: a shared id-minting function — the UUID version changes once in years; four direct calls are cheaper.
- Rejected: `uuid4` (until 2026-12-02) — random inserts into the primary-key index.
- Source: task #78, 2026-12-01

## A moment is an aware UTC `datetime`; in JSON it is ISO-8601 with an offset, an integer only where a protocol fixes it
- In the process: `dt.datetime.now(tz=dt.UTC)`, columns `DateTime(timezone=True)`; nothing creates a naive one. Events,
  task arguments and HTTP schemas carry it as ISO-8601 with an offset (pydantic `mode="json"` or `.isoformat()`); a
  reader that parses by hand rejects a value without one (`ChallengeExpiryWithoutTimezoneError`).
- An integer timestamp only where the format is not ours: JWT `iat`/`exp` (RFC 7519), the `timestamp` procrastinate
  passes to periodic tasks.
- Why: one form for every moment; an ISO string carries its unit and offset, an integer neither — the refresh cookie
  lived until 2083 because an absolute timestamp was read as seconds from now.
- Rejected: a Unix timestamp in our own payloads — seconds vs milliseconds or absolute vs relative goes wrong silently
  (cookie `expires`, until 2026-12-13).
- Rejected: a naive `datetime` assumed to be UTC — nothing on the wire says so, and comparing it with an aware one
  raises `TypeError`.
- Source: PR #281, PR #285, 2026-12-13

## Feeds page by keyset, tables with page numbers page by offset
- `app/shared/pagination/cursor/` for feeds, `offset/` (with `total`) for tables.
- Why: an operator table needs page numbers and a total; a feed needs stable "load more".
- Rejected: keyset for the accounts list (until 2026-11-27) — a cursor over a `NULLS LAST` column needs
  an `OR` that breaks the index range, and gives no page numbers.
- Source: PR #241, 2026-11-27

## Every name of a use case derives from its method name
- The route handler, `*Command`/`*Result`, the route's `*Request`/`*Response` (with `Admin` on an admin route,
  `admin.md`) and an outbound client's types follow the method; the rule is `dto.md`, the guard
  `tests/unit/shared/test_use_case_naming.py`.
- Why: a derived name needs no choice and a test checks it; the handler name is the `operationId` and the SDK function.
- Rejected: the output named for its data, the input for the method — a name chosen by taste drifts
  (`JourneysFeedResponse` beside `ListJourneysCommand`, `AccountsListRequest` beside `ListAccountsCommand`).
- Source: task #71, 2026-11-30

## A read is `get_` everywhere; `find_` belongs to repositories, `search_` to a text search
- Use case methods, route handlers and outbound client methods alike (`CitiesClientPort.get_city_locations`), a
  computed answer too (`get_journey_distance`).
- Why: one verb keeps one form in a router and in the SDK.
- Rejected: a domain verb for a computation that writes nothing (`estimate_journey_distance`, until 2026-12-01) —
  whether an answer is read or computed is decided case by case, the boundary the AIP split fails on too.
- Rejected: `get_` for one object, `list_` for a set (Google AIP) — the boundary is decided case by case (are journey
  years a set or an object?), and the router mixes verbs again.
- Rejected: nouns for route handlers — a change cannot be named by a noun, so a router keeps two forms; in the SDK
  `journeysMap()` reads as a field, not a request.
- Source: task #71, 2026-11-30; PR #256, 2026-12-01

## Each route and use case gets its own type; what several share by meaning lives in a `*Fields` base
- A field only one of them needs goes into its own class, never the base. Types that match by accident (the admin
  and the public media config) stay apart (`admin.md`).
- Why: a base change shows up in every subclass and in the `openapi.json` snapshot diff.
- Rejected: copies of identical schemas — they drift silently: a field added to `LoginResponse` and forgotten in
  `RefreshResponse` fails nothing.
- Rejected: one `*Response` for several routes (`TokenResponse`, until 2026-11-30) — a field one route needs leaks to
  the others, the same reason admin and public schemas never share.
- Source: task #71, 2026-11-30

## Work inside a use case's transaction stays in its body; a private service method never touches `self._uow`
- The rule is `use-case-helpers.md`, the guard `tests/unit/shared/test_use_case_helpers.py`. A decision over what the
  body read goes to `domain/`, a read that answers one question to one repository port method.
- Why: the transaction is state of the service, not a parameter, so nothing in a helper's signature says it runs
  inside the caller's block or depends on its locks (`_is_replay_forgiven`, proposed in the refresh-token reuse window).
- Rejected: only a read that depends on a lock the caller took stays in the body — applying it needs the very analysis
  the rule removes; a ban on `self._uow` is checked at a glance.
- Rejected: the helper takes the session or the unit of work as a parameter — `self._uow` stays reachable inside it,
  so the parameter enforces nothing; a typed version is a rewrite of every service.
- Rejected: `transaction()` yields the unit of work for helpers to take — two spellings of one object in one class.
- Rejected: a private method with a `transaction()` of its own — it hides a transaction boundary, and a commit, from
  the body's reader; work that needs its own transaction is a use case.
- Source: task #106, 2026-12-18

## `transaction()` refuses to open while another block is open on the same session
- It raises `NestedTransactionError`; the flag lives in `session.info` under the `BaseUnitOfWork` key. A partial
  rollback becomes a `savepoint()` on the unit of work when first needed; an independent write uses another session.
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

## An index or constraint name spelled out in `__table_args__` is a `Final[str]` class attribute of its model
- The rule is `orm-models.md`. Code that recognises the object by name reads the attribute
  (`UserCredentials.EMAIL_LOWER_INDEX_NAME` in the unique violation `insert_user_credentials` turns into a domain error).
- Why: the reader reaches the name through the model it already imports, and every model has the same shape, so the
  attribute where code reads it does not look like an accident.
- Rejected: a module-level constant beside the model — the call site reads a loose name imported from the model's
  module instead of the model's own, and identical suffixes of two models lose their owner.
- Rejected: the string literal in the reading code, guarded by an integration test only — two copies of one name.
- Rejected: the attribute only on models whose names code reads — one model with a pattern no other has reads as
  accidental.
- Source: PR #295, 2026-12-18
