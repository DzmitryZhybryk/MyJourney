from app.auth.domain.value_objects import AuthConfigSnapshot
from app.shared.versioned_config import BaseVersionedConfigEntity


class AuthConfigEntity(BaseVersionedConfigEntity[AuthConfigSnapshot]):
    """Версия конфига auth: правила кода подтверждения, сессий и событий для других модулей."""
