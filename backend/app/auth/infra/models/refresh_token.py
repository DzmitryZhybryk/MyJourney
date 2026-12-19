import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel


class RefreshToken(AuthBaseDBModel):
    """
    Одноразовый refresh-токен сессии: хеш секрета из cookie.

    Обновление сессии помечает токен использованным и выпускает следующий. ``expires_at`` — срок
    сессии на момент выпуска: до него браузер может прислать этот токен. Принимать ли токен, решает
    срок сессии, а не его.

    Индексы:
        ``session_id``: каскадное удаление токенов вместе с сессией: под внешний ключ Postgres индекс
            сам не строит. Им же обновление сессии при повторе токена ищет последний обменянный
            токен сессии.
        ``expires_at``: чистка удаляет строки по нему. Использованный токен хранится, пока его ещё
            может прислать браузер: повтор такого токена вне окна прощения — сигнал кражи.

    Ограничения:
        ``token_hash``: unique — каждый refresh ищет токен по хешу секрета, и найтись должна ровно
            одна строка; индекс этого ограничения и обслуживает поиск.
        ``session_id``: ``CASCADE`` — токены уходят вместе со своей сессией.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"),
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    used_user_agent: Mapped[str | None] = mapped_column(String(512), default=None)
    ip_address: Mapped[str | None] = mapped_column(String(45), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(512), default=None)
