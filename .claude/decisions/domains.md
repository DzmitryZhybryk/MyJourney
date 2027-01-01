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

## A domain tells others about a change by an event: a row in its own outbox table, carried to the readers by Kafka
- The use case writes the row in its transaction; the events process sends it and calls the readers' handlers.
  A domain declares its topics and subscriptions itself (`infra/events/`); `app/composition/events.py` only lists
  the domains.
- Why: the writer must not know its readers, and the event must commit or roll back with the change.
- Rejected: one procrastinate task per subscriber (until 2026-12-24) — the queue doubled as a broker: the
  composition root mapped every event to its readers' tasks, and a new reader saw no past events.
- Rejected: sending to Kafka from the use case, before or after `commit()` — a rollback leaves an event of a change
  that never happened, a crash after the commit loses the event.
- Rejected: topics and subscriptions declared in `composition` — they would not leave with their domain.
- Rejected: a synchronous call in the writer's transaction — the writer would know every reader.
- Source: PR #241, 2026-11-23; PR #325, 2026-12-25

## The event broker is Apache Kafka, one node
- Why: it is a log, not a queue. An event stays after it is read, so a new subscriber starts from the
  beginning of a topic and a projection can be rebuilt by rereading it; compaction keeps the last event per
  key, and our events carry the full public state. The owner also wants the industry standard.
- Rejected: Redpanda — same protocol and clients, but the memory it saves is not worth leaving the industry
  standard, and its licence is not open source.
- Rejected: RabbitMQ — a queue, and procrastinate already is one, inside the writer's transaction. A new
  subscriber sees no past messages; RabbitMQ Streams retain by size and age, not the last event per key.
- Source: PR #322, 2026-12-24

## Only the events process (`app/entrypoints/event_worker.py`) connects to Kafka; the API and the procrastinate worker never do
- One process sends from every outbox and runs every consumer group. A failure of any of them stops it, and Docker
  restarts it.
- The process only sends and reads. Sent rows are deleted by the publishing domain: a nightly task calls its
  `CleanupService`, the retention comes from the domain's config (`config.md`). An unsent row is never deleted.
- Why: with Kafka down registration and role changes still work, and events wait in the outbox. The retention is the
  domain's setting, which `shared` cannot read; cleanup is looked for in the domain and leaves with it.
- Rejected: consumers inside the API process, as in an earlier project — reading shares the CPU with user requests,
  and every API restart disconnects the consumers and reassigns the partitions.
- Rejected: consumers in the procrastinate worker — photo processing will run there, and running out of memory or a
  long task would stop the events too.
- Rejected: separate processes for sending and for reading — a second container and its memory for independent
  restarts; the split is easy to make later, and a second instance of the same process already shares the partitions.
- Rejected: the sender deleting the rows it sent (until 2027-01-01) — less code, but one retention for all domains,
  fixed in code.
- Rejected: one shared cleanup task over every outbox table, or a domain task calling a shared function past its
  service — the first cannot know a domain's retention, the second is a second way to clean up.
- Rejected: the cleanup schedule as a setting — the retention decides the table's size, and procrastinate reads the
  schedule only when its process starts.
- Revisit when: one consumer group is much heavier or fails more often than the rest, or a reading failure stopped
  the sending.
- Source: PR #325, 2026-12-24; PR #344, 2027-01-01

## Each event has its own topic, named after the event, keyed by the aggregate id and compacted
- `auth.account_changed`, key `user_id`. The publishing domain declares the topic in `infra/events/`; the event class
  has a `name` and a `key` and knows nothing about Kafka. The events process creates the topics on start.
- Why: a topic belongs to one publisher, and the last snapshot per key is all a new reader needs.
- Compaction fits snapshots. A topic of facts ("account registered") chooses its own retention.
- Rejected: one topic for all events — the events have different owners and need no order between them, and compaction
  by `user_id` would let one event erase another.
- Rejected: retention by time (3 or 14 days) for snapshots — a reader that was down longer loses events for good, and
  a new reader or a rebuild needs every source to publish again. The price of compaction: the email stays in Kafka.
- Rejected: the topic as a field of the event class — the API builds events and does not know Kafka.
- Source: PR #325, 2026-12-25

## A consumer reacts to a failure by its cause; what it cannot handle waits in the group's own `<group>.dlq`
- The database is unavailable: retry without limit. The message does not parse: park it at once. Anything else: five
  attempts, then park. Reading goes on after a parked message.
- `make events-redrive group=<group>` runs the group's handler on parked messages. A handler must survive a repeat and
  a stale snapshot, for a parked message is applied after newer ones.
- Why: a database outage is not the message's fault, and must not fill the DLQ; one bad message must not stop the rest.
- Rejected: redrive back into the source topic — an old snapshot becomes the last one of its key, and compaction
  deletes the newer one.
- Rejected: the same five attempts for every failure — a Postgres outage longer than a minute parks healthy events, to
  be returned by hand.
- Rejected: never parking — one broken event stops its whole partition until a fix is deployed.
- Source: PR #325, 2026-12-26

## An event carries the aggregate's public state, not a bare notification
- When the source table has a row version, the event carries it; the subscriber then skips a snapshot
  not newer than the one it holds, so events may arrive late, twice or out of order. Not every table
  needs a version (backend.md).
- Why: the subscriber builds its copy without calling back the source domain.
- Rejected: a thin "account X changed" notification — every subscriber would call the source.
- Source: PR #241, 2026-11-23

