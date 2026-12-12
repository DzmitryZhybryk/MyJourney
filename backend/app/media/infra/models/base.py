from app.shared.infra.db.postgres.metadata import domain_metadata
from app.shared.infra.db.postgres.models import BaseDBModel


class MediaBaseDBModel(BaseDBModel):
    """Базовая модель домена media: от неё наследуются все его модели, их таблицы лежат в схеме ``media``."""

    __abstract__ = True

    metadata = domain_metadata("media")
