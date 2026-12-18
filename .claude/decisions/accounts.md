# Accounts: auth and users

## auth stores email and username; users stores only the profile
- The profile is `display_name`, `terms_accepted_at`, `marketing_emails_consent`. Each domain
  serves its own part: `/v1/auth/me/` login data, `/v1/users/me/` the profile.
- `display_name` is required; registration passes `display_name = username` in
  `CreateUserRequest`, and users never sees the username.
- Why: both were stored twice, in `user_credentials` and `users`. auth needs them to log a person
  in; users does not.
- Rejected: a copy in each domain — two sources of truth for the same fields.
- Source: PR #146, 2026-10-07

## A valid token whose account no longer exists gets 401 `auth.account_not_found`
- Why: the token identifies nobody. On 401 the frontend's refresh fails (refresh tokens cascade
  with the credentials) and it logs out; `SESSION_INVALID_CODES` needs no change.
- Rejected: 404 `auth.user_credentials_not_found` (until 2026-10-12) — not a session-ending code,
  so a frontend consumer would keep the dead session.
- Source: PR #146, 2026-10-12

## Registration is one synchronous transaction across auth and users
- auth creates the credentials and calls users through `UsersClientPort` inside one
  `uow.transaction()`; users writes to the same session and does not commit.
- Why: both domains share one Postgres, so one transaction gives strict consistency for free.
- Rejected: creating the profile in a procrastinate task (atomic defer, outbox) — only the enqueue
  is atomic; a failed task does not roll registration back. That consistency window is justified
  only by separate databases.
- Rejected: a saga with compensation — undoing a successful registration of a logged-in user over a
  local INSERT is wrong; asynchronous creation rolls forward, not back.
- Revisit when: users moves to its own database or service. Then: an idempotent task
  (`INSERT … ON CONFLICT (user_id) DO NOTHING`) deferred atomically in the registration
  transaction, plus monitoring of failed jobs. Never a saga.
- Source: 2026-06-13

## A resend sends the same one-time code while it is live and extends its expiry
- A live code with attempts left is re-sent and its TTL restarts from this send; an expired one is
  burned and replaced. The resend cooldown counts from `last_sent_at`.
- Why: email arrives late or out of order (our retry queue, the mail path itself). With one code per
  challenge every letter in the inbox carries a working code. Industry model: Twilio Verify.
- Rejected: a new code on every resend (until 2026-11-03) — a delayed letter carries a burned code,
  and entering it costs an attempt on the new one.
- Rejected: several live codes per challenge (Okta) — breaks the one-active-challenge index, one
  check per live code on every attempt, guessing odds multiply by the number of codes.
- Rejected: fixing only our queue (the task checks the challenge before sending, cancel the pending
  job, skip the resend while a job is in flight) — leaves delays outside our queue.
