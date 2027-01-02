from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infra.db.postgres.dependency import db_session_dependency
from app.users.application.services.user import UserService
from app.users.application.services.users_config import UsersConfigService
from app.users.infra.uow import UserUnitOfWork


def user_uow_dependency(
    session: Annotated[AsyncSession, Depends(db_session_dependency)],
) -> UserUnitOfWork:
    return UserUnitOfWork(session)


def user_service_dependency(
    uow: Annotated[UserUnitOfWork, Depends(user_uow_dependency)],
) -> UserService:
    return UserService(uow)


def users_config_service_dependency(
    uow: Annotated[UserUnitOfWork, Depends(user_uow_dependency)],
) -> UsersConfigService:
    return UsersConfigService(uow)
