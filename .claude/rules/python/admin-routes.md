---
paths:
  - "backend/app/*/presentation/admin/**"
  - "backend/app/*/contracts/admin.py"
---
# Admin routes

The settled shape is `.claude/decisions/admin.md`; read it before adding or moving an admin route.

- An admin route lives in its domain's `presentation/admin/` and is mounted at `/v1/admin/{domain}`.
- Its schemas live in `contracts/admin.py`. It never imports one from the public `contracts/http.py`, and a
  public route never imports one from `contracts/admin.py`; the same goes for the use case `*Result`.
  Overlapping fields today are not a reason to share: the next admin-only field would leak to anonymous
  clients.
- An admin route's own `*Request`/`*Response` carry the `Admin` prefix (`AdminGetMediaConfigResponse`).
  Nothing else does: nested schemas, commands and `*Result` describe data another operator role may
  read tomorrow. It is a prefix, not an `Admin` suffix (the suffix already names the role), and it is
  not left to the module path: OpenAPI has no modules, so colliding names reach the SDK as
  `app__…__X`.
- Every admin route depends on `PermissionChecker(PermissionEnum.<…>)` — the UI hiding the entry is not
  a check.
