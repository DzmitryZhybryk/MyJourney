# Domains: keeping them separable

## No foreign keys between domains
- A column that points into another domain (`journeys.user_id`, the city ids from geo) is a plain
  uuid. Foreign keys stay inside one domain (auth → `user_credentials`).
- The receiving domain checks a foreign id through the other domain's client before writing it
  (`journeys.unknown_city`).
- Why: every domain must be extractable into its own service and database without a redesign.
- Rejected: foreign keys across domains — they tie two domains' tables to one database.
- Source: journeys design; auth and users already followed it

## PUT answers 204 with no body; PATCH answers with the changed resource
- A client that needs the state after a PUT reads it again (`GET`).
- Why: why not recorded — it is the pattern the routes already followed (`PUT /v1/journeys/{id}/`,
  `PATCH /v1/users/me/`); the owner made it the rule.
- Rejected: a PUT returning the saved resource.
- Source: #51, 2026-11-21

## A domain tells others about a change by an event on the task bus
- The publisher is a facade over `TaskBusPort` and enqueues one task per subscriber in the writer's
  transaction; only the composition root (`app/composition/events.py`) knows the subscribers.
- Why: the writer must not know its readers, and the event must commit or roll back with the change.
- Rejected: a synchronous call in the writer's transaction — the writer would know every reader.
- Revisit when: events move to Kafka behind the same ports (next entry), decided 2026-12-22.
- Source: PR #241, 2026-11-23

## The event broker is Apache Kafka, one node
- Why: it is a log, not a queue. An event stays after it is read, so a new subscriber starts from the
  beginning of a topic and a projection can be rebuilt by rereading it; compaction keeps the last event per
  key, and our events carry the full public state. The owner also wants the industry standard.
- Rejected: Redpanda — same protocol and clients, but the memory it saves is not worth leaving the industry
  standard, and its licence is not open source.
- Rejected: RabbitMQ — a queue, and procrastinate already is one, inside the writer's transaction. A new
  subscriber sees no past messages; RabbitMQ Streams retain by size and age, not the last event per key.
- Source: PR #322, 2026-12-24

## An event carries the aggregate's public state, not a bare notification
- When the source table has a row version, the event carries it; the subscriber then skips a snapshot
  not newer than the one it holds, so events may arrive late, twice or out of order. Not every table
  needs a version (backend.md).
- Why: the subscriber builds its copy without calling back the source domain.
- Rejected: a thin "account X changed" notification — every subscriber would call the source.
- Source: PR #241, 2026-11-23

## A domain publishes only through its own `<Domain>EventPublisherPort`; its `infra` builds the event from the entity
- One port per domain, one method per event taking the entity (`publish_account_changed`). A use case never
  builds an event or holds the shared `EventPublisherPort`.
- Why: every path that changes an aggregate publishes the same snapshot. Copies built in each use case drift: a
  field with a default added to one copy, the other publishes the default under a newer version and the
  subscriber overwrites the right value. The contract also stays out of `application`.
- Rejected: `to_<event>()` on the entity — the domain would know a cross-module contract.
- Rejected: a mapping function in `services/` — the service keeps the generic `publish` and can bypass it.
- Rejected: a port per aggregate or per event — a domain's outgoing events are one boundary, like a client port.
- Revisit when: one domain publishes events of many aggregates — split its port by aggregate.
- Source: PR #257, 2026-12-01

## A use case sends tasks, events and signals through three separate ports
- `TaskBusPort`: "do this", a task of the use case's own domain. `<Domain>EventPublisherPort`: "this happened",
  for other domains, recipients chosen in `app/composition/events.py`. `BrowserChannelPublisherPort`:
  "refresh", for the browser tabs of a user the use case names (`realtime.md`).
- All three defer procrastinate jobs in the use case's transaction.
- Why: a letter, an event and a signal change for different reasons, and a test replaces each port on its own.
- Rejected: one outbox per domain (`AuthOutbox`) over all three — tried in code and rolled back: unrelated
  messages pile up in one class.
- Rejected: `TaskBusPort` alone, the use case deferring shared tasks itself — every domain would hold another
  module's task name and wire format, and a publisher would name its subscribers.
- Rejected: a delivery service or `notifications` sending on behalf of other domains — after the split a gateway
  and a point of failure in front of Centrifugo, with an outbox still needed in every caller.
- Revisit when: events move to a message broker.
- Source: PR #301, 2026-12-22

## Each domain's tables live in a Postgres schema named after the domain; `public` holds only what libraries install there
- Every model inherits its domain's abstract base model (`AuthBaseDBModel`, …), which carries the domain's
  own `MetaData` from `domain_metadata`. `BaseDBModel.__init_subclass__` raises `TypeError` at import when a
  concrete model's schema differs from the domain in its module path. `public` keeps `alembic_version`, the
  `procrastinate_*` objects and the `pg_trgm` and `unaccent` extensions. A domain whose objects call an
  extension (`geo.f_unaccent` → `unaccent`) needs it created on the target before its `pg_dump -n` restores.
- Why: a domain's schema is the part of the database it takes along when extracted (`pg_dump -n <domain>`),
  and a `MetaData` per domain makes a string foreign key into another domain fail at the first schema build,
  so "no foreign keys between domains" holds by construction, not by review.
- Rejected: one `core` schema for every domain (until 2026-11-29) — extraction gained nothing over `public`;
  a domain's tables were still picked by name.
- Rejected: a schema per domain in `__table_args__` over one shared `MetaData` — a foreign key across
  domains still resolves and builds.
- Rejected: `BaseDBModel` picking the domain's `MetaData` from the module path, with no domain base — the
  owner wants every model to visibly inherit a named base of its domain.
- Rejected: `alembic_version` in a named schema — alembic creates it before the first migration, so `env.py`
  would create the schema and a downgrade could not drop it; the table belongs to no domain.
- Rejected: procrastinate in its own schema — its SQL is unqualified, so every connection touching
  the queue (its pool and SQLAlchemy sessions for atomic defer) needs `search_path`; the gain is an empty `public`.
- Rejected: one service schema (`infra`) for both — `public` renamed, with both costs.
- Source: PR #253, 2026-11-29
