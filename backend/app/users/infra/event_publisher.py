from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.events import EventPublisherPort, ProfileChangedEvent, SessionBoundEventPublisherPort
from app.users.application.ports.event_publisher import SessionBoundUserEventPublisherPort, UserEventPublisherPort
from app.users.domain.entities import UserEntity


class SessionBoundUserEventPublisher(SessionBoundUserEventPublisherPort):
    """Реализация ``SessionBoundUserEventPublisherPort``: переводит сущности users в межмодульные события."""

    def __init__(self, event_publisher: SessionBoundEventPublisherPort) -> None:
        self._event_publisher = event_publisher

    async def publish_profile_changed(self, user_entity: UserEntity) -> None:
        await self._event_publisher.publish(
            ProfileChangedEvent(
                user_id=user_entity.user_id,
                display_name=user_entity.display_name,
                marketing_emails_consent=user_entity.marketing_emails_consent,
                terms_accepted_at=user_entity.terms_accepted_at,
                version=user_entity.version,
            ),
        )


class UserEventPublisher(UserEventPublisherPort):
    """Реализация ``UserEventPublisherPort`` поверх общего издателя межмодульных событий."""

    def __init__(self, event_publisher: EventPublisherPort) -> None:
        self._event_publisher = event_publisher

    def bind_to(self, session: AsyncSession) -> SessionBoundUserEventPublisherPort:
        return SessionBoundUserEventPublisher(self._event_publisher.bind_to(session))
