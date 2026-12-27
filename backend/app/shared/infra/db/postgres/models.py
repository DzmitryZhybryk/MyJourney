import datetime as dt
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BaseDBModel(DeclarativeBase):
    """
    Корень всех ORM-моделей: общий реестр и общий тип для репозиториев и общих баз с колонками.

    Своих таблиц у корня нет. У каждого домена своя абстрактная базовая модель со своей ``MetaData``
    из ``domain_metadata``, и все модели домена наследуются от неё: таблицы домена лежат в схеме с его
    именем, а внешний ключ строкой на таблицу другого домена не находит её и падает при первом
    построении схемы.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """
        Не даёт объявить модель, таблица которой легла бы не в схему её домена.

        Срабатывает при объявлении каждого подкласса, то есть при импорте модуля с моделью, — раньше,
        чем приложение, воркер, миграции или тесты успеют что-либо сделать. Конкретная модель обязана
        наследоваться от базовой модели своего домена: домен — второй сегмент пути её модуля
        (``app.<домен>.…``), и схема её метадаты должна с ним совпасть. Без проверки модель, забывшая
        базовую модель домена, легла бы в ``public`` к служебным таблицам библиотек, а модель на базе
        чужого домена — в схему чужого домена; опечатка в имени схемы завела бы лишнюю схему.

        Абстрактные классы не проверяются: у базовых моделей доменов и у общих баз с колонками своей
        таблицы нет.

        Args:
            kwargs: Параметры объявления класса, которые передаются дальше в SQLAlchemy

        Raises:
            TypeError: Схема модели не совпадает с её доменом
        """
        if not cls.__dict__.get("__abstract__", False):
            domain = cls.__module__.split(".")[1]
            if cls.metadata.schema != domain:
                message = (
                    f"{cls.__module__}.{cls.__qualname__}: схема {cls.metadata.schema!r}, домен {domain!r} — "
                    "модель наследуется от базовой модели своего домена"
                )
                raise TypeError(message)

        super().__init_subclass__(**kwargs)


class DateTimeMixin:
    """
    Mixin для добавления полей дат создания, обновления и удаления.
    """

    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: dt.datetime.now(tz=dt.UTC),
    )
    updated_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)
