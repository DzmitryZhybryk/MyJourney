---
paths:
  - "backend/app/**"
---
# Extracting part of a use case

A use case's body stays inline. A block leaves it on one of two grounds only:

- **The same knowledge in two or more places**, so the copies must change together
  (`JourneyService._find_route_points`). Extract every repeated block longer than one line; a
  repeated single line only when it is a rule of the domain (a normalisation, a formula, a
  threshold), and then into `domain/`. Copies that only look alike and change for different
  reasons stay apart: a helper that grows a flag or an `if` on its caller has merged two of those —
  inline it back.
- **A block used once that makes its own decision**: it branches, raises or computes, it is more
  than a couple of lines, and its name says what the code alone does not
  (`RefreshTokenEntity.is_replay_forgivable`). This one is allowed, not required.

Not grounds, whatever the size of the block:

| The thought | The answer |
|---|---|
| "It's ten lines" | Lines are formatting. One call — a constructor, a field-by-field mapping, a log line — decides nothing and stays inline however long; an `if` around one such call is still one step |
| "It gets a name" | Only a name that adds something and is true of everything the helper does. `_build_city_location` restates `CityLocation(...)`; `_find_unverified_credentials` names a search the code does not make — it finds by id, then checks. `_build_*`, `_make_*`, `_prepare_*`, `_process_*`, `_handle_*` are names of the first kind |
| "A test can call it directly" | Tests go through the use case; a test is never the second caller |
| "The same `find` → `if None: raise` again" | That pair, with the entity guard after it (`ensure_not_deleted()`), is the shape of every lookup, not knowledge, and stays inline however often it repeats; the knowledge lives in the guard |
| "Two use cases fill the same fields into their results" | Each builds its own `*Result` inline; the shared set is their `*Fields` base (`dto.md`), and fields without defaults make the type checker catch a missed one |

The body keeps the transaction and everything inside it — `uow.transaction()`, `commit()`, reads,
locks, writes and deferred tasks — so a reader sees everything the use case reads and changes
without leaving it. **A private method of a service never touches `self._uow`**: nothing in its
signature would say it runs inside the caller's block. The ban is total, not only for reads that
depend on a lock, and handing the session or unit of work to a helper is no way around it. One that
calls code with a block of its own is called outside the block (`layers.md`); work that needs its
own transaction is a use case. A
check with an error of its own
(`ensure_not_verified` → `EmailAlreadyVerifiedError`) is a step of the use case and stays in the
body.

Where the block goes — the first row that fits:

| The block | Goes to |
|---|---|
| Builds an event for other modules | the domain's outbox repository in `infra` |
| Reads only the data of domain objects | a method of their type in `domain/` (`GeoPoint.distance_km_to`) |
| Reads the store to answer one question, inside the transaction | one method of the repository port (`SortKeyRepositoryPort.find_move_bounds`) |
| Needs the service's dependencies other than the unit of work; one service uses it | a private method of that service |
| Has dependencies of its own; several services use it | a collaborator in `services/` (`layers.md`, `TokenIssuer`) |
| Has no dependencies; one module uses it | a private module-level function in that module |
| Has no dependencies; several services of one domain use it | a module in `services/` |
| Has no dependencies; several domains use it | `shared/utils` |
