from enum import StrEnum


class PermissionEnum(StrEnum):
    """
    Права, которые может нести access-токен: их выдаёт домен учётных записей, требуют маршруты.

    Значение — ``<домен>.<ресурс>.<действие>``, имя члена — то же значение заглавными через подчёркивание.
    """

    MEDIA_CONFIG_READ = "media.config.read"
    MEDIA_CONFIG_EDIT = "media.config.edit"
    AUTH_ACCOUNTS_READ = "auth.accounts.read"
    AUTH_CONFIG_READ = "auth.config.read"
    AUTH_CONFIG_EDIT = "auth.config.edit"
    AUTH_ROLES_EDIT = "auth.roles.edit"
    USERS_CONFIG_READ = "users.config.read"
    USERS_CONFIG_EDIT = "users.config.edit"
    BACKOFFICE_ACCOUNTS_READ = "backoffice.accounts.read"
