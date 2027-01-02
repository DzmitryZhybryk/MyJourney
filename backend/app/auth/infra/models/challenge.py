import datetime as dt
import uuid
from typing import Final

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.infra.db.postgres.models import DateTimeMixin


class Challenge(DateTimeMixin, AuthBaseDBModel):
    """
    Одноразовый код, отправленный пользователю на проверку: например, подтверждение email.

    Индексы:
        ix_challenges_active_user_id_type: у пользователя не больше одного живого кода каждого
            типа — повторная отправка шлёт тот же код, а не второй. Держит это БД: ``FOR UPDATE``
            не блокирует строку, которой ещё нет, и из двух параллельных первых отправок вторая
            падает здесь. Предикат ``used_at IS NULL``: использованные и сожжённые коды остаются в
            таблице и новому не мешают. По нему же ищется живой код при вводе и повторной отправке.

    Ограничения:
        ``user_id``: ``CASCADE`` — код без учётных данных ничего не подтверждает и уходит вместе с ними.
    """

    __tablename__ = "challenges"

    ACTIVE_USER_ID_TYPE_INDEX_NAME: Final[str] = "ix_challenges_active_user_id_type"
    __table_args__ = (
        sa.Index(
            ACTIVE_USER_ID_TYPE_INDEX_NAME,
            "user_id",
            "challenge_type",
            unique=True,
            postgresql_where=sa.text("used_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("user_credentials.user_id", ondelete="CASCADE"),
    )
    challenge_type: Mapped[str] = mapped_column(sa.String(32))
    code_ciphertext: Mapped[str] = mapped_column(sa.Text())
    expires_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True))
    last_sent_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    used_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True), default=None)
