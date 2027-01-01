import datetime as dt
from typing import Final

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.shared.infra.db.postgres.models import BaseDBModel
from app.shared.types import DictStrAny


class BaseOutboxEventModel(BaseDBModel):
    """
    База таблицы событий домена: событие, записанное в одной транзакции с изменением, о котором оно сообщает.

    Строку отправляет отдельный процесс и ставит ей ``sent_at``, когда брокер подтвердил запись. ``id`` выдаёт
    база, а не код: по нему строки отправляются, и порядок не должен зависеть от часов процесса. Отправленная
    строка хранится для отладки, потом её удаляет ночная чистка домена, если она у него есть.

    Индексы:
        ix_outbox_events_unsent: отправка раз в секунду берёт первые неотправленные строки по ``id``. Частичный:
            неотправленных строк единицы, отправленных — все остальные. Чистка отправленных по ``sent_at`` им не
            пользуется, она читает таблицу целиком раз в сутки.
    """

    __abstract__ = True
    __tablename__ = "outbox_events"

    UNSENT_INDEX_NAME: Final[str] = "ix_outbox_events_unsent"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), primary_key=True)
    event_name: Mapped[str] = mapped_column(sa.Text)
    event_key: Mapped[str] = mapped_column(sa.Text)
    payload: Mapped[DictStrAny] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True))
    sent_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)

    @declared_attr.directive
    def __table_args__(cls) -> tuple[sa.Index, ...]:  # noqa: N805
        """
        Создаёт индекс неотправленных строк отдельно для таблицы каждого домена.

        Объект ``Index`` принадлежит одной таблице: объявленный обычным атрибутом, он достался бы первому
        домену, а модель второго упала бы при импорте. SQLAlchemy вызывает этот метод для каждой модели-наследника.

        Returns:
            Индекс для таблицы модели ``cls``
        """
        return (sa.Index(cls.UNSENT_INDEX_NAME, "id", postgresql_where=sa.text("sent_at IS NULL")),)
