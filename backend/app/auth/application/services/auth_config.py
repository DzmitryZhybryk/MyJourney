from uuid import UUID

from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.schemas.commands import SeedAuthConfigCommand, UpdateAuthConfigCommand
from app.auth.application.schemas.results import GetAuthConfigResult
from app.auth.domain.entities import AuthConfigEntity
from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError, ConfigVersionConflictError

logger = get_logger(__name__)


class AuthConfigService:
    """Изменяемый конфиг auth: правила кода подтверждения, сессий и событий для других модулей."""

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

            auth_config_entity = AuthConfigEntity.create(command.snapshot)
            try:
                await self._uow.auth_config_repository.insert_auth_config(auth_config_entity)
            except ConfigVersionConflictError:
                logger.info("auth.config_seed_skipped", reason="concurrent_seed")
                return

            await self._uow.commit()

        logger.info("auth.config_seeded", version=auth_config_entity.version)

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
            auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()

        if auth_config_entity is None:
            raise ConfigMissingError(domain="auth")

        return GetAuthConfigResult(
            version=auth_config_entity.version,
            snapshot=auth_config_entity.snapshot,
            created_at=auth_config_entity.created_at,
            created_by=auth_config_entity.created_by,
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
            latest_auth_config_entity = await self._uow.auth_config_repository.find_latest_auth_config()
            if latest_auth_config_entity is None:
                raise ConfigMissingError(domain="auth")

            revised_auth_config_entity = latest_auth_config_entity.revise(
                edited_version=command.edited_version,
                snapshot=command.snapshot,
                edited_by=user_id,
            )
            if command.snapshot == latest_auth_config_entity.snapshot:
                return

            await self._uow.auth_config_repository.insert_auth_config(revised_auth_config_entity)
            await self._uow.commit()
