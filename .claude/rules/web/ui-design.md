---
paths:
  - "frontend/src/**/*.tsx"
  - "frontend/src/**/*.css"
  - "frontend/index.html"
---

# UI design work

When to start with `frontend-design:frontend-design` is in `CLAUDE.md` → UI. Empty and loading
states count as a change of look.

- The skill is not needed for a purely functional change that leaves the look alone (a bug fix,
  wiring, a type).
- Visible UX decisions (hiding content, changing behaviour) still need the owner's approval first.
- After the design lands, `style-audit` checks it against the design-token policy
  (`frontend/src/index.css` `:root`, `frontend/src/theme.ts`).
- Build the real page in the feature branch, not a throwaway prototype.
