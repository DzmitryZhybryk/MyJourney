from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_config_repository import AuthConfigRepositoryPort
from app.auth.domain.entities import AuthConfigEntity
from app.auth.domain.value_objects import (
    AuthConfigSnapshot,
    EmailVerificationRules,
    OutboxEventRules,
    RefreshTokenRules,
)
from app.auth.infra.models import AuthConfigVersion
from app.shared.domain.exceptions import FieldTypeError
from app.shared.versioned_config import ConfigUnreadableError
from app.shared.versioned_config.repository import BaseVersionedConfigRepository


class AuthConfigRepository(BaseVersionedConfigRepository[AuthConfigVersion], AuthConfigRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=AuthConfigVersion)

    async def find_latest_auth_config(self) -> AuthConfigEntity | None:
        auth_config_model = await self._find_latest_config()
        return self._to_entity(auth_config_model) if auth_config_model else None

    async def insert_auth_config(self, auth_config_entity: AuthConfigEntity) -> None:
        snapshot = auth_config_entity.snapshot
        await self._insert_config(
            config_entity=auth_config_entity,
            config={
                "email_verification": {
                    "ttl_minutes": snapshot.email_verification.ttl_minutes,
                    "max_attempts": snapshot.email_verification.max_attempts,
                    "resend_cooldown_seconds": snapshot.email_verification.resend_cooldown_seconds,
                    "retention_days": snapshot.email_verification.retention_days,
                },
                "refresh_token": {
                    "ttl_days": snapshot.refresh_token.ttl_days,
                    "retention_days": snapshot.refresh_token.retention_days,
                    "reuse_window_seconds": snapshot.refresh_token.reuse_window_seconds,
                },
                "outbox_event": {"retention_days": snapshot.outbox_event.retention_days},
            },
        )

    def _to_entity(self, auth_config_model: AuthConfigVersion) -> AuthConfigEntity:
        """
        Конвертирует ORM-модель в доменную сущность; ключи JSON, которых снапшот не знает, не читаются.

        Scenarios:
            - любое чтение конфига auth

        Args:
            auth_config_model: ORM-модель из БД

        Returns:
            Доменная сущность версии конфига

        Raises:
            ConfigUnreadableError: Строка не той формы, что читает код: нет поля, не тот тип, группа — не объект
        """
        try:
            email_verification = auth_config_model.config["email_verification"]
            refresh_token = auth_config_model.config["refresh_token"]
            return AuthConfigEntity(
                version=auth_config_model.version,
                snapshot=AuthConfigSnapshot(
                    email_verification=EmailVerificationRules(
                        ttl_minutes=email_verification["ttl_minutes"],
                        max_attempts=email_verification["max_attempts"],
                        resend_cooldown_seconds=email_verification["resend_cooldown_seconds"],
                        retention_days=email_verification["retention_days"],
                    ),
                    refresh_token=RefreshTokenRules(
                        ttl_days=refresh_token["ttl_days"],
                        retention_days=refresh_token["retention_days"],
                        reuse_window_seconds=refresh_token["reuse_window_seconds"],
                    ),
                    outbox_event=OutboxEventRules(
                        retention_days=auth_config_model.config["outbox_event"]["retention_days"]
                    ),
                ),
                created_at=auth_config_model.created_at,
                created_by=auth_config_model.created_by,
            )
        except (KeyError, TypeError, FieldTypeError) as err:
            raise ConfigUnreadableError(
                table=auth_config_model.__tablename__, version=auth_config_model.version, cause=err
            ) from err
