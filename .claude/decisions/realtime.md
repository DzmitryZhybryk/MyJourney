# Real-time: signals from the backend to the browser

## Browser signals go through Centrifugo OSS over its bidirectional protocol (WebSocket)
- The backend publishes through Centrifugo's HTTP API; long-lived connections never live in uvicorn. One node,
  memory engine; more nodes means a Redis or NATS broker, a config change.
- The connection token is the access token itself, verified by Centrifugo with the public key alone
  (`permissions.md`).
- No channel namespace sets `allow_subscribe_for_client` (`test_centrifugo_config.py`). A channel for every
  logged-in user, if one appears, gets a namespace of its own: on a domain's namespace the flag would open all
  that domain's channels without a token.
- A proxy that blocks WebSocket is met with the JS SDK's bidirectional SSE / HTTP-streaming fallback, a config
  change, not another transport.
- Why: no listener or connection state of our own, any service can publish after the split, and the SDK gives
  what signal channels need: subscribing and unsubscribing within one connection, token refresh in place,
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
