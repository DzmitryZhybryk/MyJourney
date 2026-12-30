from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.outbox_event_repository import AuthOutboxEventRepositoryPort
from app.auth.contracts.published_events import PublishedAccountChangedEvent
from app.auth.domain.entities import UserCredentialsEntity
from app.auth.infra.models import AuthOutboxEvent
from app.shared.outbox.events.repository import OutboxEventRepository


class AuthOutboxEventRepository(OutboxEventRepository[AuthOutboxEvent], AuthOutboxEventRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=AuthOutboxEvent)

    async def insert_account_changed(self, user_credentials_entity: UserCredentialsEntity) -> None:
        await self._insert_event(
            PublishedAccountChangedEvent(
                user_id=user_credentials_entity.user_id,
                email=user_credentials_entity.email,
                username=user_credentials_entity.username,
                role=user_credentials_entity.role.value,
                plan=user_credentials_entity.plan.value,
                email_verified_at=user_credentials_entity.email_verified_at,
                registered_at=user_credentials_entity.created_at,
                deleted_at=user_credentials_entity.deleted_at,
                version=user_credentials_entity.version,
            )
        )
