---
paths:
  - "backend/tests/**"
  - "backend/pyproject.toml"
  - "backend/Makefile"
---

# Backend tests: layout, markers, fixtures, run targets

Where things live. How a test is written — `testing.md`. Commands run from `backend/`.

## Pyramid

Two orthogonal axes: **level** (speed and dependencies) and **domain** (mirror of `app/`).

| Level | Touches I/O? | Covers |
|---|---|---|
| **unit** | no | domain entities and VOs, application services on fakes, pure helpers, crypto/jwt roundtrips, adapters of external clients with the transport stubbed (`AioStubber` for S3) |
| **integration** | real Postgres, Kafka, Centrifugo, S3 emulator | repositories, UoW, SQL, `FOR UPDATE` locks, unique constraints, migrations; what only a real store shows — signature enforcement, bucket policy, CORS |
| **api** | ASGI app | routes, wiring, `resolve_http_status`, cookies, error envelope |

Most of the value is in `unit/`; keep integration and api thin.

A test container takes its image from the `stack_image` fixture, which reads it from the compose files in
`ops/`: `stack_image("postgres")`. Test code never holds an image version: Dependabot bumps only compose, so a
copy goes stale and the tests check a version the stack no longer runs. CI skips integration tests on a PR into
`dev`: after bumping an image they use, run `make test-integration`.

## Layout

Top level by level, then mirror `app/<domain>/<layer>`: `tests/<level>/<domain>/<layer>/test_*.py`.
Shared pieces: `tests/conftest.py`, `tests/fakes/`, `tests/builders.py`. Read the tree for the
current domains instead of assuming.

- **One unit under test per file, the file named after it**: the class (`JourneyService` →
  `test_journey_service.py`) or, for a module of functions, the module (`rows.py` → `test_rows.py`).
  A file over the size ceiling splits by behaviour: `test_auth_service_refresh_replay.py`.
- A package that groups a layer **by kind** (`services/`, `entities/`, `value_objects/`,
  `repositories/`, `clients/`) is not mirrored — its tests sit in the layer folder. A **thematic**
  subpackage (`infra/datasets/`) is mirrored.
- Code outside `app/` (`devtools/`) is tested under its domain: `tests/<level>/<domain>/devtools/`.
- Every domain UoW has one integration test of its wiring; the transaction model is tested once, in `shared`.

## Markers

Applied **automatically from the path** by `pytest_collection_modifyitems` in `tests/conftest.py`;
never hand-tag. Level and domain compose: `-m unit`, `-m users`, `-m "unit and users"`. A new level
or domain must be registered in `pyproject.toml` `markers`, the conftest tuples (`--strict-markers`
rejects unregistered ones) and, for a domain, a `test-<domain>` target in `backend/Makefile` — `make`
fails on an unknown target, so a missing one shows up as an error, not a green run.

The same hook caps each test's time by level (`_LEVEL_TIMEOUTS`, pytest-timeout). A test that hits the
cap is analysed first: a cause in the test or the code under it is fixed there; an objective one that
only a workaround would remove (a spawned process, a legitimate import) raises the cap a small step —
`@pytest.mark.timeout` when one test is slow, the level's value when the level has grown — with the
cause next to the new value. `--durations=5` lists the slowest tests in every run, CI included.

## Where a fixture lives

Add to the existing conftests; do not invent new layers. Use the narrowest one that reaches every
consumer:

- `tests/conftest.py` — suite-wide setup (env bootstrap, the marker hook) and fixtures reused
  across **levels**.
- `tests/unit/conftest.py` — cross-domain, **unit-only** fixtures: stateless infra built with an
  explicit test config that bypasses `settings` (`access_token_verifier` on a test key pair).
  api and integration cannot reuse these, since the app decodes with `settings`. Also a service on
  fakes that another domain's tests need.
- `tests/unit/<domain>/conftest.py` — the domain's service-under-test wired on fakes.
- `tests/api/<domain>/conftest.py` — `router` (a wrapper with the production sub-prefixes),
  `router_prefix` (`/v1`), `dependency_overrides` of leaf dependencies only, never a service.

A fixture needed from another domain is **promoted up** to the right shared level, never copied.
Fixtures always live in a `conftest.py`, never inline in a `test_*.py` — even one used by a single
file: put it in a `conftest.py` in that file's own directory.

## Integration data

- **Seed** with a builder and `commit()`; an FK parent through its `seed_*` fixture. `sa.insert` only for a
  row the app cannot write (a config of an old shape).
- **Check a write from a new session** (`session_factory()`): the writing session answers from its identity
  map, so a value that never reached the database looks saved.

## Coverage

Gate 90% (`make coverage`, run by the pre-commit hook). Rough targets: domain ~90%, application
~80%; do not chase 100% on infra and presentation at the unit level.

## Run targets

Beyond CLAUDE.md's commands: `make test-unit` / `test-api`, `make test-<domain>`, and an
intersection `uv run pytest -m "unit and users"`. Integration stays out of `make check` on purpose.
