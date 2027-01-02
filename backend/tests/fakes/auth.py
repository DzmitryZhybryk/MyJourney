"""
In-memory фейки auth: репозитории, UoW, клиент к users и сервис подтверждения email.

Каждый фейк реализует соответствующий порт из ``app.auth.application.ports.*`` —
тот же контракт, что и реальный SQLAlchemy-репозиторий. ``ty`` сверяет обе
реализации с портом, поэтому фейк не может молча разойтись с боевой сигнатурой.

Сторадж — обычные ``dict``/``list``. Изменяемые сущности хранятся и отдаются копиями: изменение
попадает в стор только через ``update_*``, как в боевом репозитории. Иначе тест не увидит
пропущенную запись.
"""

import copy
import datetime as dt
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import cast
from unittest.mock import AsyncMock
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.ports.auth_config_repository import AuthConfigRepositoryPort
from app.auth.application.ports.auth_session_repository import AuthSessionRepositoryPort
from app.auth.application.ports.challenge_repository import ChallengeRepositoryPort
from app.auth.application.ports.outbox_browser_message_repository import AuthOutboxBrowserMessageRepositoryPort
from app.auth.application.ports.outbox_event_repository import AuthOutboxEventRepositoryPort
from app.auth.application.ports.refresh_token_repository import RefreshTokenRepositoryPort
from app.auth.application.ports.unit_of_work import AuthUnitOfWorkPort
from app.auth.application.ports.user_credentials_repository import UserCredentialsRepositoryPort
from app.auth.application.ports.users_client import CreateUserRequest, UsersClientPort
from app.auth.application.schemas.results import SendEmailVerificationResult
from app.auth.application.services.email_verification import EmailVerificationService
from app.auth.domain.entities import (
    AuthConfigEntity,
    AuthSessionEntity,
    ChallengeEntity,
    RefreshTokenEntity,
    UserCredentialsEntity,
)
from app.auth.domain.enums import ChallengeTypeEnum
from app.shared.versioned_config import ConfigVersionConflictError
from tests.fakes.session import FakeSession


class FakeUserCredentialsRepository(UserCredentialsRepositoryPort):
    """
    Фейк хранилища учётных данных поверх ``dict`` по ``user_id``.

    ``locked_user_ids`` — id в порядке взятия блокировок: порядок решает, будет ли deadlock у двух
    конкурентных транзакций, а фейк блокировок не берёт.
    """

    def __init__(self) -> None:
        self.by_user_id: dict[UUID, UserCredentialsEntity] = {}
        self.locked_user_ids: list[UUID] = []

    async def insert_user_credentials(self, user_credentials_entity: UserCredentialsEntity) -> None:
        self.by_user_id[user_credentials_entity.user_id] = copy.copy(user_credentials_entity)

    async def update_user_credentials_by_user_id(self, user_credentials_entity: UserCredentialsEntity) -> None:
        self.by_user_id[user_credentials_entity.user_id] = copy.copy(user_credentials_entity)

    async def find_user_credentials_by_user_id_for_update(self, user_id: UUID) -> UserCredentialsEntity | None:
        self.locked_user_ids.append(user_id)
        return await self.find_user_credentials_by_user_id(user_id)

    async def find_user_credentials_by_user_id(self, user_id: UUID) -> UserCredentialsEntity | None:
        return copy.copy(self.by_user_id.get(user_id))

    async def find_user_credentials_by_user_ids(
        self,
        user_ids: frozenset[UUID],
    ) -> frozenset[UserCredentialsEntity]:
        return frozenset(copy.copy(c) for user_id, c in self.by_user_id.items() if user_id in user_ids)

    async def find_user_credentials_by_email(self, email: str) -> UserCredentialsEntity | None:
        return copy.copy(next((c for c in self.by_user_id.values() if c.email.lower() == email.lower()), None))

    async def find_user_credentials_by_username(self, username: str) -> UserCredentialsEntity | None:
        return copy.copy(next((c for c in self.by_user_id.values() if c.username.lower() == username.lower()), None))

    async def find_user_credentials_by_login(self, login: str) -> UserCredentialsEntity | None:
        return await self.find_user_credentials_by_email(login) or await self.find_user_credentials_by_username(login)


class FakeAuthSessionRepository(AuthSessionRepositoryPort):
    """Фейк хранилища сессий входа поверх ``dict`` по ``session_id``; каскад на токены не моделирует."""

    def __init__(self) -> None:
        self.by_id: dict[UUID, AuthSessionEntity] = {}

    async def insert_auth_session(self, auth_session_entity: AuthSessionEntity) -> None:
        self.by_id[auth_session_entity.session_id] = copy.copy(auth_session_entity)

    async def find_auth_session_by_id_for_update(self, session_id: UUID) -> AuthSessionEntity | None:
        return copy.copy(self.by_id.get(session_id))

    async def update_auth_session_by_id(self, auth_session_entity: AuthSessionEntity) -> None:
        self.by_id[auth_session_entity.session_id] = copy.copy(auth_session_entity)

    async def delete_auth_sessions_expired_before(self, moment: dt.datetime) -> int:
        expired_ids = [
            session_id
            for session_id, auth_session_entity in self.by_id.items()
            if auth_session_entity.expires_at < moment
        ]
        for session_id in expired_ids:
            del self.by_id[session_id]

        return len(expired_ids)


