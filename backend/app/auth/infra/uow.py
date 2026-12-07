from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_config_repository import AuthConfigRepositoryPort
from app.auth.application.ports.challenge_repository import ChallengeRepositoryPort
from app.auth.application.ports.refresh_token_repository import RefreshTokenRepositoryPort
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.ports.user_credentials_repository import UserCredentialsRepositoryPort
from app.auth.infra.repositories import (
    AuthConfigRepository,
    ChallengeRepository,
    RefreshTokenRepository,
    UserCredentialsRepository,
)
from app.shared.infra.db.postgres.uow import BaseUnitOfWork


class AuthUnitOfWork(BaseUnitOfWork, AuthUnitOfWorkPort):
    # Атрибуты типизированы портами (а не конкретными репозиториями): сервисы
    # зависят от контракта, а тестовый UoW подставляет in-memory фейки тех же портов.
    user_credentials_repository: UserCredentialsRepositoryPort
    refresh_token_repository: RefreshTokenRepositoryPort
    challenge_repository: ChallengeRepositoryPort
    auth_config_repository: AuthConfigRepositoryPort

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session)
        self.user_credentials_repository = UserCredentialsRepository(session)
        self.refresh_token_repository = RefreshTokenRepository(session)
        self.challenge_repository = ChallengeRepository(session)
        self.auth_config_repository = AuthConfigRepository(session)
