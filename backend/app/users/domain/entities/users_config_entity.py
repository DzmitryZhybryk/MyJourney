from app.shared.versioned_config import BaseVersionedConfigEntity
from app.users.domain.value_objects import UsersConfigSnapshot


class UsersConfigEntity(BaseVersionedConfigEntity[UsersConfigSnapshot]):
    """
    Версия конфига домена users: правила событий для других модулей.

    Одна на всё приложение, правит её администратор. Личные настройки пользователя (язык, тема) — не здесь.
    """
