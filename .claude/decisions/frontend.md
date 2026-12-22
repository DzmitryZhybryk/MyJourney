# Frontend

## No icon library: icons are self-hosted Noto Emoji SVGs
- The SVGs live in `frontend/src/assets/emoji/` and render as `<img>`.
- Why: they look the same in every browser and OS, without a library for a handful of icons.
- Rejected: Tabler — ~5,900 icons for the 3–4 used, and its thin line icons looked flat.
- Rejected: Lucide, Phosphor, Solar — why not recorded.
- Rejected: raw Unicode emoji — each OS draws them its own way.
- Source: 2026-06-17

## A value edited in place is marked by a dashed underline at rest, through `EditableValue`
- Every screen marks its in-place editable values with `components/EditableValue.tsx`; read-only
  values next to them carry no underline. Actions (buttons) and settings (switches) keep their own form.
- Why: the user must see what can be changed without hovering, on touch screens too, and one
  screen must not invent its own sign.
- Rejected: a soft backing on hover only (until 2026-11-07) — invisible at rest and on touch; an
  editable year looked the same as the read-only distance.
- Rejected: an "Edit" link per field — noisy once a card has several editable fields.
- Rejected: accent colour on editable values — the accent means a primary action, and colour alone
  fails accessibility.
- Rejected: a pencil icon per field — icons are Noto Emoji only (entry above); a coloured pencil at
  every field looks toy-like.
- Rejected: an "Edit" mode for the whole card — breaks instant save with undo on the journey card.
- Source: PR #200, 2026-11-07

## The dev Vite server runs on the host, not in Docker
- `make run` starts the backend and infrastructure; `make fe-dev` starts Vite on the host, proxying
  `/v1` to the published `app` port. The e2e stack still runs Vite in a container (a fresh stack
  creates no files mid-run).
- Why: Docker Desktop's VirtioFS on macOS does not deliver file creation from the host to the
  container (directory mtime stays cached, no inotify create event), so Vite served a new file's
  first version until restart. Edits to existing files did arrive.
- Rejected: polling (`usePolling`, `CHOKIDAR_USEPOLLING`) — reads the same cached attributes; tried and failed.
- Rejected: `docker compose watch` sync — without a running watch the whole frontend freezes silently.
- Rejected: gRPC FUSE or OrbStack — each has its own host-to-container sync bugs.
- Rejected: atomic writes (temp + rename) — editors, git and Claude all write in place.
- Rejected: dev served like prod (`vite build --watch` + nginx) — loses HMR; prod parity is `make test-e2e`.
- Rejected: Podman — `podman machine` has the same Mac-to-VM VirtioFS boundary.
- Revisit when: a container on Docker Desktop sees a host-created file through inotify or polling
  (probe described in the Podman backlog task).
- Source: PR #205, 2026-11-08

## Tabs take turns on `/refresh/` through a Web Lock; the holder broadcasts its outcome, and only a queued tab takes it
- `api/crossTabRefresh.ts`: the holder posts its outcome (`refreshed`, `failed`: the session is over,
  `unavailable`: the backend was not reached, the session may live) on a `BroadcastChannel`; a tab
  still queued takes it and leaves the queue without a request of its own. The lock and channel
  names are a contract with tabs of an older build: renaming them lets the two refresh in parallel
  again after a deploy.
- Logout takes the same lock (`runBetweenRefreshes`): it waits for a refresh in flight in any tab and
  revokes the cookie that refresh left behind, so the refresh's token cannot revive the tab after it.
- The generated SDK has no `/refresh/` operation (excluded in `openapi-ts.config.ts`, pinned by
  `sdk.test.ts`): `refreshAccessToken` (`ensureRefreshed` for a yes/no answer) is the only way to it. `logout` stays generated.
- Why: backend reuse detection ends the session all tabs of the browser share when a tab presents the
  cookie another tab has just rotated, unless the backend's reuse window forgives it, and an operator may
  set that window to 0; tabs opened together hit it. Even forgiven, each parallel tab costs a rotation.
- Rejected: the lock alone, every queued tab refreshing in turn — N rotations in a row, and the
  personal signal channel (#96) will wake every tab at once.
- Rejected: every tab accepting any broadcast token — a tab just logged out gets a session back.
- Rejected: dropping a refresh token that arrives after the session was cleared — the rotation's
  `Set-Cookie` still lands after logout, and a reload restores the session.
- Rejected: forbidding the generated `refresh()` by lint (`no-restricted-imports`) — it matches names, and
  a renamed backend handler renames the function past it.
- Rejected: excluding `logout` from the SDK too — it guards one correct call site; the logout race
  belongs to the backend, where a stale-cookie logout ends the session.
- Rejected: returning `refresh` to the SDK once the backend forgives a replay within a window (2026-12-18) —
  the window is operator config and may be 0, and then a stray call ends the session again.
- Source: PR #287, 2026-12-15; reuse window (#103), 2026-12-18

## Vitest test files share a worker (`isolate: false`); a leak between files is fixed in a reset, not by isolation
- A worker runs its files in turn and keeps modules, jsdom, globals and Node's lock manager between
  them: `src/test/setup.ts` resets what the app leaves behind, a file undoes what it installs.
- The pool stays `forks`: threads of one process would run files in parallel on one lock manager
  and `BroadcastChannel`, and the cross-tab tests collide.
- Why: a fresh process and jsdom per file cost about as much wall time as the tests themselves.
- Rejected: a process per file (the Vitest default, until 2026-12-16) — the suite ran twice as long.
- Rejected: a thread pool (`threads`, `vmThreads`) — see the pool bullet.
- Revisit when: a leak between files has no small fix in a reset — then isolation comes back
  instead of reworking tests; the speedup is a convenience, not a requirement.
- Source: PR #289, 2026-12-16

## Every e2e scenario runs in Chromium, Firefox and WebKit
- A scenario skips a browser only when it cannot run there: WebKit drops `Secure` cookies over http
  (`WEBKIT_SECURE_COOKIE_REASON`), and the admin flow edits one shared config (Chromium only).
- Why: a scenario that checks only our logic still runs on each engine's DOM, CSS and APIs. Sorting
  new specs into "engine-dependent" or not is a guess, and a wrong guess drops exactly the surprise
  the matrix is there to catch.
- Rejected: Chromium for logic, Firefox and WebKit only for cookies, tabs, the globe and SVG maps —
  saves about a third of the runs, on a suite that runs only on PRs into `main`.
- Source: PR #291, 2026-12-16
