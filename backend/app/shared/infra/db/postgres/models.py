import datetime as dt

from psycopg import sql
from sqlalchemy import DateTime, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BaseDBModel(DeclarativeBase):
    """
    Базовый класс декларативных моделей. Используется в миграциях Alembic.

    Таблица без своей схемы попадает в ``core``, а не в ``public``: ``public`` остаётся служебным таблицам
    библиотек — версии миграций и очереди фоновых задач. Домен со своей схемой объявляет её в ``__table_args__``.

    Имя индекса из ``index=True`` — ``ix_<таблица>_<колонка>``, без схемы: по умолчанию SQLAlchemy
    вписал бы в него и схему, и оно разошлось бы с именами индексов в миграциях.
    """

    metadata = MetaData(schema="core", naming_convention={"ix": "ix_%(table_name)s_%(column_0_name)s"})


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


class DateTimeMixin:
    """
    Mixin для добавления полей дат создания, обновления и удаления.
    """

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: dt.datetime.now(tz=dt.UTC),
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
