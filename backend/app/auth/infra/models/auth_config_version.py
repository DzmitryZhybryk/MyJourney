from sqlalchemy.orm import Mapped, mapped_column

from app.auth.application.ports.auth_config_repository import AuthConfigSnapshot
from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.infra.db.postgres.jsonb import PydanticJSONB
from app.shared.versioned_config.models import VersionedConfigModel


class AuthConfigVersion(VersionedConfigModel, AuthBaseDBModel):
    """Версия конфига auth: правила кода подтверждения и сессий."""

    __tablename__ = "auth_config"

    config: Mapped[AuthConfigSnapshot] = mapped_column(PydanticJSONB(AuthConfigSnapshot))