class FakeRefreshTokenRepository(RefreshTokenRepositoryPort):
    """Фейк хранилища refresh-токенов поверх ``dict`` по ``token_hash``."""

    def __init__(self) -> None:
        self.by_hash: dict[str, RefreshTokenEntity] = {}

    async def insert_refresh_token(self, refresh_token_entity: RefreshTokenEntity) -> None:
        self.by_hash[refresh_token_entity.token_hash] = copy.copy(refresh_token_entity)

    async def find_refresh_token_by_hash_for_update(self, token_hash: str) -> RefreshTokenEntity | None:
        return copy.copy(self.by_hash.get(token_hash))

    async def find_last_used_refresh_token_by_session_id(self, session_id: UUID) -> RefreshTokenEntity | None:
        used_refresh_token_entities = [
            refresh_token_entity
            for refresh_token_entity in self.by_hash.values()
            if refresh_token_entity.session_id == session_id and refresh_token_entity.used_at is not None
        ]
        last_used_refresh_token_entity = max(
            used_refresh_token_entities,
            key=lambda refresh_token_entity: cast(dt.datetime, refresh_token_entity.used_at),
            default=None,
        )
        return copy.copy(last_used_refresh_token_entity)

    async def update_refresh_token_by_id(self, refresh_token_entity: RefreshTokenEntity) -> None:
        self.by_hash[refresh_token_entity.token_hash] = copy.copy(refresh_token_entity)

    async def delete_refresh_tokens_expired_before(self, moment: dt.datetime) -> int:
        expired_hashes = [
            token_hash
            for token_hash, refresh_token_entity in self.by_hash.items()
            if refresh_token_entity.expires_at < moment
        ]
        for token_hash in expired_hashes:
            del self.by_hash[token_hash]

        return len(expired_hashes)


class FakeChallengeRepository(ChallengeRepositoryPort):
    """Фейк хранилища challenge'ей поверх ``list`` (хранит и активные, и использованные)."""

    def __init__(self) -> None:
        self.challenges: list[ChallengeEntity] = []

    async def insert_challenge(self, challenge_entity: ChallengeEntity) -> None:
        self.challenges.append(copy.copy(challenge_entity))

    async def find_active_challenge_for_update(
        self,
        *,
        user_id: UUID,
        challenge_type: ChallengeTypeEnum,
    ) -> ChallengeEntity | None:
        active_challenge_entity = next(
            (
                c
                for c in self.challenges
                if c.user_id == user_id and c.challenge_type == challenge_type and c.used_at is None
            ),
            None,
        )
        return copy.copy(active_challenge_entity)

    async def update_challenge_by_id(self, challenge_entity: ChallengeEntity) -> None:
        self.challenges = [
            copy.copy(challenge_entity) if c.challenge_id == challenge_entity.challenge_id else c
            for c in self.challenges
        ]

    async def delete_challenges_expired_before(self, moment: dt.datetime) -> int:
        remaining = [c for c in self.challenges if c.expires_at >= moment]
        deleted_count = len(self.challenges) - len(remaining)
        self.challenges = remaining
        return deleted_count


class FakeAuthConfigRepository(AuthConfigRepositoryPort):
    """
    Версии конфига поверх ``dict`` номер → версия: последняя — с наибольшим номером, повтор номера —
    ``ConfigVersionConflictError``, как нарушение первичного ключа в боевой таблице.
    """

    def __init__(self) -> None:
        self.versions: dict[int, AuthConfigEntity] = {}

    async def find_latest_auth_config(self) -> AuthConfigEntity | None:
        return self.versions[max(self.versions)] if self.versions else None

    async def insert_auth_config(self, auth_config_entity: AuthConfigEntity) -> None:
        if auth_config_entity.version in self.versions:
            raise ConfigVersionConflictError()

        self.versions[auth_config_entity.version] = auth_config_entity


