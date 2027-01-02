from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Protocol

from app.auth.application.ports.auth_config_repository import AuthConfigRepositoryPort
from app.auth.application.ports.auth_session_repository import AuthSessionRepositoryPort
from app.auth.application.ports.challenge_repository import ChallengeRepositoryPort
from app.auth.application.ports.outbox_browser_message_repository import AuthOutboxBrowserMessageRepositoryPort
from app.auth.application.ports.outbox_event_repository import AuthOutboxEventRepositoryPort
from app.auth.application.ports.refresh_token_repository import RefreshTokenRepositoryPort
from app.auth.application.ports.user_credentials_repository import UserCredentialsRepositoryPort

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["AuthUnitOfWorkPort"]


class AuthUnitOfWorkPort(Protocol):
    """
    Контракт транзакционной границы auth, на который опираются сервисы.

    Объединяет доступ к репозиториям (через их порты), транзакционную область
    ``transaction()`` + явный ``commit`` и «сырую» сессию для atomic-defer'а
    procrastinate-таски в текущей транзакции (``task_bus.bind_to(uow.session)``).
    ``session`` типизирована ``AsyncSession`` осознанно: этот шов уже заложен в
    ``BaseUnitOfWork`` ради atomic defer и инкапсулировать его глубже без
    передизайна механизма нельзя.
    """

    user_credentials_repository: UserCredentialsRepositoryPort
    auth_session_repository: AuthSessionRepositoryPort
    refresh_token_repository: RefreshTokenRepositoryPort
    challenge_repository: ChallengeRepositoryPort
    auth_config_repository: AuthConfigRepositoryPort
    outbox_event_repository: AuthOutboxEventRepositoryPort
    outbox_browser_message_repository: AuthOutboxBrowserMessageRepositoryPort

    @property
    def session(self) -> AsyncSession: ...

    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def flush(self) -> None: ...

    async def commit(self) -> None: ...
