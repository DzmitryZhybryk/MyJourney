from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.types import DictStrAny
from app.shared.versioned_config.models import BaseVersionedConfigModel


class AuthConfigVersion(BaseVersionedConfigModel, AuthBaseDBModel):
    """Версия конфига auth: правила кода подтверждения, сессий и событий для других модулей."""

    __tablename__ = "auth_config"

    config: Mapped[DictStrAny] = mapped_column(JSONB)
