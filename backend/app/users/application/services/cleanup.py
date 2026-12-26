import datetime as dt

from app.shared.logging import get_logger
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort

logger = get_logger(__name__)


class CleanupService:
    """Хранилище users: удаляет отработавшие строки, когда срок их хранения вышел."""

    def __init__(self, uow: UserUnitOfWorkPort) -> None:
        self._uow = uow

    async def delete_sent_events(self) -> None:
        """
        Удаляет из outbox события, отправленные раньше, чем срок хранения назад.

        Отправленная строка держится ещё срок хранения для отладки: по ней видно, что и когда ушло.
        Неотправленная не удаляется, даже если она старая: её событие никто не получил.

        Scenarios:
            - чистка outbox
        """
        async with self._uow.transaction():
            moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
            deleted_count = await self._uow.outbox_repository.delete_events_sent_before(moment)
            await self._uow.commit()

        logger.info("users.sent_events.deleted", count=deleted_count)
