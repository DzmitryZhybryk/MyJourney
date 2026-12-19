"""
Транзакционную модель проверяет ``integration/shared/infra/db/postgres/test_uow.py``; здесь — проводка UoW
и порядок вставок по FK: SQLAlchemy не упорядочивает INSERT разных мапперов внутри одного flush.
"""

from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.repositories import AuthConfigRepository, RefreshTokenRepository, UserCredentialsRepository
from app.auth.infra.uow import AuthUnitOfWork
from tests.builders import (
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_auth_session,
    make_refresh_token,
    make_user_credentials,
)


async def test_user_credentials_repository_write_is_persisted_by_uow_commit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Запись через ``uow.user_credentials_repository`` фиксирует ``uow.commit()`` — она видна из новой сессии."""
    user_id = uuid4()
    user_credentials_entity = make_user_credentials(
        user_id=user_id, email="uow-commit@example.com", username="uow_commit"
    )
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.user_credentials_repository.insert_user_credentials(user_credentials_entity)
            await uow.commit()

    async with session_factory() as reader:
        found = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(user_id)

    assert found is not None
    assert found.user_id == user_id


async def test_auth_config_repository_write_is_persisted_by_uow_commit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Запись через ``uow.auth_config_repository`` фиксирует ``uow.commit()`` — она видна из новой сессии."""
    snapshot = make_auth_config_snapshot()
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.auth_config_repository.insert_auth_config(make_auth_config_entity(snapshot=snapshot))
            await uow.commit()

    async with session_factory() as reader:
        latest = await AuthConfigRepository(reader).find_latest_auth_config()

    assert latest is not None
    assert latest.snapshot == snapshot


async def test_transaction_flush_orders_parents_before_dependent_refresh_token(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """``flush()`` после учётки и после сессии пускает зависимый refresh-токен в ту же транзакцию без FK-ошибки."""
    user_id = uuid4()
    user_credentials_entity = make_user_credentials(
        user_id=user_id, email="uow-fk-order@example.com", username="uow_fk_order"
    )
    auth_session_entity = make_auth_session(user_id=user_id)
    refresh_token_entity = make_refresh_token(session_id=auth_session_entity.session_id, token_hash="uow-fk-order-hash")
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.user_credentials_repository.insert_user_credentials(user_credentials_entity)
            await uow.flush()
            await uow.auth_session_repository.insert_auth_session(auth_session_entity)
            await uow.flush()
            await uow.refresh_token_repository.insert_refresh_token(refresh_token_entity)
            await uow.commit()

    async with session_factory() as reader:
        found_credentials = await UserCredentialsRepository(reader).find_user_credentials_by_user_id(
            user_id,
        )
        found_token = await RefreshTokenRepository(reader).find_refresh_token_by_hash_for_update(
            "uow-fk-order-hash",
        )

    assert found_credentials is not None
    assert found_token is not None
    assert found_token.session_id == auth_session_entity.session_id
