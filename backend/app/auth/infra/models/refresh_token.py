import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.infra.db.postgres.models import DateTimeMixin


class RefreshToken(DateTimeMixin, AuthBaseDBModel):
    """
    Сессия пользователя: хеш refresh-секрета из cookie, срок жизни и отзыв.

    Индексы:
        ``user_id``: отзыв всех активных сессий пользователя, когда предъявлен уже отозванный
            секрет. Нужен и каскадному удалению: под внешний ключ Postgres индекс сам не строит.
        ``expires_at``: под фоновую чистку истёкших сессий; самой чистки пока нет.

    Ограничения:
        ``token_hash``: unique — каждый refresh ищет сессию по хешу секрета, и найтись должна ровно
            одна; индекс этого ограничения и обслуживает поиск.
        ``user_id``: ``CASCADE`` — сессии не мешают удалить учётные данные и уходят вместе с ними.
            Физического удаления учётных данных пока нет, а пометка ``deleted_at`` каскад не запускает.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_credentials.user_id", ondelete="CASCADE"),
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    ip_address: Mapped[str | None] = mapped_column(String(45), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(512), default=None)
