---
paths:
  - "backend/app/**/models.py"
  - "backend/app/**/models/*.py"
---
# ORM models: where they live and what their docstrings explain

## Layout

Every domain keeps its models in an `infra/models/` package: `base.py` holds the domain's base
model, one module per model, and `__init__.py` re-exports every model. An SQL expression an index
and a query share lives in `expressions.py`. Code imports a model from the package
(`from app.geo.infra.models import GeoCity`); only models import the base, from `models.base`.

This is the one exception to "domain packages re-export nothing" (`imports.md`): importing the
package registers every table of the domain in its metadata, and alembic's `env.py` and the
integration harness rely on that. Without it each would list the model modules by hand, and
autogenerate would propose dropping the table of a module missing from the list.

## Names of indexes and constraints

A name `__table_args__` spells out comes from a class attribute of the model, declared right after
`__tablename__` and typed `Final[str]`: `<NAME>_INDEX_NAME` for an index, `<NAME>_CHECK_NAME` for a
check constraint, where `<NAME>` is the database name without its `ix_<table>_` / `ck_<table>_`
prefix, upper-cased (`EMAIL_LOWER_INDEX_NAME = "ix_user_credentials_email_lower"`). Code that
recognises the object by name — a repository turning a unique violation into a domain error — reads
the attribute (`UserCredentials.EMAIL_LOWER_INDEX_NAME`), never a copy of the string. It is a class
attribute on every model that spells a name out, read by code or not — never a module constant,
where identical suffixes of two models lose their owner. A name the
metadata's naming convention derives (`index=True`) or Postgres generates (`unique=True` on a
column) stays implicit.

## Docstrings: why each index and constraint exists

A model's class docstring explains every index and constraint it declares beyond the primary key, so
a reader learns which query or invariant each one serves without opening the repository or the
migration. A change that adds, reshapes or removes one updates its entry in the same edit.

The docstring is the description followed by two sections, in this order, each only when it has entries:

```python
class Challenge(DateTimeMixin, AuthBaseDBModel):
    """
    Одноразовый код, отправленный пользователю на проверку.

    Индексы:
        ix_challenges_active_user_id_type: <what it serves>. <why this shape>.

    Ограничения:
        ``user_id``: ``CASCADE`` — <why this behaviour>.
    """
```

- **`Индексы:`** holds what is declared as `Index(...)` or `index=True`; **`Ограничения:`** holds
  `unique=True`, `CheckConstraint` and `ForeignKey`.
- **The key** is the object's name in the database (the value of its name attribute), or the column
  in double backticks for a column-level declaration. Indexes that differ only in the column (one per language) share one entry.
- **The entry** gives the reasons, never the definition — the definition is the code below it:
  1. what it serves: the query (filter, order, page) named by the user action or job that runs it,
     or the invariant it holds;
  2. why this shape: the expression, operator class, column order and direction, partial predicate;
     for a constraint, why the database holds it and not only the code — a race the code cannot
     lock against, a writer that bypasses the code;
  3. what it does not serve, when a reader would assume it does (the opposite sort direction).
- **An index or constraint no query uses yet** says so in its entry ("запроса пока нет"), so the
  reader does not go looking for one.
