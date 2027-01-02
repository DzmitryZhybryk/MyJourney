---
name: dead-code-audit
description: Use when asked to find or remove dead code, unused functions, exports, files or dependencies in backend/ or frontend/.
---

# Dead-code audit

```bash
cd backend && make dead-code      # vulture: unused functions/classes (config in pyproject.toml)
cd frontend && npx --yes knip     # unused files, exports, dependencies; not a project dependency, npx fetches it
```

- A false positive from vulture (dynamic imports, FastAPI routes) goes into
  `backend/vulture_whitelist.py`; never lower `min_confidence` to hide it.
- Remove in batches: dependencies first, then exports, then files, running the tests after each
  batch. Commit once the cleanup is finished (the `git-workflow` skill covers the commit).
