from app.media.domain.value_objects import MediaConfigSnapshot
from app.shared.versioned_config import BaseVersionedConfigEntity


class MediaConfigEntity(BaseVersionedConfigEntity[MediaConfigSnapshot]):
    """Версия конфига media: правила загрузки всех видов файлов."""
