import datetime as dt
from functools import cache

import jwt

from app.auth.application.ports.access_token_signer import AccessTokenSignerPort
from app.shared.infra.jwt import AccessTokenClaims
from app.shared.infra.jwt.schemas import AccessTokenPayload
from app.shared.settings import settings


class JWTAccessTokenSigner(AccessTokenSignerPort):
    """Реализация ``AccessTokenSignerPort``: подписывает access-токен закрытым ключом."""

    def __init__(
        self,
        *,
        private_key: str,
        algorithm: str,
        issuer: str,
        audience: str,
        access_token_expire_minutes: int,
    ) -> None:
        self._private_key = private_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._audience = audience
        self._expire_minutes = access_token_expire_minutes

    def sign_access_token(self, claims: AccessTokenClaims) -> str:
        now = dt.datetime.now(tz=dt.UTC)
        payload = AccessTokenPayload(
            sub=claims.user_id,
            role=claims.role,
            plan=claims.plan,
            email_verified=claims.email_verified,
            permissions=sorted(claims.permissions),
            iss=self._issuer,
            aud=self._audience,
            iat=int(now.timestamp()),
            exp=int((now + dt.timedelta(minutes=self._expire_minutes)).timestamp()),
        )
        return jwt.encode(payload.model_dump(mode="json"), self._private_key, algorithm=self._algorithm)


@cache
def get_access_token_signer() -> JWTAccessTokenSigner:
    """
    Возвращает singleton ``JWTAccessTokenSigner`` с закрытым ключом из настроек.

    Scenarios:
        - выдача пары токенов: регистрация, вход, обновление сессии
    """
    return JWTAccessTokenSigner(
        private_key=settings.JWT_PRIVATE_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
        issuer=settings.JWT_ISSUER,
        audience=settings.JWT_AUDIENCE,
        access_token_expire_minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
    )
