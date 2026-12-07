from uuid import UUID

from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.schemas.commands import SeedAuthConfigCommand, UpdateAuthConfigCommand
from app.auth.application.schemas.results import GetAuthConfigResult
from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError, ConfigVersionConflictError, next_config_version

logger = get_logger(__name__)


class AuthConfigService:
    """Изменяемый конфиг auth: правила кода подтверждения и сессий."""

    def __init__(self, uow: AuthUnitOfWorkPort) -> None:
        """
        Args:
            uow: Транзакция и репозиторий конфига
        """
        self._uow = uow

    async def seed_auth_config(self, command: SeedAuthConfigCommand) -> None:
        """
        Записывает начальный конфиг версией 1, если конфига ещё нет; существующий не трогает.

        Наличие проверяется чтением, а не попыткой вставки: конфликт ключа Postgres пишет в свой лог как
        ERROR, и обычный деплой выглядел бы сбоем. Конфликт всё же возможен, если параллельный запуск
        успел раньше, — это не ошибка.

        Scenarios:
            - начальное значение конфига при развёртывании, до старта приложения

        Args:
            command: Начальный конфиг
        """
        async with self._uow.transaction():
            if await self._uow.auth_config_repository.find_latest_auth_config() is not None:
                logger.info("auth.config_seed_skipped", reason="config_exists")
                return

            try:
                await self._uow.auth_config_repository.insert_auth_config(
                    version=1,
                    snapshot=command.snapshot,
                    created_by=None,
                )
            except ConfigVersionConflictError:
                logger.info("auth.config_seed_skipped", reason="concurrent_seed")
                return

            await self._uow.commit()

        logger.info("auth.config_seeded", version=1)

    async def get_auth_config(self) -> GetAuthConfigResult:
        """
        Отдаёт последнюю версию конфига целиком: значения, номер версии, когда и кем записана.

        Scenarios:
            - экран правки конфига auth у администратора

        Returns:
            Последняя версия конфига

        Raises:
            ConfigMissingError: Конфиг ещё не записан
        """
        async with self._uow.transaction():
            stored_auth_config = await self._uow.auth_config_repository.find_latest_auth_config()

        if stored_auth_config is None:
            raise ConfigMissingError(domain="auth")

        return GetAuthConfigResult(
            version=stored_auth_config.version,
            snapshot=stored_auth_config.snapshot,
            created_at=stored_auth_config.created_at,
            created_by=stored_auth_config.created_by,
        )

    async def update_auth_config(self, *, user_id: UUID, command: UpdateAuthConfigCommand) -> None:
        """
        Записывает новый конфиг следующей версией, если правили последнюю; конфиг без изменений не пишется.

        Scenarios:
            - администратор сохраняет конфиг auth

        Args:
            user_id: Администратор, который правит конфиг
            command: Новый конфиг и версия, с которой его правили

        Raises:
            ConfigMissingError: Конфиг ещё не записан
            ConfigVersionConflictError: Правили не последнюю версию, или её записали параллельно
        """
        async with self._uow.transaction():
            latest_auth_config = await self._uow.auth_config_repository.find_latest_auth_config()
            if latest_auth_config is None:
                raise ConfigMissingError(domain="auth")

            version = next_config_version(
                latest_version=latest_auth_config.version,
                edited_version=command.edited_version,
            )
            if command.snapshot == latest_auth_config.snapshot:
                return

            await self._uow.auth_config_repository.insert_auth_config(
                version=version,
                snapshot=command.snapshot,
                created_by=user_id,
            )
            await self._uow.commit()
