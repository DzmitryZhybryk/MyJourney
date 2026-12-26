from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class GeoBaseDBModel(BaseDBModel):
    """Базовая модель домена geo: от неё наследуются все его модели, их таблицы лежат в схеме ``geo``."""

    __abstract__ = True

    metadata = domain_metadata("geo")
