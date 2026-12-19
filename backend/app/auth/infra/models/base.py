from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class AuthBaseDBModel(BaseDBModel):
    """Базовая модель домена auth: от неё наследуются все его модели, их таблицы лежат в схеме ``auth``."""

    __abstract__ = True

    metadata = domain_metadata("auth")
