from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.users.application.ports.outbox_event_repository import UsersOutboxEventRepositoryPort
from app.users.application.ports.unit_of_work import UserUnitOfWorkPort
from app.users.application.ports.user_repository import UserRepositoryPort
from app.users.application.ports.users_config_repository import UsersConfigRepositoryPort
from app.users.infra.repositories import UserRepository, UsersConfigRepository, UsersOutboxEventRepository


class UserUnitOfWork(BaseUnitOfWork, UserUnitOfWorkPort):
    user_repository: UserRepositoryPort
    users_config_repository: UsersConfigRepositoryPort
    outbox_event_repository: UsersOutboxEventRepositoryPort

    def __init__(self, session: AsyncSession):
        super().__init__(session=session)
        self.user_repository = UserRepository(session)
        self.users_config_repository = UsersConfigRepository(session)
        self.outbox_event_repository = UsersOutboxEventRepository(session)
