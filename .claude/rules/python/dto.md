---
paths:
  - "backend/app/**"
---
# DTO conventions for layered Python services

> Stated in terms of boundaries, so it fits any layered service. Pairs with `layers.md` (layers,
> ports); where a value is validated — `validation.md`. Where a project already has its own answer,
> the project wins.

## Naming by boundary

| Boundary | Inbound | Outbound |
|---|---|---|
| our transport surface (HTTP handlers, consumers) | `*Request` | `*Response` |
| the use case (application service method) | `*Command`, or `*Metadata` for ambient request data | `*Result` |
| a call we make out (client to another service) | `*Request` | `*Response` |
| domain | no suffix | no suffix |

`*Request`/`*Response` repeat on two boundaries on purpose — the import path states the
direction, so there is no ambiguity.

**The suffix marks the type that *is* the boundary** — on every boundary in the table: the
direct parameter or return value of the use case (`*Command`/`*Result`), the request body or
response model of a handler (`*Request`/`*Response`), the argument or return value of an
outbound call. Types nested inside it are named for what they are (`CitySearchItem`,
`MapCityVisit`, `IssuedRefreshToken`), not `*ResultItem` or `*ItemResponse`. A suffix on every
nested type stops carrying information: `MapCityResponse` inside `GetJourneysMapResponse` reads
as a second endpoint's response.

## One name per use case

Every name in the chain is the use case method's name: as is for the route handler, in PascalCase
with the role suffix for the types.

| Method | Command | Result | Route handler | Request | Response |
|---|---|---|---|---|---|
| `get_journeys` | `GetJourneysCommand` | `GetJourneysResult` | `get_journeys` | `GetJourneysRequest` | `GetJourneysResponse` |

An outbound client's types follow its own method (`create_user` → `CreateUserRequest`). Methods are
verbs: a read is `get_` (a computed answer too), `find_` belongs to repositories, `search_` to a text
search.

