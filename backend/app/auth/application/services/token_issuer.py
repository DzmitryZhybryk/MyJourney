import secrets
from typing import Final

from pydantic import SecretStr

from app.auth.application.ports.access_token_signer import AccessTokenSignerPort
from app.auth.application.schemas.metadata import ClientMetadata
from app.auth.application.schemas.results import IssuedRefreshToken, TokenPair
from app.auth.domain.entities import AuthSessionEntity, RefreshTokenEntity, UserCredentialsEntity
from app.auth.domain.permissions import expand_permissions
from app.shared.infra.crypto import DeterministicHasherPort
from app.shared.infra.jwt import AccessTokenClaims

_REFRESH_TOKEN_SECRET_BYTES: Final[int] = 32


class TokenIssuer:
    """
    Выпускает access/refresh-токены и собирает финальную пару для presentation-слоя.

    Инкапсулирует три детали выпуска, которые AuthService использовать должен,
    но знать про их устройство — нет: генерацию случайного refresh-секрета,
    его детерминированный hash для хранения в БД и подпись JWT access-токена.
    """

    def __init__(
        self,
        *,
        deterministic_hasher: DeterministicHasherPort,
        access_token_signer: AccessTokenSignerPort,
    ) -> None:
        self._deterministic_hasher = deterministic_hasher
        self._access_token_signer = access_token_signer

    def hash_refresh_secret(self, refresh_secret: str) -> str:
        """
        Возвращает детерминированный hash plaintext-секрета для поиска в БД.

        Из cookie приходит plaintext, а в БД лежит только hash — нужно посчитать тот же hash,
        чтобы найти соответствующий ``RefreshTokenEntity``.

        Scenarios:
            - выход из аккаунта
            - обновление сессии по refresh-cookie

        Args:
            refresh_secret: Plaintext-секрет из cookie

        Returns:
            Hex-строка hash'а, по которой ищется запись в refresh_tokens
        """
        return self._deterministic_hasher.digest(refresh_secret)

    def issue_refresh_token(
        self,
        *,
        auth_session_entity: AuthSessionEntity,
        client_metadata: ClientMetadata,
    ) -> tuple[str, RefreshTokenEntity]:
        """
        Генерирует plaintext-секрет и доменную сущность refresh-токена в сессии.

        Plaintext уходит в HttpOnly cookie, в БД лежит только его
        детерминированный hash — компрометация дампа БД не даёт rerun'нуть
        существующие сессии без знания самого секрета.

        Scenarios:
            - регистрация
            - вход
            - обновление сессии: старый токен меняется на новый

        Args:
            auth_session_entity: Сессия, в которой выдаём токен (источник срока)
            client_metadata: IP/user-agent для аудита

        Returns:
            Кортеж ``(plaintext-секрет, RefreshTokenEntity готовый к insert'у)``
        """
        plaintext = secrets.token_urlsafe(_REFRESH_TOKEN_SECRET_BYTES)
        refresh_token_entity = RefreshTokenEntity.create(
            session_id=auth_session_entity.session_id,
            token_hash=self._deterministic_hasher.digest(plaintext),
            expires_at=auth_session_entity.expires_at,
            ip_address=client_metadata.ip_address,
            user_agent=client_metadata.user_agent,
        )
        return plaintext, refresh_token_entity

    def build_token_pair(
        self,
        *,
        user_credentials_entity: UserCredentialsEntity,
        refresh_secret: str,
        auth_session_entity: AuthSessionEntity,
    ) -> TokenPair:
        """
        Собирает ``TokenPair`` из credentials, plaintext-секрета и сессии.

        Scenarios:
            - регистрация
            - вход
            - обновление сессии

        Args:
            user_credentials_entity: Доменная сущность учётных данных (нужна для role + email_verified в JWT)
            refresh_secret: Plaintext-секрет refresh-токена
            auth_session_entity: Сессия токена (источник ``expires_at`` cookie)

        Returns:
            Готовый к отдаче через presentation-слой результат
        """
        access_token = self._access_token_signer.sign_access_token(
            AccessTokenClaims(
                user_id=user_credentials_entity.user_id,
                role=user_credentials_entity.role.value,
                plan=user_credentials_entity.plan.value,
                permissions=expand_permissions(
                    role=user_credentials_entity.role,
                    plan=user_credentials_entity.plan,
                ),
                email_verified=user_credentials_entity.is_email_verified,
            ),
        )
        return TokenPair(
            access_token=SecretStr(access_token),
            refresh_token=IssuedRefreshToken(
                secret=SecretStr(refresh_secret),
                expires_at=auth_session_entity.expires_at,
            ),
        )
