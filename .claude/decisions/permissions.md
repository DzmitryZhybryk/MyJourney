# Permissions: what a token grants and how a route checks it

## Role, plan and expanded permissions travel in the access token; routes check permissions only
- `auth` expands role ∪ plan into a `permissions` list (`auth/domain/permissions.py`, the only copy of
  the map) and signs it into the token. A route declares `PermissionChecker(PermissionEnum.<…>)`; it never
  reads role or plan. Permission names are the token's contract, so they live in `shared/infra/jwt`
  (`PermissionEnum`), not in `auth.domain`, which other domains may not import. `plan` stays a claim
  only for future numeric limits a permission cannot express.
- Access TTL is 15 minutes: a demotion or an expired plan lives until the token expires. The TTL is set in env and
  changes with a deploy, unlike the session TTL in the auth admin config: it bounds how long a revoked right lives.
- Why: no DB and no network on a guarded route — after the split every such check would otherwise be a
  call to `auth`. New roles, plan rights or per-user grants change only `auth`.
- Rejected: a DB lookup on guarded routes — a network call to `auth` per route after the split.
- Rejected: loading the user on every request with a `token_version` check (ai-recap) — a query on every
  click; the owner does not want it.
- Rejected: storing access tokens to revoke them — revocation needs a lookup per request, the same cost.
- Rejected: role in the token plus the map copied into `shared` — every service carries a copy, any role
  change redeploys all.
- Rejected: a separate `require_plan` guard — plan rights expand into permissions, one mechanism.
- Rejected: access TTL in the auth admin config — one form field could stretch how long a revoked
  right lives, with no deploy to review it.
- Rejected: a permission name as a string literal in each route (until 2026-11-21) — a copy per route, a
  typo caught only by an api test; `PermissionEnum` makes it a type error.
- Revisit when: the permission list reaches hundreds (header size) — then the token carries role + plan
  and services cache the map from `auth`; routes do not change.
- Source: role model (#52), 2026-11-12; access TTL kept in env (#81), 2026-12-07

## Access tokens are signed with ES256; only `auth` holds the private key, verifiers only the public one
- `auth` signs (`AccessTokenSignerPort`, `JWTAccessTokenSigner` in `auth/infra`, which other domains may not
  import); `shared/infra/jwt` verifies (`JWTAccessTokenVerifier`) with `JWT_PUBLIC_KEY` alone, as will an
  extracted service or Centrifugo. `JWT_ALGORITHM` is `Literal["ES256"]`, and `Settings` refuses to start
  unless the two keys are one P-256 pair.
- In compose only backend containers read the whole `.env`; every other service (Postgres, Grafana,
  Centrifugo) gets an explicit `environment:` list and no `env_file`.
- Why: with one HS256 secret whoever verifies can also sign — Centrifugo, facing the internet, could mint an
  admin token, and an extracted domain would need the signing key.
- Rejected: HS256 with one shared secret (until 2026-12-12) — never chosen deliberately; see Why.
- Rejected: EdDSA — barely stronger than ES256, slower to verify in PyJWT, supported by fewer JWT libraries
  and gateways.
- Rejected: RS256 — longer tokens and much slower signing for a smaller security margin.
- Rejected: ML-DSA (post-quantum) — neither PyJWT nor Centrifugo supports it yet.
- Rejected: signing in `shared` — every domain could import the signer and mint tokens.
- Rejected: `env_file: .env` on every service (until 2026-12-12) — never chosen deliberately; it put the
  signing key into Postgres and Grafana, where a database superuser reads it via `COPY … FROM PROGRAM 'env'`.
- Revisit when: PyJWT and Centrifugo support ML-DSA.
- Source: asymmetric access tokens (#92), 2026-12-11; compose env scope, PR #276, 2026-12-12

## A permission is named `<domain>.<resource>.<action>`; the member name is the value upper-cased
- `media.config.edit` → `MEDIA_CONFIG_EDIT`, `auth.accounts.read` → `AUTH_ACCOUNTS_READ`. The domain is
  the one that owns the data the route serves.
- Why: the owning domain is visible both in code and in the token; one form for every permission.
- Rejected: `auth.account_read` — a second spelling (underscore) beside the dotted form.
- Rejected: a name without the domain (`accounts.read`) — the owner of the permission is not visible.
- The action is `read` or `edit`; a change of any kind is `edit` (`auth.roles.edit`).
- Rejected: `assign` and other synonyms of `edit` (until 2026-12-09) — two words for one action.
- Source: admin account emails (#55), 2026-11-22; action vocabulary (#54), 2026-12-09

## A role change re-checks the actor's current role in the database, not only the token
- `AccountService.update_account_role` locks the actor's row and expands its stored role and plan; without
  `auth.roles.edit` there it answers 403 `permission_required`, a deleted actor too. With the own-role ban
  and both rows locked in id order, role changes never leave zero admins.
- Why: a right in the token outlives a demotion until the access token expires; in that window a demoted
  admin could still demote the remaining admins.
- Rejected: the token's right alone, like every other guarded route — leaves that window open for the one
  action that changes who holds rights.
- Source: admin role change (#54), 2026-12-09

## The `user` role has an empty permission set
- Login grants the base access (ownership checks cut off other people's rows); the maps list only what
  is granted on top.
- Why: a permission everyone holds checks nothing.
- Rejected: base permissions on `user` for ordinary actions — every route would check a right nobody lacks.
- Revisit when: a role below the base level appears (read-only, banned, guest) — then base actions get
  permissions.
- Source: role model (#52), 2026-11-12

## A missing permission is 403 `permission_required`; a malformed permissions claim is 401
- Every claim is required: an absent `permissions` claim, or one that is not a list of strings, is
  `invalid_access_token` 401 like any other broken claim; the frontend refreshes and gets a full token.
- Why: the route is public in openapi, and the frontend must tell "no right" from "no session" to
  refresh once and retry. A broken claim must be loud, not a quiet 403.
- Rejected: 404 like someone else's row — that rule hides a row's existence, a route is not secret.
- Rejected: an `auth.` prefix on the code — the prefix on `invalid_access_token` is a documented
  leftover; shared codes carry none.
- Source: role model (#52), 2026-11-12
