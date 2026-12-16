import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel


class AuthSession(AuthBaseDBModel):
    """
    Сессия пользователя: один вход или регистрация на одном устройстве.

    Живёт, пока её продлевает обновление токена; отзыв сессии гасит все её refresh-токены.

    Индексы:
        ``user_id``: запроса по нему пока нет. Нужен каскадному удалению учётных данных: под внешний
            ключ Postgres индекс сам не строит.
        ``expires_at``: чистка истёкших сессий удаляет строки по нему.

    Ограничения:
        ``user_id``: ``CASCADE`` — сессии не мешают удалить учётные данные и уходят вместе с ними.
            Физического удаления учётных данных пока нет, а пометка ``deleted_at`` каскад не запускает.
    """

    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_credentials.user_id", ondelete="CASCADE"),
        index=True,
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
