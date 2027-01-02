from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_config_repository import AuthConfigRepositoryPort
from app.auth.application.ports.auth_session_repository import AuthSessionRepositoryPort
from app.auth.application.ports.challenge_repository import ChallengeRepositoryPort
from app.auth.application.ports.outbox_browser_message_repository import AuthOutboxBrowserMessageRepositoryPort
from app.auth.application.ports.outbox_event_repository import AuthOutboxEventRepositoryPort
from app.auth.application.ports.refresh_token_repository import RefreshTokenRepositoryPort
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.ports.user_credentials_repository import UserCredentialsRepositoryPort
from app.auth.infra.repositories import (
    AuthConfigRepository,
    AuthOutboxBrowserMessageRepository,
    AuthOutboxEventRepository,
    AuthSessionRepository,
    ChallengeRepository,
    RefreshTokenRepository,
    UserCredentialsRepository,
)
from app.shared.infra.db.postgres.uow import BaseUnitOfWork


class AuthUnitOfWork(BaseUnitOfWork, AuthUnitOfWorkPort):
    user_credentials_repository: UserCredentialsRepositoryPort
    auth_session_repository: AuthSessionRepositoryPort
    refresh_token_repository: RefreshTokenRepositoryPort
    challenge_repository: ChallengeRepositoryPort
    auth_config_repository: AuthConfigRepositoryPort
    outbox_event_repository: AuthOutboxEventRepositoryPort
    outbox_browser_message_repository: AuthOutboxBrowserMessageRepositoryPort

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session)
        self.user_credentials_repository = UserCredentialsRepository(session)
        self.auth_session_repository = AuthSessionRepository(session)
        self.refresh_token_repository = RefreshTokenRepository(session)
        self.challenge_repository = ChallengeRepository(session)
        self.auth_config_repository = AuthConfigRepository(session)
        self.outbox_event_repository = AuthOutboxEventRepository(session)
        self.outbox_browser_message_repository = AuthOutboxBrowserMessageRepository(session)
