from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class UsersBaseDBModel(BaseDBModel):
    """Базовая модель домена users: от неё наследуются все его модели, их таблицы лежат в схеме ``users``."""

    __abstract__ = True

    metadata = domain_metadata("users")
