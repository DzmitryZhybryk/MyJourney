from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.outbox_browser_message_repository import AuthOutboxBrowserMessageRepositoryPort
from app.auth.application.schemas.signals import AuthSignalTypeEnum, TokenStaleSignal
from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.outbox.browser_messages.repository import OutboxBrowserMessageRepository


class AuthOutboxBrowserMessageRepository(
    OutboxBrowserMessageRepository[AuthOutboxBrowserMessage],
    AuthOutboxBrowserMessageRepositoryPort,
):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=AuthOutboxBrowserMessage)

    async def insert_token_stale(self, user_id: UUID) -> None:
        await self._insert_personal_signal(
            user_id=user_id,
            signal=TokenStaleSignal(type=AuthSignalTypeEnum.TOKEN_STALE),
        )
