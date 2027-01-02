# Coding Style

## Immutability

Values that cross a boundary — transport objects, props, state — are not mutated: build a new one.
An entity changes in place, through its own methods. A local accumulator built inside one function
is mutable too; the language rules say how it is converted before it leaves.

Language specifics:
- Python — `@dataclass(frozen=True, slots=True)` for transport objects (see `python/dto.md`).
- TypeScript — `Readonly<T>` + spread (`{...obj, field: value}`).

## File Organization

- High cohesion, low coupling
- Typical file size 200–400 lines, **800 is the ceiling**
- Organize by feature/domain, not by file type

## Error Handling

- Handle errors explicitly at every layer
- Don't silently swallow exceptions
- At system boundaries (HTTP, external APIs, files) — fail fast with a clear message
- In UI — user-friendly text; in logs — detailed context

## Input Validation

Validate at system boundaries (HTTP body, external API responses, file content). Never trust external data.

## Naming Conventions (general)

- Booleans: prefixes `is`, `has`, `should`, `can`
- Constants: `UPPER_SNAKE_CASE`
- Descriptive names; 1–2 letter names only in short lambdas/loops

> Casing follows the language: Python — `snake_case`/`PascalCase` (PEP 8), TypeScript — `camelCase`/`PascalCase`/`use*` for hooks (see the language's own style rule).

## Code Smells

- **Deep nesting** (>4 levels) → early returns
- **Magic numbers** → named constants
- **Long functions** (>50 lines) → split by responsibility; a use case's body stays inline where a
  rule says so