Each method and handler gets types of its own, even when two carry the same fields
(`LoginResponse`, `RefreshResponse`). When they carry the same thing (a session's tokens), the
shared fields live in one base named for it with `*Fields` (`AccessTokenFields`); a field only one
of them needs goes into its own class.

| The thought | The answer |
|---|---|
| "Name the output for the data it holds" | A name chosen by taste drifts — `JourneysFeedResponse` beside `ListJourneysCommand`. A derived one needs no choice, and a test can check it |
| "The fields match — share the type, or copy it" | A shared type leaks a field added for one caller; copies drift silently. A base change shows up in every subclass |
| "`list_` for a set, or a domain verb for a computation" | Each such boundary is decided case by case and a router ends up mixing verbs: a read is `get_` |

## One parameter, one role

A use case takes every value in one of four roles, and the role is decided by **where the value
arrived in the request** — never by what it seems to mean:

| Role | Arrives in | Parameter |
|---|---|---|
| **actor** — who is calling | `Authorization` header, auth cookie | plain: `user_id: UUID`, `refresh_secret: str` |
| **target** — which stored record is acted on | path | plain: `journey_id: UUID` |
| **payload** — what the action carries | body, query | one `*Command` |
| **metadata** — ambient request data | headers, connection | one `*Metadata` |

One parameter holds one role. `update_journey(*, user_id, journey_id, command)` says by its shape
that only what is inside `command` changes; `UpdateJourneyCommand(user_id, journey_id, origin, …)`
leaves the reader guessing whether the ids are being changed too.

- **Payload is always a command, even with one field** (`VerifyEmailCommand(code)`). A loose
  `code: str` next to `user_id: UUID` is exactly the ambiguity the roles exist to remove. No
  payload — no command: `delete_journey(*, user_id, journey_id)`, `logout(refresh_secret)`.
- **A secret is classified by its channel, like everything else.** A password or a one-time code
  in the body is payload and sits in the command; a refresh secret from the auth cookie is actor
  and stays a plain parameter. Asking "is it a credential?" gives the wrong answer both ways.
- **An id in the body is payload.** `CreateUserCommand.user_id` is the id of the record being
  created, arriving in the body of an inter-domain request — it stays in the command. The actor
  is whoever the token says.
- **The output is always a `*Result`, even with one field** (`MoveJourneyResult`).

## Port parameters: the key stays loose, the rest is grouped

The same idea at the outbound boundary. A port method (repository, client) takes:

- **the key named in the method** (`_by_user_id`, `_by_id_and_user_id`) as plain arguments;
- **everything else grouped by role** into a frozen dataclass, from a closed vocabulary:

| Type | What it is | Example |
|---|---|---|
| `*Scope` | the set of rows the operation works within; required | `JourneyOrderScope(user_id, traveled_year)` |
| `*Filters` | an optional narrowing of a list, chosen by the caller | `JourneyFilters(year_from, year_to, transport_types)` |
| `*Request` | what we send to another domain or service | `CreateUserRequest` |
| `*PageQuery` | paging, from the shared layer; one per kind | `CursorPageQuery`, `OffsetPageQuery` |

`*Params`, `*Criteria`, `*Args` and `*Context` are not in the vocabulary: a bag named for its
shape says nothing about its role, and a second synonym for `*Filters` is where two conventions
start.

**Three loose values are the signal.** When a method takes three or more values that are neither
the key nor an already-grouped object, a concept is hiding in the signature — name it. The count
is a smell, not a quota: `find_journeys_page_by_user_id(user_id, page, filters)` has zero loose
values and is right as it is, while `create_user(user_id, display_name, consent, accepted_at)`
hides a `CreateUserRequest`.

- A single value is not wrapped.
- A port object never mirrors a `*Command` field for field — pass the key and the command's
  already-grouped parts instead.
- A `*Scope` or `*Filters` may itself be a field of a `*Command` (`GetJourneysCommand.filters`),
  the way a domain VO is: the use case hands it straight to the port.

## One type per boundary, even when the fields match

A type never crosses two boundaries: the transport schema does not reach the service, the
command does not reach the wire. When an outbound client sends exactly the fields the target's
own command declares, **still declare your own type** on the caller's side. It pins the set of
fields you actually send, and it is what lets the callee's schema change without reaching into
your code — the same property you would need the day that call becomes a network hop.

The cost is a mapping function per boundary. That is the price of the boundary, not an
accident of it — if the duplication feels wasteful, the question to ask is whether the boundary
should exist, not whether to share the type across it.

## pydantic vs dataclass

> Pydantic only when there is something to validate or carry semantically. Otherwise
> `@dataclass(frozen=True, slots=True)`.

"Something to validate or carry" means: semantic types (`EmailStr`, `SecretStr`, `HttpUrl`,
custom validators), parsing from an untrusted source (HTTP body, external API, queue), or
participation in OpenAPI.

Applies to **transport objects only**. Not to transport schemas (always pydantic — it is the
system boundary), not to entities or value objects (they carry behavior and invariants, so they
are plain classes), not to storage (a JSON column is a `dict` the repository maps by hand).

## Immutable by default

Transport objects are frozen: `@dataclass(frozen=True, slots=True)` or
`model_config = ConfigDict(frozen=True)`. Outbound HTTP response schemas are frozen the same way.

**A collection's type is chosen by what the data means**, on every outbound type — application
DTOs, read models, port and repository return types, and response schemas:

| The data is | Type |
|---|---|
| an ordered sequence nobody changes after building it | `tuple[T, ...]` |
| a set of distinct values whose order means nothing | `frozenset[T]` |
| ordered **and** distinct (years ascending, ranked ids) | `tuple[T, ...]` — Python has no ordered set; the source guarantees uniqueness (`DISTINCT`, a `set` before sorting) and the docstring states it |
| being built right now, inside one function | `list[T]` — local only, converted before it leaves |

`list` in a signature or a field is the type that needs a reason. Whether it would serialize the
same is not the question — `tuple` and `list` render as the same JSON array, and that is exactly
why the choice costs the contract nothing.

| The reason it gets skipped | Why it still applies |
|---|---|
| "The neighbouring schemas all use `list`" | Neighbours written by habit are not a convention. Change the module you are in, not only the new line |
| "It's serialized immediately, nobody can mutate it" | The type also documents meaning — `frozenset` says "no order, no repeats" where `list` says nothing |
| "`set` guarantees uniqueness, use it for ordered data" | A set drops the order; serialization then follows hash iteration order, which is not a contract |

Two exceptions, both narrow:

- **Inbound transport schemas** need not be frozen — the framework constructs them and they die
  with the handler
- A **mutable local accumulator** (built during a fold, converted to a frozen type before it is
  returned) is legitimate — but say so in its docstring, since a non-frozen transport object
  otherwise reads as an oversight

## Wire casing in exactly one place

If the wire format differs from Python's casing, declare it **once** in a base model at the
transport boundary (`alias_generator`) and let every schema inherit. Everything inward of that
base stays `snake_case` — DTOs, domain, storage. One class is the entire answer to "how is this
serialized", and adding a schema requires no decision.

## Who owns the mapping

The adapter that owns the **outer** type owns the conversion — the transport layer builds the
command and renders the result. The use case never imports a transport schema; that import
direction is what keeps the application layer reusable behind a second transport.

The two directions do not look alike, and should not:

- **Inbound** — pass actor and target as plain arguments taken from the token and the path, and
  construct the command explicitly, field by field, from the body and query only. It is the
  checkpoint where a renamed or newly added transport field must be consciously admitted inward
- **Outbound** — one line: `Response.model_validate(result_item, from_attributes=True)`. There is
  nothing to guard, and a hand-written mapper here is just a place for a field to go missing
