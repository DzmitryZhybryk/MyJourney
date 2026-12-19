from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class JourneysBaseDBModel(BaseDBModel):
    """Базовая модель домена journeys: от неё наследуются все его модели, их таблицы лежат в схеме ``journeys``."""

    __abstract__ = True

    metadata = domain_metadata("journeys")
