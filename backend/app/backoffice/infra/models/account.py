import datetime as dt
import uuid
from typing import Final

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.backoffice.infra.models.base import BackofficeBaseDBModel


class Account(BackofficeBaseDBModel):
    """
    Строка списка аккаунтов в админке: копия полей аккаунта и профиля, собранная из событий.

    Индексы:
        ix_accounts_registered_at_user_id: страница списка «свежие регистрации сверху». ``NULLS LAST``
            повторяет запрос: строка, до которой событие с датой регистрации ещё не дошло, уходит в
            конец. ``user_id`` — второй ключ, без него строки с одной датой менялись бы местами между
            страницами. Обратный порядок индекс не обслуживает: ``ASC NULLS LAST`` — не обратный
            проход ``DESC NULLS LAST``, его Postgres сортирует.
        ix_accounts_email_trgm, ix_accounts_display_name_trgm: фильтры «email содержит» и «имя
            содержит» (``ILIKE '%q%'``) — подстроку в середине btree не ищет, триграммный GIN ищет.
    """

    __tablename__ = "accounts"

    REGISTERED_AT_USER_ID_INDEX_NAME: Final[str] = "ix_accounts_registered_at_user_id"
    EMAIL_TRGM_INDEX_NAME: Final[str] = "ix_accounts_email_trgm"
    DISPLAY_NAME_TRGM_INDEX_NAME: Final[str] = "ix_accounts_display_name_trgm"
    __table_args__ = (
        sa.Index(REGISTERED_AT_USER_ID_INDEX_NAME, sa.text("registered_at DESC NULLS LAST"), sa.text("user_id DESC")),
        sa.Index(EMAIL_TRGM_INDEX_NAME, "email", postgresql_using="gin", postgresql_ops={"email": "gin_trgm_ops"}),
        sa.Index(
            DISPLAY_NAME_TRGM_INDEX_NAME,
            "display_name",
            postgresql_using="gin",
            postgresql_ops={"display_name": "gin_trgm_ops"},
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)

    email: Mapped[str | None]
    username: Mapped[str | None]
    role: Mapped[str | None]
    plan: Mapped[str | None]
    email_verified_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    registered_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    deleted_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    auth_version: Mapped[int | None]

    display_name: Mapped[str | None]
    marketing_emails_consent: Mapped[bool | None]
    terms_accepted_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    users_version: Mapped[int | None]
