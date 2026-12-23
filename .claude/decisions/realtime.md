# Real-time: from the backend to the browser

## The backend reaches the browser through Centrifugo OSS over its bidirectional protocol (WebSocket)
- The backend publishes through Centrifugo's HTTP API; long-lived connections never live in uvicorn. One node,
  memory engine; more nodes means a Redis or NATS broker, a config change.
- The connection token is the access token itself, verified by Centrifugo with the public key alone
  (`permissions.md`).
- No channel namespace sets `allow_subscribe_for_client` (`test_centrifugo_config.py`). A channel every
  logged-in user subscribes to gets a namespace of its own: on a domain's namespace the flag would open all
  that domain's channels without a token.
- A proxy that blocks WebSocket is met with the JS SDK's bidirectional SSE / HTTP-streaming fallback, a config
  change, not another transport.
- Why: no listener or connection state of our own, any service can publish after the split, and the SDK gives
  what our channels need: subscribing and unsubscribing within one connection, token refresh in place,
  recovery after a drop.
- Rejected: own SSE on FastAPI (`NOTIFY/LISTEN` + `EventSourceResponse`) — three high risks on our side, and
  `NOTIFY` ties the channel to one database.
- Rejected: Centrifugo unidirectional SSE — the browser's `EventSource` sends only GET, so the token rides in the
  URL (`cf_connect`) into Caddy and Loki logs; no subscribing on the fly, token refresh only by reconnecting.
- Source: Centrifugo in the stack (#89), 2026-12-14

## Centrifugo accepts browser connections only from an explicit per-stack origin list
- `CENTRIFUGO_CLIENT_ALLOWED_ORIGINS` in each compose override: the dev Vite origin, the e2e Vite origin,
  `https://${DOMAIN}` in prod.
- Why: Centrifugo admits `Sec-Fetch-Site: same-origin` even with an empty list, but a browser that omits that
  header on the WebSocket handshake would be refused and silently get no signals.
- Rejected: an empty `allowed_origins` relying on `Sec-Fetch-Site` — see Why.
- Rejected: `"*"` — any website could open a connection with a token it holds.
- Source: Centrifugo in the stack (#89), 2026-12-19

## Browser messages are signals, notifications or a domain's live feed; only `notifications` writes to a person
- A signal is for the app, not the person: a type and at most an object id. The truth stays in the owning
  domain, the screen re-reads it with an ordinary GET, a lost signal costs nothing.
- A notification is for the person and is the only copy of the information: it lives in the `notifications`
  table and the tab fetches everything after the last one it saw. A domain that wants a person to see something
  publishes an event; `notifications` decides what becomes a notification, for whom and through which transport.
- A live feed is a domain's own data (a group chat): the domain keeps it and serves its history, and it may
  travel whole in the domain's channel. "A new message while you were offline" is a notification.
- Test: does the information exist anywhere but in the message? No — a notification. Yes — a signal.
- Why: one path to a person, so delivery and the choice of what reaches the user are not repeated in every
  domain. Centrifugo delivers at most once and expects state to be reloadable from the application's database.
- Rejected: a domain sending person-facing content to its user's browser itself — a second path to the person,
  delivery logic in every domain, nothing missed is re-delivered.
- Rejected: data inside a personal signal — it turns into a notification without a delivery guarantee.
- Source: Centrifugo design review (#96), 2026-12-20

## Personal signals of every domain share one channel `signals:#<user_id>`; the inbox belongs to `notifications`, group channels to their domain
- One Centrifugo connection per tab carries any number of channels.
- `signals` is a user-limited namespace: only the connection whose `sub` equals the id subscribes, no
  subscription token. The channel name and the base message shape (`type`, at most an id) live in
  `shared/infra/centrifugo/`; each domain declares its own signals in `application/schemas/signals.py`, and its
  use case publishes them through the shared `BrowserChannelPublisherPort`.
  Events still go only through the domain's own port (`domains.md`): a signal has no snapshot whose copies could
  drift. A browser listener takes only its own types.
- `notifications:inbox#<user_id>` belongs to `notifications`. A channel for a group or by permission belongs to
  the domain that owns the resource and issues its subscription token.
- Why: personal channels do not multiply per domain; no other backend domain reads a signal, and the browser gets
  its shape from `openapi.json` (`EXTRA_SCHEMAS`), so the shape stays with its sender; a domain publishes when its own data changes, and any service publishes after the split.
- Rejected: a namespace per domain for personal signals (`auth:token#<id>`, until 2026-12-20) — a personal
  channel per user from every domain; ownership, a type vocabulary and filtering are solved the way events
  solve them.
- Rejected: both personal channels owned by `notifications` — an extra hop through the queue, `notifications`
  would know every domain's re-read hints and become a gateway, and after the split one failing service would
  stop live updates everywhere.
- Rejected: signal types of every domain in `shared`, like event contracts (until 2026-12-22) — an event is read
  by other domains, a signal is not; `shared` would grow with each domain's types.
- Rejected: a signal port per domain (until 2026-12-22) — it only filled in a constant over the shared publisher.
- Source: Centrifugo design review (#96), 2026-12-20; PR #301, 2026-12-22

## A signal is sent by the use case that changes the data, never derived from an integration event
- `auth.token_stale` is sent only where token claims change (email verification, role change), in the use case's
  transaction before commit. Registration sends none.
- Why: an event is a snapshot for other domains and does not say what changed, so a subscriber cannot tell a
  change of claims from any other change of the account.
- Rejected: `auth` subscribing to its own `AccountChangedEvent` and signalling from there — a signal on every
  account change, registration included, with nothing in the snapshot to filter by.
- Rejected: one shared task subscribed to every domain's events — it would know the rules of all domains.
- Source: PR #301, 2026-12-21

## A hidden tab does not refresh the token for its connection; a tab catches up on subscribing by comparing the token with the account
- `frontend/src/realtime/connection.ts`: a hidden tab asked for a new token disconnects and reconnects when it
  becomes visible. On every subscription `useTokenStaleRefresh` re-reads `GET /v1/auth/me/` and refreshes only if
  `role` or `emailVerified` differs from the token. A claim that starts to drive the UI joins the comparison and
  the response.
- Why: the account is the truth a missed signal pointed at, and reading it is free of side effects. A refresh
  rotates the cookie: a tab closed before the answer arrives loses it, and only the reuse window, which an
  operator may turn off, saves the session.
- Rejected: refreshing only when the token is still the one held at the drop (until 2026-12-23) — a token
  replaced while the tab was not subscribed, or restored on page load, hid a missed signal until it expired.
- Rejected: refreshing on subscription any token older than a few seconds — a needless rotation on every page
  reload, and a signal lost within those seconds is still missed.
- Rejected: Centrifugo history and recovery for the `signals` channel — reading the account already restores the
  state.
- Rejected: every tab refreshing on the SDK's timer, hidden ones included — why not recorded.
- Source: PR #301, 2026-12-23

## A closed app is reached through push transports behind a `notifications` port; whether to push is its rule, not a presence check
- Email now (`shared/infra/email/`), push later. The push implementation is an adapter chosen when push is
  built: own Web Push / FCM / APNs adapters or Centrifugo PRO's push API (paid; it sends through the same
  providers and takes over device registration and sending). Centrifugo OSS has no push to a closed app.
- Why: what reaches a person and when is decided in one domain; the provider can be swapped without touching
  that decision.
- Rejected: choosing the transport by presence (someone subscribed → Centrifugo, otherwise push) — a race: the
  tab closes right after the check, and neither the message nor the push arrives.
- Source: Centrifugo design review (#96), 2026-12-20
