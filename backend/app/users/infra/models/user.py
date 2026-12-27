import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.infra.db.postgres.models import DateTimeMixin
from app.users.infra.models.base import UsersBaseDBModel


class User(DateTimeMixin, UsersBaseDBModel):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(sa.String(50))
    terms_accepted_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True))
    marketing_emails_consent: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int]
