import datetime as dt

from app.shared.logging import get_logger
from app.shared.versioned_config import ConfigMissingError
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort

logger = get_logger(__name__)


class CleanupService:
    """Хранилище users: удаляет отработавшие строки, когда срок их хранения вышел."""

    def __init__(self, uow: UserUnitOfWorkPort) -> None:
        self._uow = uow

    async def delete_sent_outbox_events(self) -> None:
        """
        Удаляет старые события, которые уже отправлены другим модулям.

        Сколько дней их хранить, админ задаёт в настройках. Они нужны на случай сбоя: посмотреть, что и когда
        ушло, или отправить ещё раз после восстановления базы. Неотправленные события не удаляются, сколько бы
        ни пролежали.

        Scenarios:
            - ночная чистка отправленных событий

        Raises:
            ConfigMissingError: Конфиг users ещё не записан
        """
        async with self._uow.transaction():
            users_config_entity = await self._uow.users_config_repository.find_latest_users_config()
            if users_config_entity is None:
                raise ConfigMissingError(domain="users")

            retention_days = users_config_entity.snapshot.outbox_event.retention_days
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=retention_days)
            deleted_count = await self._uow.outbox_event_repository.delete_events_sent_before(moment)
            await self._uow.commit()

        logger.info("users.outbox_events.deleted", count=deleted_count)
