import sqlalchemy as sa

from app.shared.infra.db.postgres.models import BaseDBModel


def domain_metadata(schema: str) -> sa.MetaData:
    """
    Создаёт метадату домена: его таблицы попадают в схему ``schema``, а не в ``public``.

    ``public`` остаётся служебным таблицам библиотек — версии миграций и очереди фоновых задач.
    Имя индекса из ``index=True`` — ``ix_<таблица>_<колонка>``, без схемы: по умолчанию SQLAlchemy
    вписал бы в него и схему, и оно разошлось бы с именами индексов в миграциях.

    Scenarios:
        - базовая модель домена, от которой наследуются все его модели

    Args:
        schema: Имя схемы — имя домена

    Returns:
        Метадата с этой схемой по умолчанию
    """
    return sa.MetaData(schema=schema, naming_convention={"ix": "ix_%(table_name)s_%(column_0_name)s"})


def collect_domain_metadata() -> tuple[sa.MetaData, ...]:
    """
    Собирает метадаты доменов, чьи модели уже импортированы.

    Scenarios:
        - создание ревизии миграции по изменениям моделей
        - построение схемы тестовой базы

    Returns:
        По одной метадате на домен, в порядке имён схем
    """
    metadatas = {mapper.class_.metadata for mapper in BaseDBModel.registry.mappers}
    return tuple(sorted(metadatas, key=lambda metadata: metadata.schema))
