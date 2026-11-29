---
paths:
  - "backend/app/**/models.py"
  - "backend/app/**/models/*.py"
---
# ORM model docstrings: why each index and constraint exists

A model's class docstring explains every index and constraint it declares beyond the primary key, so
a reader learns which query or invariant each one serves without opening the repository or the
migration. A change that adds, reshapes or removes one updates its entry in the same edit.

The docstring is the description followed by two sections, in this order, each only when it has entries:

```python
class Challenge(DateTimeMixin, BaseDBModel):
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
- **The key** is the object's name from `__table_args__`, or the column in double backticks for a
  column-level declaration. Indexes that differ only in the column (one per language) share one entry.
- **The entry** gives the reasons, never the definition — the definition is the code below it:
  1. what it serves: the query (filter, order, page) named by the user action or job that runs it,
     or the invariant it holds;
  2. why this shape: the expression, operator class, column order and direction, partial predicate;
     for a constraint, why the database holds it and not only the code — a race the code cannot
     lock against, a writer that bypasses the code;
  3. what it does not serve, when a reader would assume it does (the opposite sort direction).
- **An index or constraint no query uses yet** says so in its entry ("запроса пока нет"), so the
  reader does not go looking for one.
