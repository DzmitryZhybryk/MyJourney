from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.media.infra.models.base import MediaBaseDBModel
from app.shared.types import DictStrAny
from app.shared.versioned_config.models import BaseVersionedConfigModel


class MediaConfigVersion(BaseVersionedConfigModel, MediaBaseDBModel):
    """Версия конфига media: правила загрузки всех видов файлов."""

    __tablename__ = "media_config"

    config: Mapped[DictStrAny] = mapped_column(JSONB)
