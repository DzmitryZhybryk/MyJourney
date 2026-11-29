from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class BackofficeBaseDBModel(BaseDBModel):
    """Базовая модель домена backoffice: от неё наследуются все его модели, их таблицы лежат в схеме ``backoffice``."""

    __abstract__ = True

    metadata = domain_metadata("backoffice")
