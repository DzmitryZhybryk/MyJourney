from sqlalchemy import ColumnElement, SQLColumnExpression, func


def name_search_key(name: SQLColumnExpression[str | None]) -> ColumnElement[str]:
    """
    Ключ поиска по имени: нижний регистр без диакритики, «ё» сведена к «е».

    Индекс и запрос строятся одной этой функцией: разойдись их выражения — Postgres молча
    перестанет брать индекс. ``geo.f_unaccent`` создаёт миграция.

    Scenarios:
        - выражение префиксного индекса по имени города или места
        - нормализация имени и ввода пользователя в поиске города

    Args:
        name: Колонка с именем или ввод пользователя

    Returns:
        ``lower(geo.f_unaccent(name))``
    """
    return func.lower(func.geo.f_unaccent(name))
