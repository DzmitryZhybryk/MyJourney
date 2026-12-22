# Decision records

One file per area in `.claude/decisions/`. Before changing an area below or proposing an
alternative, read its file: the alternative may already be rejected.

| File | Questions it answers |
|---|---|
| `accounts.md` | who stores email, username, profile; what a token without an account gets; how registration spans auth and users; where preferences live; one-time codes: resend, storage, lockout; access and the first admin; role and plan outside auth; role changes: who, into which, sessions; logins: what replay or logout ends, when a replay is forgiven, where expiry lives |
| `permissions.md` | how a route checks a permission; how one is named; what `user` gets; what a missing one answers; when the token is not enough; how a token is signed |
| `admin.md` | where admin routes live; admin schemas and names; whose rows an admin route may read; the SPA admin |
| `backoffice.md` | where a cross-domain operator screen reads; what `backoffice` may call; how a projection screen edits |
| `config.md` | how a domain stores, seeds, edits config |
| `realtime.md` | how the backend reaches the browser and a person; message kinds; channel owners; who sends a signal; when a tab refreshes for its connection; allowed origins |
| `domains.md` | whether tables of different domains may reference each other; where an HTTP status is decided; what PUT and PATCH answer; how others learn of a change; what an event carries; who builds an event; which port a task, an event or a signal goes through; which Postgres schema a table goes into |
| `geo.md` | how a city differs from a place; what a journey stores about a city and where names come from; how gazetteer names are stored per language; where gazetteer data comes from and what a provider must allow |
| `journeys.md` | what one journey record represents; what date a journey carries |
| `media.md` | how code reaches each media bucket; which S3 emulator is used; where bucket setup lives; what counts as a missing object; how the S3 adapter is tested; the media config shape |
| `scripts.md` | where scripts live and what they may import |
| `frontend.md` | where icons come from; how in-place edits are marked; where dev Vite runs; how tabs and logout queue for refresh; who may call `/refresh/`; Vitest isolation; e2e browsers |
| `backend.md` | how the process reads its settings; who may build `Settings`; where the backend version comes from; what in `openapi.json` counts as a contract change, and whether its snapshot carries the version; what the exception tree branches on; where a broken own assumption goes; who classifies an external failure and who retries it; which failures a background task retries; how a task honours a dependency's retry delay; what a server-fault response carries; when a 503 carries `Retry-After`; how the log lines of one request are joined; how a handled error reaches the request log line; whether the edge accepts an incoming trace context; how integration tests get their event loop and schema; where the one-shot steps before app start live; which tables carry a row version; how an entity id is minted; time format; keyset vs offset paging; how a use case, its route and their types are named; which verb a read takes; whether routes share a type; what a private service method may touch; whether transaction blocks nest; where code finds an index or constraint name |
