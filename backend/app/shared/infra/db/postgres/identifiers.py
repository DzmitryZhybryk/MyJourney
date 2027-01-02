from psycopg import sql

from app.shared.infra.db.postgres.models import BaseDBModel


def table_identifier(model: type[BaseDBModel]) -> sql.Identifier:
    """
    Возвращает имя таблицы модели вместе со схемой — для SQL, который собирается мимо ORM.

    Scenarios:
        - массовая загрузка справочных данных в базу
        - скрипт, который правит строку напрямую через psycopg

    Args:
        model: ORM-модель

    Returns:
        Идентификатор ``схема.таблица``; только ``таблица``, если у модели нет схемы
    """
    schema = model.__table__.schema
    if schema is None:
        return sql.Identifier(model.__tablename__)

    return sql.Identifier(schema, model.__tablename__)
