"""CLI начального конфига домена users: ``python -m app.users.scripts.seed_config``."""

import asyncio
from typing import Final

from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging
from app.shared.settings import settings
from app.users.application.schemas.commands import SeedUsersConfigCommand
from app.users.application.services.users_config import UsersConfigService
from app.users.domain.value_objects import OutboxEventRules, UsersConfigSnapshot
from app.users.infra.uow import UserUnitOfWork

DEFAULT_SNAPSHOT: Final[UsersConfigSnapshot] = UsersConfigSnapshot(outbox_event=OutboxEventRules(retention_days=7))


async def main() -> None:
    """
    Записывает начальный конфиг домена users, если конфига ещё нет.

    Scenarios:
        - начальное значение конфига при развёртывании, до старта приложения
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))

    registry = ComponentRegistry()
    async with (
        run_components(components=[SqlAlchemyComponent(settings)], registry=registry),
        registry.get(SessionMaker)() as session,
    ):
        users_config_service = UsersConfigService(UserUnitOfWork(session))
        await users_config_service.seed_users_config(SeedUsersConfigCommand(DEFAULT_SNAPSHOT))


if __name__ == "__main__":
    asyncio.run(main())
