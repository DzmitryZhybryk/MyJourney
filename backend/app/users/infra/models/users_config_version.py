from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.types import DictStrAny
from app.shared.versioned_config.models import BaseVersionedConfigModel
from app.users.infra.models.base import UsersBaseDBModel


class UsersConfigVersion(BaseVersionedConfigModel, UsersBaseDBModel):
    """Версия конфига домена users: правила событий для других модулей."""

    __tablename__ = "users_config"

    config: Mapped[DictStrAny] = mapped_column(JSONB)
