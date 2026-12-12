from functools import cache

import jwt
from pydantic import ValidationError

from app.shared.infra.jwt.claims import AccessTokenClaims
from app.shared.infra.jwt.exceptions import JWTDecodeError
from app.shared.infra.jwt.schemas import AccessTokenPayload
from app.shared.settings import settings


class JWTAccessTokenVerifier:
    """Проверка access-токенов запроса открытым ключом."""

    def __init__(self, *, public_key: str, algorithm: str, issuer: str, audience: str) -> None:
        self._public_key = public_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._audience = audience

    def verify_access_token(self, token: str) -> AccessTokenClaims:
        """
        Проверяет access-токен и возвращает его содержимое.

        Все ошибки PyJWT (истёкший срок, чужая подпись или алгоритм, чужой издатель или аудитория,
        искажённый формат) и claim неверного типа оборачиваются в ``JWTDecodeError`` — инкапсулируем
        зависимость от pyjwt в инфраструктурном слое, presentation работает только с этим типом.

        Scenarios:
            - любой эндпоинт, которому нужен текущий пользователь или право

        Args:
            token: Plaintext JWT access-токен из заголовка Authorization

        Returns:
            Содержимое токена

        Raises:
            JWTDecodeError: Токен не проходит проверку или claim отсутствует/неверного типа
        """
        try:
            raw_payload = jwt.decode(
                token,
                self._public_key,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                audience=self._audience,
            )
            payload = AccessTokenPayload.model_validate(raw_payload)
        except (jwt.PyJWTError, ValidationError) as exc:
            raise JWTDecodeError() from exc

        return AccessTokenClaims(
            user_id=payload.sub,
            role=payload.role,
            plan=payload.plan,
            permissions=frozenset(payload.permissions),
            email_verified=payload.email_verified,
        )


@cache
def get_access_token_verifier() -> JWTAccessTokenVerifier:
    """
    Возвращает singleton ``JWTAccessTokenVerifier`` с открытым ключом из настроек.

    Scenarios:
        - любой эндпоинт, которому нужен текущий пользователь
    """
    return JWTAccessTokenVerifier(
        public_key=settings.JWT_PUBLIC_KEY,
        algorithm=settings.JWT_ALGORITHM,
        issuer=settings.JWT_ISSUER,
        audience=settings.JWT_AUDIENCE,
    )
