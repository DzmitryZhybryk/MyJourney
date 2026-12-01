from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.event_publisher import AuthEventPublisherPort, SessionBoundAuthEventPublisherPort
from app.auth.domain.entities import UserCredentialsEntity
from app.shared.events import AccountChangedEvent, EventPublisherPort, SessionBoundEventPublisherPort


class SessionBoundAuthEventPublisher(SessionBoundAuthEventPublisherPort):
    """Реализация ``SessionBoundAuthEventPublisherPort``: переводит сущности auth в межмодульные события."""

    def __init__(self, event_publisher: SessionBoundEventPublisherPort) -> None:
        self._event_publisher = event_publisher

    async def publish_account_changed(self, user_credentials_entity: UserCredentialsEntity) -> None:
        await self._event_publisher.publish(
            AccountChangedEvent(
                user_id=user_credentials_entity.user_id,
                email=user_credentials_entity.email,
                username=user_credentials_entity.username,
                role=user_credentials_entity.role.value,
                plan=user_credentials_entity.plan.value,
                email_verified_at=user_credentials_entity.email_verified_at,
                registered_at=user_credentials_entity.created_at,
                deleted_at=user_credentials_entity.deleted_at,
                version=user_credentials_entity.version,
            ),
        )


class AuthEventPublisher(AuthEventPublisherPort):
    """Реализация ``AuthEventPublisherPort`` поверх общего издателя межмодульных событий."""

    def __init__(self, event_publisher: EventPublisherPort) -> None:
        self._event_publisher = event_publisher

    def bind_to(self, session: AsyncSession) -> SessionBoundAuthEventPublisherPort:
        return SessionBoundAuthEventPublisher(self._event_publisher.bind_to(session))
