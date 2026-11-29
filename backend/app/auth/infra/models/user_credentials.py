import datetime as dt
import uuid

from sqlalchemy import DateTime, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.infra.db.postgres.models import DateTimeMixin


class UserCredentials(DateTimeMixin, AuthBaseDBModel):
    """
    Учётные данные аккаунта: email, имя пользователя, хеш пароля, роль и тариф.

    Индексы:
        ix_user_credentials_email_lower, ix_user_credentials_username_lower: один аккаунт на email и
            на имя без учёта регистра — ``Foo@x.com`` и ``foo@x.com`` один адрес. Регистрация
            проверяет занятость сама, но две параллельные проходят проверку обе — вторую
            останавливает индекс. По ``lower(...)``, а не по колонке: так ищут вход и регистрация,
            и индекс по самой колонке они бы не взяли.
    """

    __tablename__ = "user_credentials"
    __table_args__ = (
        Index("ix_user_credentials_email_lower", text("lower(email)"), unique=True),
        Index("ix_user_credentials_username_lower", text("lower(username)"), unique=True),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    username: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(String(20))
    plan: Mapped[str] = mapped_column(String(20))
    email_verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    version: Mapped[int]
