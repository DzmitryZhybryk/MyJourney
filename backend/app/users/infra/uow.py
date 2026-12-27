from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.users.application.ports.outbox_repository import UsersOutboxRepositoryPort
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort
from app.users.application.ports.user_repository import UserRepositoryPort
from app.users.infra.repositories import UserRepository, UsersOutboxRepository


class UserUnitOfWork(BaseUnitOfWork, UserUnitOfWorkPort):
    user_repository: UserRepositoryPort
    outbox_repository: UsersOutboxRepositoryPort

    def __init__(self, session: AsyncSession):
        super().__init__(session=session)
        self.user_repository = UserRepository(session)
        self.outbox_repository = UsersOutboxRepository(session)
