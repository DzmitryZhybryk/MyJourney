from typing import Protocol

from app.shared.infra.jwt import AccessTokenClaims

__all__ = ["AccessTokenSignerPort"]


class AccessTokenSignerPort(Protocol):
    """
    Протокол подписи access-токена.

    Подпись отделена от проверки: тому, кто выдаёт токены, проверка не нужна, а значит и
    зависимость от неё.
    """

    def sign_access_token(self, claims: AccessTokenClaims) -> str:
        """
        Подписывает access-токен пользователя.

        Scenarios:
            - выдача пары токенов: регистрация, вход, обновление сессии

        Args:
            claims: Содержимое токена

        Returns:
            Подписанный JWT
        """
        ...
