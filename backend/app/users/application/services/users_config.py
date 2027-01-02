from uuid import UUID

from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError, ConfigVersionConflictError
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort
from app.users.application.schemas.commands import SeedUsersConfigCommand, UpdateUsersConfigCommand
from app.users.application.schemas.results import GetUsersConfigResult
from app.users.domain.entities import UsersConfigEntity

logger = get_logger(__name__)


class UsersConfigService:
    """Изменяемый конфиг домена users: правила событий для других модулей."""

    def __init__(self, uow: UserUnitOfWorkPort) -> None:
        """
        Args:
            uow: Транзакция и репозиторий конфига
        """
        self._uow = uow

    async def seed_users_config(self, command: SeedUsersConfigCommand) -> None:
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
            if await self._uow.users_config_repository.find_latest_users_config() is not None:
                logger.info("users.config_seed_skipped", reason="config_exists")
                return

            users_config_entity = UsersConfigEntity.create(command.snapshot)
            try:
                await self._uow.users_config_repository.insert_users_config(users_config_entity)
            except ConfigVersionConflictError:
                logger.info("users.config_seed_skipped", reason="concurrent_seed")
                return

            await self._uow.commit()

        logger.info("users.config_seeded", version=users_config_entity.version)

    async def get_users_config(self) -> GetUsersConfigResult:
        """
        Отдаёт последнюю версию конфига целиком: значения, номер версии, когда и кем записана.

        Scenarios:
            - экран правки конфига users у администратора

        Returns:
            Последняя версия конфига

        Raises:
            ConfigMissingError: Конфиг ещё не записан
        """
        async with self._uow.transaction():
            users_config_entity = await self._uow.users_config_repository.find_latest_users_config()

        if users_config_entity is None:
            raise ConfigMissingError(domain="users")

        return GetUsersConfigResult(
            version=users_config_entity.version,
            snapshot=users_config_entity.snapshot,
            created_at=users_config_entity.created_at,
            created_by=users_config_entity.created_by,
        )

    async def update_users_config(self, *, user_id: UUID, command: UpdateUsersConfigCommand) -> None:
        """
        Записывает новый конфиг следующей версией, если правили последнюю; конфиг без изменений не пишется.

        Scenarios:
            - администратор сохраняет конфиг users

        Args:
            user_id: Администратор, который правит конфиг
            command: Новый конфиг и версия, с которой его правили

        Raises:
            ConfigMissingError: Конфиг ещё не записан
            ConfigVersionConflictError: Правили не последнюю версию, или её записали параллельно
        """
        async with self._uow.transaction():
            latest_users_config_entity = await self._uow.users_config_repository.find_latest_users_config()
            if latest_users_config_entity is None:
                raise ConfigMissingError(domain="users")

            revised_users_config_entity = latest_users_config_entity.revise(
                edited_version=command.edited_version,
                snapshot=command.snapshot,
                edited_by=user_id,
            )
            if command.snapshot == latest_users_config_entity.snapshot:
                return

            await self._uow.users_config_repository.insert_users_config(revised_users_config_entity)
            await self._uow.commit()