## An event is written only through the outbox repository of the domain's unit of work, which builds it from the entity
- One `<Domain>OutboxEventRepositoryPort` per domain, one method per event taking the entity
  (`uow.outbox_event_repository.insert_account_changed`). A use case never builds an event; `application` and `domain`
  import neither the domain's `contracts/` nor `app.shared.outbox`.
- Why: every path that changes an aggregate publishes the same snapshot. Copies built in each use case drift: a
  field with a default added to one copy, the other publishes the default under a newer version and the
  subscriber overwrites the right value. The contract also stays out of `application`.
- Rejected: a `<Domain>EventPublisherPort` beside the unit of work (until 2026-12-24) — over an outbox table it is
  a repository that has to be handed the session by hand.
- Rejected: a shared outbox port that the domains inherit — its generic `insert` lets a use case build the event.
- Rejected: `to_<event>()` on the entity — the domain would know a cross-module contract.
- Rejected: a mapping function in `services/` — the service keeps a generic insert and can bypass it.
- Rejected: a port per aggregate or per event — a domain's outgoing events are one boundary, like a client port.
- Revisit when: one domain publishes events of many aggregates — split its port by aggregate.
- Source: PR #257, 2026-12-01; PR #325, 2026-12-26

## A use case sends tasks, events and signals through three separate ports
- `TaskBusPort`: "do this", a task of the use case's own domain. `<Domain>OutboxEventRepositoryPort`: "this happened",
  for other domains, which subscribe themselves. `<Domain>OutboxBrowserMessageRepositoryPort`: "refresh", for the
  browser tabs of a user the use case names (`realtime.md`).
- All three commit with the use case's transaction: a task as a procrastinate job, an event and a signal each as a row
  in an outbox table of its own.
- Why: a letter, an event and a signal change for different reasons, and a test replaces each port on its own.
- Rejected: one outbox per domain (`AuthOutbox`) over all three — tried in code and rolled back: unrelated
  messages pile up in one class.
- Rejected: one outbox table for events and signals — their failures are handled differently.
- Rejected: `TaskBusPort` alone, the use case deferring shared tasks itself — every domain would hold another
  module's task name and wire format, and a publisher would name its subscribers.
- Rejected: a delivery service or `notifications` sending on behalf of other domains — after the split a gateway
  and a point of failure in front of Centrifugo, with an outbox still needed in every caller.
- Source: PR #301, 2026-12-22; PR #325, 2026-12-24; signals through the outbox (#113), 2026-12-28

## What leaves through a domain's outbox table lives in `shared/outbox/`; of the domains only `infra` imports it
- `events/` and `browser_messages/`, each with the base model, the repository and the sender; `loop.py`, the retry loop
  both senders run. It is a tach module of its own: it uses the verticals in `shared/infra/`, and none of them imports
  it. Email and tasks stay out.
- Why: the two outboxes are one mechanism. Spread over four packages, two of which imported each other, neither the
  mechanism nor its direction of dependency was visible, and nothing stopped a new import back.
- Rejected: `transport/` holding Kafka and Centrifugo — the name fits email too, Kafka stores and rereads events rather
  than only delivering them, and `Transport` already names ports.
- Rejected: `messaging/` — too broad: email, notifications, chat.
- Rejected: `kafka/` and `centrifugo/` inside `outbox/` — most of `kafka/` is about reading, and a message can go to
  Centrifugo past the table.
- Rejected: two packages named `events`, one for the contracts and one for the sending — they get confused.
- Source: PR #331, 2026-12-28

## The shapes a domain exchanges live in its `contracts/`, one file per channel
- `http.py`, `admin.py`, requests and responses alike; `browser_messages.py`, messages to browser tabs, today only
  signals (`realtime.md`); `published_events.py` and `consumed_events.py`, events between domains. `presentation`
  imports only the HTTP files, `infra` only the messages and events, `application` and `domain` none; each file is a
  tach module of its own.
- A third party's format stays in `infra` beside its client, a port's types in `application/ports/`.
- A shape sent over two channels keeps its common fields in a file of its own, holding only what every recipient
  may see: the HTTP schema inherits them, the browser message nests them beside `type`.
- Why: one place answers "what does this domain exchange", and neither adapter depends on the other.
- Rejected: only what the domain sends goes there, HTTP schemas stay in `presentation/` — two places for schemas.
- Rejected: `internal/` and `external/` inside `contracts/` — unclear whether they mean direction or counterpart.
- Rejected: one class for HTTP and Centrifugo, or two unrelated ones — envelopes differ; copies drift.
- Rejected: one tach module per folder with `[[interfaces]]` — imports between the files went unseen.
- Source: PR #334, 2026-12-30

## The publisher of an event and each of its readers declare their own class; a test keeps them compatible
- `Published…Event` holds everything the domain sends, `Consumed…Event` only the fields its reader needs.
- `test_event_compatibility.py` compares the classes and has each reader parse a sample of every message shape
  still in the topic. Each half catches what the other cannot: a misspelled field with a default; an old message
  without a new required field.
- Why: with a shared class, after the split a field one reader needs means a new library release for the publisher
  and every reader, and a field the publisher drops breaks readers that never used it.
- Rejected: one class in `shared/` for both sides (until 2026-12-30) — the reasons above.
- Rejected: two classes without the test — the type checker does not see them diverge, and messages pile up in the DLQ.
- Revisit when: a domain moves to its own service — the publisher then ships the event's JSON schema and each reader
  checks against it in its own CI.
- Source: PR #335, 2026-12-28, 2026-12-30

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
