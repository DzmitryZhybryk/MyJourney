from contextlib import AbstractAsyncContextManager
from typing import Protocol

from app.users.application.ports.outbox_event_repository import UsersOutboxEventRepositoryPort
from app.users.application.ports.user_repository import UserRepositoryPort
from app.users.application.ports.users_config_repository import UsersConfigRepositoryPort

__all__ = ["UserUnitOfWorkPort"]


class UserUnitOfWorkPort(Protocol):
    """
    Контракт транзакционной границы users, на который опираются сервисы.

    Объединяет доступ к репозиториям (через их порты), транзакционную область ``transaction()`` и явный ``commit``.
    """

    user_repository: UserRepositoryPort
    users_config_repository: UsersConfigRepositoryPort
    outbox_event_repository: UsersOutboxEventRepositoryPort

    def transaction(self) -> AbstractAsyncContextManager[None]: ...

    async def commit(self) -> None: ...
