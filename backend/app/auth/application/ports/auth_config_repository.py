from typing import Protocol

from app.auth.domain.entities import AuthConfigEntity

__all__ = ["AuthConfigRepositoryPort"]


class AuthConfigRepositoryPort(Protocol):
    """Версии конфига auth: строки только добавляются, текущая — с наибольшим номером."""

    async def find_latest_auth_config(self) -> AuthConfigEntity | None:
        """
        Находит последнюю версию конфига.

        Scenarios:
            - отправка и ввод кода в диалоге «Подтвердите email»
            - регистрация, вход и обновление сессии: срок жизни нового refresh-токена
            - ночная чистка истёкших сессий, истёкших кодов и отправленных событий
            - начальное значение при развёртывании: есть ли уже конфиг
            - экран правки конфига auth у администратора и сохранение правки

        Returns:
            Последняя версия; ``None``, если конфиг ещё не записан
        """
        ...

    async def insert_auth_config(self, auth_config_entity: AuthConfigEntity) -> None:
        """
        Записывает новую версию конфига.

        Scenarios:
            - начальное значение при развёртывании
            - правка конфига администратором

        Args:
            auth_config_entity: Новая версия конфига

        Raises:
            ConfigVersionConflictError: Версия с таким номером уже есть
        """
        ...