- Source: stale verification code (#43), 2026-11-03

## One-time codes are stored encrypted, not hashed
- `SecretCipherPort` (Fernet, `CHALLENGE_CODE_ENCRYPTION_KEY`) for every challenge type; the send
  task gets the ciphertext and decrypts in the worker, so no plaintext code sits in the job table.
- Why: a code sent again must be read back, which a hash forbids. Encryption keeps a leaked database
  or backup useless without the key, and leaves each future code type free to pick its resend policy.
- Rejected: Argon2 hash (until 2026-11-03) — cannot resend the same code.
- Rejected: plain text — fine for email verification alone, wrong for future payment or 2FA codes
  in the same table.
- Rejected: AES-GCM / ChaCha20 from `cryptography.hazmat` — nonce uniqueness is on us; PyNaCl,
  pycryptodome, Tink — nothing gained over `cryptography`, or heavier.
- Revisit when: the key needs rotation — `MultiFernet` with the old and new key.
- Source: stale verification code (#43), 2026-11-03

## After exhausted attempts a new code waits until the old one expires
- Both send-verification and verify answer 429 `auth.challenge_attempts_exceeded` with
  `details.retry_after_seconds`; the exhausted check runs before the cooldown.
- Why: otherwise a resend hands out fresh attempts and the attempt limit is bypassed.
- Rejected: a new code right after exhaustion (until 2026-11-03) — five guesses per minute.
- Rejected: the `Retry-After` header — the frontend's `ApiError` reads only the body.
- Source: stale verification code (#43), 2026-11-03

## There is no generic `user_preferences` table
- A UI preference (language, theme) becomes a nullable column on `users`. A domain preference
  (e.g. travel interests) belongs to its own domain.
- Why: a separate table for one or two fields is not justified; a column on `users` is cheaper.
- Rejected: a generic preferences table — same reason.
- Revisit when: at least three independent mutable preferences exist.
- Source: i18n feature (DEV-22)

## Access has three independent axes: role, plan and email verification
- Role (`UserRoleEnum`: `user`/`admin`) is what you may do, plan (`UserPlanEnum`: `free`/`premium`) is
  what you pay for, `email_verified` already existed. Both enums and columns live in `auth`
  (`user_credentials.role`, `.plan`).
- Why: a plan expires with payment, a role does not, and an admin may be premium — one value cannot hold both.
- Rejected: one ladder `base < confirmed < premium < admin` — `confirmed` duplicates `email_verified`,
  and a ladder cannot express an admin on the free plan.
- Source: role model (#52), 2026-11-12

## The first admin is made by a one-off script; every later role change goes through the admin UI
- Register through the UI, then `make set-admin-role email=…` / `make prod-set-admin-role email=…`
  (`app/auth/scripts/set_admin_role.py`). The script only grants admin and refuses once any admin
  exists. It uses no application code: raw SQL and shared settings only.
- Why: bootstrap is a one-time act and should not live in a product flow or bypass registration.
- Rejected: `ADMIN_EMAIL` granting the role on email verification — bootstrap logic living forever in a
  product flow.
- Rejected: an ai-recap-style seed creating the account from env email + password — a second
  account-creation path bypassing `auth` + `users` registration, a password in `.env`, a check on
  every start.
- Rejected: a CLI in `auth/presentation` calling services — presentation would assemble infrastructure.
- Rejected: a general set-role script with demotion — demotion belongs to the admin UI.
- The "no admin yet" guard is not a security boundary: whoever can exec into the container can run psql.
  Cost: if the only admin loses the account, recovery is psql.
- Source: role model (#52), 2026-11-13

## Outside `auth`, role and plan are plain strings; only `auth` lists their values
- `GET /v1/admin/auth/account-options/` returns the enums; `backoffice` stores and filters strings.
- Why: a strict enum outside `auth` fails on a new role until the consumer redeploys; after the split a
  new role would redeploy every service. A domain that decides by role needs a permission instead.
- Rejected: the enum in `shared/enums.py` or in the event contract — same reason.
- Source: PR #241, 2026-11-23

## An admin cannot change their own role
- 403 `auth.own_role_change_forbidden`, checked before any read; the SPA shows the own row as text.
- Why: the last admin cannot demote themselves, and recovery from zero admins is psql only.
- Rejected: allowing a self-change — why not recorded.
- Source: admin role change (#54), 2026-12-09

## Which role may become which is a map over the target's current role
- `ROLE_TRANSITIONS` in `auth/domain/role_transitions.py`, checked by `UserCredentialsEntity.change_role`
  (409 `auth.role_transition_forbidden`). The same map reaches the SPA as `roleTransitions` in
  `account-options`; the role menu offers only those.
- Why: the owner wants the rule fixed before more roles exist, as data rather than branches.
- Rejected: checking the actor's authority (which roles it may grant) — why not recorded; today only
  `admin` holds `auth.roles.edit`.
- Revisit when: a role holding `auth.roles.edit` without every right of the roles it could grant appears —
  escalation then needs the actor's authority too.
- Source: admin role change (#54), 2026-12-09

## A role change does not revoke the account's sessions
- Why: refresh re-reads the role and re-expands permissions, so the new role arrives with the next access
  token anyway; revoking refresh tokens only logs the user out and shortens nothing.
- Rejected: revoking every refresh token of the target on a role change — a forced logout for no gain.
- Source: admin role change (#54), 2026-12-09

## A login is one row in `auth.auth_sessions`; a replayed refresh token outside the reuse window, or a logout, ends only that session
- Why: one browser's stale cookie (a racing tab, an old build) logged the user out on every device. Tokens are
  one-time and belong to a session; replay and logout revoke the session row and answer as before (401, 204).
- Logout and refresh lock the session row (`find_auth_session_by_id_for_update`): a logout with a stale cookie
  and a refresh with the current one hold different tokens, and the refresh rewrites every session column.
- A replay logs `auth.refresh_token.reused` with match flags only, no raw IP or user agent: the request log
  line carries the client IP, joined by `trace_id`.
- Rejected: revoking every session of the user on replay (until 2026-12-16) — one stale cookie logged out
  every device.
- Rejected: a session id on `refresh_tokens` with no session row (a token family) — revoking is a bulk UPDATE,
  and a token a parallel refresh issues meanwhile outlives it; closing that needs an advisory lock.
- Rejected: storing why a session was revoked — the reuse window decides from the token's `used_at` and the
  session's state, and nothing else would read a reason.
- Source: refresh-token sessions (#99), 2026-12-16

## A replay of the session's last used refresh token, from the user agent that used it within `reuse_window_seconds`, is forgiven with a new token of the same session
- Why: a response lost after the rotation committed (timeout, dropped connection, 5xx) leaves the browser
  with a cookie the backend has already used; without a window its retry ended the session. Auth0 (reuse
  interval) and Okta (grace period) do the same; RFC 9700 asks only that a replay outside it revoke.
- Forgiven only when all hold: window > 0, the replayed token is the session's most recently used one, no
  more than the window since its `used_at`, the session is live, the user agent equals the one recorded from
  the request that used the token (`used_user_agent`). The IP is logged (`ip_address_matches`), never a
  condition.
- A forgiven replay branches: the successor already issued stays valid, `used_at` keeps the first use, the
  session is prolonged, and it logs `auth.refresh_token.reuse_forgiven` at info.
- The window is `refresh_token.reuse_window_seconds` in the versioned `auth` config: seed 30, admin limits
  0..60, 0 turns it off. It covers two client waits for `/refresh/`, the aborted request and its retry;
  shorter, a lost response is a re-login again. `POSTGRES_POOL_TIMEOUT` stays below one wait, so a request
  starved of a connection fails with a 5xx and its retry rotates as usual.
- Accepted: a thief holding the cookie and the browser's user agent, replaying within the window, gets a
  branch no later replay reveals; it ends only with logout or session expiry. 0 is the kill switch.
- Rejected: a client deadline header on `/refresh/` (#100) — couples a client timeout and a server check
  through a non-standard header, where providers solve it with a window.
- Rejected: replacing the undelivered successor instead of branching — reordered parallel requests revoke
  a token the browser does hold.
- Rejected: the IP as a condition — it changes under mobile networks and NAT between two requests of one
  browser.
- Rejected: the user agent the token was issued to — forgives the owner's replay after a thief used the
  token first, and refuses a browser updated between issue and use.
- Rejected: forgiving any used token of the session within the window — an older token replayed after the
  chain moved on is not a lost response.
- Rejected: building the token pair before the commit so no 5xx follows a committed rotation — signing fails
  on every request or never, and the client retries a 5xx anyway.
- Source: refresh reuse window (#103), 2026-12-18

## Expiry lives on the session; a refresh token keeps `used_at` and a copy of the session's `expires_at` that only cleanup reads
- Why: a refresh prolongs the session, not its tokens. The copy is until when a browser may still send that
  token, so cleanup keeps a used token exactly as long as its replay must be recognised, whatever the config.
- Rejected: a token without `expires_at`, cleaned up by `created_at` — needs `ttl + retention` and a used-only
  guard, and follows the current ttl: lowering it forgets tokens whose cookies still live.
- Rejected: `DateTimeMixin` / `TimestampedEntityMixin` on tokens and sessions — `deleted_at` is never set (rows
  are deleted), and a token's `updated_at` repeats `used_at`.
- Source: refresh-token sessions (#99), 2026-12-16
