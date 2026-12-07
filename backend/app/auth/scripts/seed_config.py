"""CLI начального конфига auth: ``python -m app.auth.scripts.seed_config``."""

import asyncio
from pathlib import Path
from typing import Final

from app.auth.application.ports.auth_config_repository import AuthConfigSnapshot
from app.auth.application.schemas.commands import SeedAuthConfigCommand
from app.auth.application.services.auth_config import AuthConfigService
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.enums import AppEnvEnum
from app.shared.infra.db.postgres.component import SessionMaker, SqlAlchemyComponent
from app.shared.infra.di.lifecycle import run_components
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.logging import configure_logging
from app.shared.settings import settings

_DEFAULTS_PATH: Final[Path] = Path(__file__).with_name("config_defaults.json")


async def main() -> None:
    """
    Записывает начальный конфиг auth из ``config_defaults.json``, если конфига ещё нет.

    Scenarios:
        - начальное значение конфига при развёртывании, до старта приложения
    """
    configure_logging(settings.ENVIRONMENT in (AppEnvEnum.LOCAL, AppEnvEnum.DEVELOPMENT))
    snapshot = AuthConfigSnapshot.model_validate_json(_DEFAULTS_PATH.read_text(encoding="utf-8"))

    registry = ComponentRegistry()
    async with (
        run_components(components=[SqlAlchemyComponent(settings)], registry=registry),
        registry.get(SessionMaker)() as session,
    ):
        auth_config_service = AuthConfigService(AuthUnitOfWork(session))
        await auth_config_service.seed_auth_config(SeedAuthConfigCommand(snapshot))


if __name__ == "__main__":
    asyncio.run(main())
