from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.shared.infra.jwt.claims import AccessTokenClaims
from app.shared.infra.jwt.exceptions import InvalidAccessTokenError, JWTDecodeError
from app.shared.infra.jwt.verifier import JWTAccessTokenVerifier, get_access_token_verifier
from app.shared.logging import bind_log_context

bearer_scheme = HTTPBearer(auto_error=False)


def access_token_verifier_dependency() -> JWTAccessTokenVerifier:
    return get_access_token_verifier()


async def current_user_claims_dependency(
    *,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    access_token_verifier: Annotated[JWTAccessTokenVerifier, Depends(access_token_verifier_dependency)],
) -> AccessTokenClaims:
    """
    Проверяет Bearer access-токен и привязывает ``user_id`` к строкам лога запроса.

    Заголовок ``Authorization: Bearer <token>`` обязателен — отсутствие
    или невалидный токен (истёкший срок, искажённый формат, чужой ключ,
    издатель или аудитория, claim неверного типа) приводят к 401 ``InvalidAccessTokenError``.

    Функция асинхронная намеренно: синхронную зависимость FastAPI выполняет в потоке с копией
    контекста, и привязанный к логу ``user_id`` пропал бы вместе с копией.

    Живёт в shared, а не в presentation домена, выдающего токены: это инфраструктура аутентификации
    запроса, общая для всех доменов, — иначе каждый presentation-слой зависел бы
    от этого домена и замыкал цикл с теми, кого тот вызывает сам.

    Scenarios:
        - любой эндпоинт, которому нужен текущий пользователь или право

    Args:
        credentials: Распарсенный ``Authorization`` (или ``None`` если заголовка нет)
        access_token_verifier: Проверка access-токена

    Returns:
        Содержимое токена

    Raises:
        InvalidAccessTokenError: Заголовок отсутствует или токен не прошёл валидацию
    """
    if credentials is None:
        raise InvalidAccessTokenError()

    try:
        claims = access_token_verifier.verify_access_token(credentials.credentials)
    except JWTDecodeError as exc:
        raise InvalidAccessTokenError() from exc

    bind_log_context(user_id=claims.user_id)
    return claims


async def current_user_id_dependency(
    claims: Annotated[AccessTokenClaims, Depends(current_user_claims_dependency)],
) -> UUID:
    """
    Возвращает ``user_id`` из Bearer access-токена.

    Scenarios:
        - любой эндпоинт, которому нужен текущий пользователь

    Args:
        claims: Содержимое токена

    Returns:
        UUID пользователя из claim'а ``sub``
    """
    return claims.user_id
