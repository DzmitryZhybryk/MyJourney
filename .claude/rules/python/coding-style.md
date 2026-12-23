---
paths:
  - "backend/**/*.py"
---
# Python coding style

Extends `common/coding-style.md`. Layers — `layers.md`; names across layers — `naming.md`;
transfer objects and collection types — `dto.md`.

## Toolchain

The linter, formatter, import sorter and type checker are whatever `pyproject.toml` configures,
one tool per job. Do not add a second tool beside it (Black or isort beside ruff, mypy beside ty).

## Docstrings

Google style, written in Russian (comments too), with `Args:` and `Returns:` sections;
`Scenarios:` comes before them where `docstring-scenarios.md` applies:

```python
def get_log_level_for_exception(exc: Exception) -> int:
    """
    Определяет уровень логирования на основе типа исключения.

    Scenarios:
        - запись в лог обработанной ошибки запроса

    Args:
        exc: Исключение

    Returns:
        Уровень логирования (logging.ERROR, logging.WARNING и т.д.)
    """
```

Keep them short and in plain language.

- Comments and docstrings name no domains, modules or files from elsewhere in the project; describe
  them by role ("the calling domain"). A supplier domain never names its consumers, not even in a
  docstring.

## Named arguments

One parameter (`self` / `cls` not counted) — declared without `*`, passed positionally. Two or
more — keyword-only with `*`, passed by keyword.

```python
def find_journey_years_by_user_id(self, user_id: UUID) -> tuple[int, ...]: ...
def decode_cursor(*, cursor: str, parsers: Sequence[CursorParser]) -> tuple[object, ...]: ...
Password(user_credentials_model.password_hash)   # not Password(hash=...)
```

Exempt only signatures that something else calls **positionally**: framework hooks (pydantic
validators, Starlette exception handlers and middleware `dispatch`, procrastinate `pass_context`
tasks), pytest test functions and fixtures (fakes and helpers under `tests/` still follow the rule),
dunder protocol methods (`__eq__`, `__aexit__`; `__init__` is **not** exempt), callbacks passed to
`map` / `sorted` / `key=`, and `Protocol` methods mirroring a third-party API.

## `Self` and blank lines

- Use `typing.Self` for a method that returns its own instance, not a string literal.
- Leave a blank line after a closing `if` block or `for` loop before the next statement:

```python
if exc.category is ErrorCategoryEnum.INTERNAL:
    return logging.ERROR

return default_handler
```

## Recurring shapes

- A module constant is annotated `Final[T]`.
- Do **not** alias a repository (`repository = self._uow.x_repository`); always call
  `self._uow.x_repository.method(...)` directly.
- A single-row `find` in a repository ends with a ternary `self._to_entity(...) if model else None`,
  not an early return. Before adding a method to a layer, grep its neighbours and repeat their shape.
