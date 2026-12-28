"""
In-memory фейки домена users: репозитории и UoW.

Реализуют порты из ``app.users.application.ports.*`` — тот же контракт, что и боевой
SQLAlchemy-репозиторий/UoW. ``ty`` сверяет обе реализации с портом, поэтому фейк не
может молча разойтись с реальной сигнатурой. Сторадж — ``dict`` по ``user_id``;
сущность хранится и отдаётся копией: изменение попадает в стор только через ``update_user_by_id``,
иначе тест не увидит пропущенную запись.
"""

import copy
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import UUID

from app.users.application.ports.outbox_event_repository import UsersOutboxEventRepositoryPort
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort
from app.users.application.ports.user_repository import UserRepositoryPort
from app.users.domain.entities import UserEntity
from tests.fakes.session import FakeSession


class FakeUserRepository(UserRepositoryPort):
    """
    Фейк хранилища пользователей поверх ``dict`` по ``user_id``.

    ``locked_user_ids`` — id, чьи строки use case прочитал под блокировкой: сам фейк блокировок не берёт.
    """

    def __init__(self) -> None:
        self.by_user_id: dict[UUID, UserEntity] = {}
        self.locked_user_ids: list[UUID] = []

    async def insert_user(self, user_entity: UserEntity) -> None:
        self.by_user_id[user_entity.user_id] = copy.copy(user_entity)

    async def find_user_by_id(self, user_id: UUID) -> UserEntity | None:
        return copy.copy(self.by_user_id.get(user_id))

    async def find_user_by_id_for_update(self, user_id: UUID) -> UserEntity | None:
        self.locked_user_ids.append(user_id)
        return await self.find_user_by_id(user_id)

    async def update_user_by_id(self, user_entity: UserEntity) -> None:
        self.by_user_id[user_entity.user_id] = copy.copy(user_entity)


class FakeUsersOutboxEventRepository(UsersOutboxEventRepositoryPort):
    """
    Фейк outbox: копия профиля на каждое событие, в порядке записи.

    Сессию ставит UoW: событие, записанное в ней без последующего ``commit``, исчезает при ``rollback``.
    """

    def __init__(self) -> None:
        self.changed_profiles: list[UserEntity] = []
        self.session: FakeSession | None = None

    async def insert_profile_changed(self, user_entity: UserEntity) -> None:
        changed_profile = copy.copy(user_entity)
        self.changed_profiles.append(changed_profile)
        if self.session is not None:
            self.session.on_rollback(lambda: self.changed_profiles.remove(changed_profile))


class FakeUserUnitOfWork(UserUnitOfWorkPort):
    """
    In-memory UoW.

    Репозитории передаются снаружи (фикстуры держат те же инстансы, чтобы тест мог
    проверять их состояние), ``commit`` — ``AsyncMock`` (``commit_mock``) для проверки
    факта фиксации. На выходе из ``transaction`` события, записанные в outbox после
    последнего ``commit``, пропадают, как в бою.
    """

    def __init__(
        self,
        *,
        user_repository: UserRepositoryPort,
        outbox_event_repository: FakeUsersOutboxEventRepository,
    ) -> None:
        self.user_repository = user_repository
        self.commit_mock = AsyncMock()
        self._session = FakeSession()
        outbox_event_repository.session = self._session
        self.outbox_event_repository = outbox_event_repository

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            self._session.rollback()

    async def commit(self) -> None:
        await self.commit_mock()
        self._session.commit()
