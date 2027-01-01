from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.domain.exceptions import FieldTypeError
from app.shared.versioned_config import ConfigUnreadableError
from app.shared.versioned_config.repository import BaseVersionedConfigRepository
from app.users.application.ports.users_config_repository import UsersConfigRepositoryPort
from app.users.domain.entities import UsersConfigEntity
from app.users.domain.value_objects import OutboxEventRules, UsersConfigSnapshot
from app.users.infra.models import UsersConfigVersion


class UsersConfigRepository(BaseVersionedConfigRepository[UsersConfigVersion], UsersConfigRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=UsersConfigVersion)

    async def find_latest_users_config(self) -> UsersConfigEntity | None:
        users_config_model = await self._find_latest_config()
        return self._to_entity(users_config_model) if users_config_model else None

    async def insert_users_config(self, users_config_entity: UsersConfigEntity) -> None:
        snapshot = users_config_entity.snapshot
        await self._insert_config(
            config_entity=users_config_entity,
            config={"outbox_event": {"retention_days": snapshot.outbox_event.retention_days}},
        )

    def _to_entity(self, users_config_model: UsersConfigVersion) -> UsersConfigEntity:
        """
        Конвертирует ORM-модель в доменную сущность; ключи JSON, которых снапшот не знает, не читаются.

        Scenarios:
            - любое чтение конфига users

        Args:
            users_config_model: ORM-модель из БД

        Returns:
            Доменная сущность версии конфига

        Raises:
            ConfigUnreadableError: Строка не той формы, что читает код: нет поля, не тот тип, группа — не объект
        """
        try:
            return UsersConfigEntity(
                version=users_config_model.version,
                snapshot=UsersConfigSnapshot(
                    outbox_event=OutboxEventRules(
                        retention_days=users_config_model.config["outbox_event"]["retention_days"]
                    ),
                ),
                created_at=users_config_model.created_at,
                created_by=users_config_model.created_by,
            )
        except (KeyError, TypeError, FieldTypeError) as err:
            raise ConfigUnreadableError(
                table=users_config_model.__tablename__, version=users_config_model.version, cause=err
            ) from err
