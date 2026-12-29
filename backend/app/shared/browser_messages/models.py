import datetime as dt

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.infra.db.postgres.models import BaseDBModel
from app.shared.types import DictStrAny


class BaseOutboxBrowserMessageModel(BaseDBModel):
    """
    База таблицы сообщений браузеру: сообщение, записанное в одной транзакции с изменением, о котором оно сообщает.

    Строку отправляет отдельный процесс и сразу удаляет, поэтому таблица почти всегда пуста и индекс ей не нужен.
    ``id`` выдаёт база, а не код: по нему строки отправляются, и порядок не должен зависеть от часов процесса.

    ``expires_at`` — после этого времени сообщение уже не нужно и удаляется без отправки; ``None`` — нужно всегда.
    """

    __abstract__ = True
    __tablename__ = "outbox_browser_messages"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), primary_key=True)
    channel: Mapped[str] = mapped_column(sa.Text)
    data: Mapped[DictStrAny] = mapped_column(JSONB)
    expires_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True))
