from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.outbox.events.repository import OutboxEventRepository
from app.users.application.ports.outbox_event_repository import UsersOutboxEventRepositoryPort
from app.users.contracts.published_events import PublishedProfileChangedEvent
from app.users.domain.entities import UserEntity
from app.users.infra.models import UsersOutboxEvent


class UsersOutboxEventRepository(OutboxEventRepository[UsersOutboxEvent], UsersOutboxEventRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=UsersOutboxEvent)

    async def insert_profile_changed(self, user_entity: UserEntity) -> None:
        await self._insert_event(
            PublishedProfileChangedEvent(
                user_id=user_entity.user_id,
                display_name=user_entity.display_name,
                marketing_emails_consent=user_entity.marketing_emails_consent,
                terms_accepted_at=user_entity.terms_accepted_at,
                version=user_entity.version,
            )
        )