class FakeAuthOutboxEventRepository(AuthOutboxEventRepositoryPort):
    """
    Фейк outbox: копия учётной записи на каждое событие, в порядке записи.

    Сессию ставит UoW: событие, записанное в ней без последующего ``commit``, исчезает при ``rollback``.
    ``sent_moments`` — когда ушли уже отправленные события: для чистки их кладёт сам тест.
    """

    def __init__(self) -> None:
        self.changed_accounts: list[UserCredentialsEntity] = []
        self.sent_moments: list[dt.datetime] = []
        self.session: FakeSession | None = None

    async def insert_account_changed(self, user_credentials_entity: UserCredentialsEntity) -> None:
        changed_account = copy.copy(user_credentials_entity)
        self.changed_accounts.append(changed_account)
        if self.session is not None:
            self.session.on_rollback(lambda: self.changed_accounts.remove(changed_account))

    async def delete_events_sent_before(self, moment: dt.datetime) -> int:
        remaining = [sent_at for sent_at in self.sent_moments if sent_at >= moment]
        deleted_count = len(self.sent_moments) - len(remaining)
        self.sent_moments = remaining
        return deleted_count


class FakeAuthOutboxBrowserMessageRepository(AuthOutboxBrowserMessageRepositoryPort):
    """
    Фейк outbox сообщений браузеру: получатель каждого сигнала «токен устарел», в порядке записи.

    Сессию ставит UoW: сигнал, записанный в ней без последующего ``commit``, исчезает при ``rollback``.
    """

    def __init__(self) -> None:
        self.token_stale_user_ids: list[UUID] = []
        self.session: FakeSession | None = None

    async def insert_token_stale(self, user_id: UUID) -> None:
        self.token_stale_user_ids.append(user_id)
        if self.session is not None:
            self.session.on_rollback(lambda: self.token_stale_user_ids.remove(user_id))


class FakeAuthUnitOfWork(AuthUnitOfWorkPort):
    """
    In-memory UoW.

    Репозитории передаются снаружи (фикстуры держат те же инстансы, чтобы тест
    мог проверять их состояние), ``commit``/``flush`` — ``AsyncMock``
    (``commit_mock``/``flush_mock``) для проверки факта фиксации/сброса,
    ``session`` — ``FakeSession``: на выходе из ``transaction`` задачи, события и сообщения браузеру, поставленные
    в ней после последнего ``commit``, пропадают, как в бою. Записи остальных репозиториев не откатываются:
    rollback реальной сессии проверяется в integration. Порядок INSERT'ов на
    ``flush`` (FK-зависимости) виден только на реальном стеке: e2e входа и регистрации.
    """

    def __init__(
        self,
        *,
        user_credentials_repository: UserCredentialsRepositoryPort,
        auth_session_repository: AuthSessionRepositoryPort,
        refresh_token_repository: RefreshTokenRepositoryPort,
        challenge_repository: ChallengeRepositoryPort,
        auth_config_repository: AuthConfigRepositoryPort,
        outbox_event_repository: FakeAuthOutboxEventRepository,
        outbox_browser_message_repository: FakeAuthOutboxBrowserMessageRepository,
    ) -> None:
        self.user_credentials_repository = user_credentials_repository
        self.auth_session_repository = auth_session_repository
        self.refresh_token_repository = refresh_token_repository
        self.challenge_repository = challenge_repository
        self.auth_config_repository = auth_config_repository
        self.commit_mock = AsyncMock()
        self.flush_mock = AsyncMock()
        self._session = FakeSession()
        outbox_event_repository.session = self._session
        self.outbox_event_repository = outbox_event_repository
        outbox_browser_message_repository.session = self._session
        self.outbox_browser_message_repository = outbox_browser_message_repository

    @property
    def session(self) -> AsyncSession:
        return cast(AsyncSession, self._session)

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            self._session.rollback()

    async def flush(self) -> None:
        await self.flush_mock()

    async def commit(self) -> None:
        await self.commit_mock()
        self._session.commit()


class FakeUsersClient(UsersClientPort):
    """
    Записывает каждый ``create_user`` в ``created`` вместо реального вызова users-сервиса.

    Тест может выставить ``error`` — тогда ``create_user`` поднимает его вместо записи,
    моделируя сбой создания users-профиля (например, для проверки атомарного rollback'а register).
    """

    def __init__(self) -> None:
        self.created: list[CreateUserRequest] = []
        self.error: Exception | None = None

    async def create_user(self, request: CreateUserRequest) -> None:
        if self.error is not None:
            raise self.error

        self.created.append(request)


class FakeEmailVerificationService(EmailVerificationService):
    """
    Подменяет реальный ``EmailVerificationService`` в тестах ``AuthService``.

    ``__init__`` без зависимостей; ``send_email_verification`` лишь записывает
    ``user_id`` в ``requested_user_ids`` и отвечает полной паузой — register-флоу
    проверяет, что верификация была запрошена, не дёргая настоящий сервис.
    """

    resend_after_seconds: int = 60

    def __init__(self) -> None:
        self.requested_user_ids: list[UUID] = []

    async def send_email_verification(self, user_id: UUID) -> SendEmailVerificationResult:
        self.requested_user_ids.append(user_id)
        return SendEmailVerificationResult(resend_after_seconds=self.resend_after_seconds)
