"""CLI начального конфига auth: ``python -m app.auth.scripts.seed_config``."""

import asyncio
from typing import Final

from app.auth.application.schemas.commands import SeedAuthConfigCommand
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.domain.value_objects import (
    AuthConfigSnapshot,
    EmailVerificationRules,
    OutboxEventRules,
    RefreshTokenRules,
)
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging
from app.shared.settings import settings

DEFAULT_SNAPSHOT: Final[AuthConfigSnapshot] = AuthConfigSnapshot(
    email_verification=EmailVerificationRules(
        ttl_minutes=15,
        max_attempts=5,
        resend_cooldown_seconds=60,
        retention_days=7,
    ),
    refresh_token=RefreshTokenRules(ttl_days=30, retention_days=7, reuse_window_seconds=30),
    outbox_event=OutboxEventRules(retention_days=7),
)


async def main() -> None:
    """
    Записывает начальный конфиг auth, если конфига ещё нет.

    Scenarios:
        - начальное значение конфига при развёртывании, до старта приложения
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))

    registry = ComponentRegistry()
    async with (
        run_components(components=[SqlAlchemyComponent(settings)], registry=registry),
        registry.get(SessionMaker)() as session,
    ):
        auth_config_service = AuthConfigService(AuthUnitOfWork(session))
        await auth_config_service.seed_auth_config(SeedAuthConfigCommand(DEFAULT_SNAPSHOT))


if __name__ == "__main__":
    asyncio.run(main())
