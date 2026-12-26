"""Фейки ``EventPublisherPort`` / ``SessionBoundEventPublisherPort`` с записью событий для state-ассертов."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.events import EventPublisherPort, IntegrationEvent, SessionBoundEventPublisherPort
from tests.fakes.session import FakeSession


class FakeSessionBoundEventPublisher(SessionBoundEventPublisherPort):
    """
    Сессионно-привязанный фейк: пишет события в ``published`` вместо постановки задач подписчиков.

    Событие в ``FakeSession`` без последующего ``commit`` исчезает из ``published`` при её ``rollback``.
    """

    def __init__(self) -> None:
        self.published: list[IntegrationEvent] = []
        self.session: AsyncSession | None = None

    async def publish(self, event: IntegrationEvent) -> None:
        self.published.append(event)
        if isinstance(self.session, FakeSession):
            self.session.on_rollback(lambda: self.published.remove(event))


class FakeEventPublisher(EventPublisherPort):
    """
    Фейк ``EventPublisherPort``: ``bind_to`` запоминает переданную сессию и отдаёт один общий
    ``FakeSessionBoundEventPublisher`` — тест проверяет и событие, и что оно опубликовано в сессии UoW.
    """

    def __init__(self) -> None:
        self.bound = FakeSessionBoundEventPublisher()
        self.bound_session: AsyncSession | None = None

    def bind_to(self, session: AsyncSession) -> SessionBoundEventPublisherPort:
        self.bound_session = session
        self.bound.session = session
        return self.bound
