"""
Издатель в каналы браузеров поверх шины задач: каждая публикация — одна задача в транзакции use case'а.

Контракты — в ``ports.py``. Задача публикации получает канал и содержимое JSON-словарём.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.centrifugo.ports import (
    BrowserChannelPublisherPort,
    Publication,
    SessionBoundBrowserChannelPublisherPort,
)
from app.shared.infra.centrifugo.tasks import send_publication
from app.shared.infra.procrastinate import SessionBoundTaskBusPort, TaskBusPort


class TaskBusSessionBoundBrowserChannelPublisher(SessionBoundBrowserChannelPublisherPort):
    """Реализация ``SessionBoundBrowserChannelPublisherPort``: задача публикации ставится в транзакции сессии."""

    def __init__(self, task_bus: SessionBoundTaskBusPort) -> None:
        self._task_bus = task_bus

    async def publish(self, publication: Publication) -> None:
        await self._task_bus.defer(
            task_name=send_publication.name,
            channel=publication.channel,
            data=publication.data.model_dump(mode="json"),
        )


class TaskBusBrowserChannelPublisher(BrowserChannelPublisherPort):
    """Реализация ``BrowserChannelPublisherPort`` поверх шины задач."""

    def __init__(self, task_bus: TaskBusPort) -> None:
        self._task_bus = task_bus

    def bind_to(self, session: AsyncSession) -> SessionBoundBrowserChannelPublisherPort:
        return TaskBusSessionBoundBrowserChannelPublisher(self._task_bus.bind_to(session))
