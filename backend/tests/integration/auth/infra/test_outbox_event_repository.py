import datetime as dt
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.auth.infra.models import AuthOutboxEvent
from app.auth.infra.uow import AuthUnitOfWork
from tests.builders import DELETED_AT, make_user_credentials


async def test_insert_account_changed_writes_every_field_to_payload(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Событие несёт всё публичное состояние учётной записи, ключ порядка — её владелец."""
    user_credentials_entity = make_user_credentials(
        user_id=UUID(int=1),
        email="neo@example.com",
        username="neo",
        role=UserRoleEnum.ADMIN,
        plan=UserPlanEnum.PREMIUM,
        email_verified_at=dt.datetime(2026, 1, 2, tzinfo=dt.UTC),
        created_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        deleted_at=DELETED_AT,
        version=2,
    )

    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_event_repository.insert_account_changed(user_credentials_entity)
            await uow.commit()

    async with session_factory() as reader:
        event = (await reader.scalars(sa.select(AuthOutboxEvent))).one()

    assert (event.event_name, event.event_key, event.sent_at) == ("auth.account_changed", str(UUID(int=1)), None)
    assert event.payload == {
        "user_id": str(UUID(int=1)),
        "email": "neo@example.com",
        "username": "neo",
        "role": "admin",
        "plan": "premium",
        "email_verified_at": "2026-01-02T00:00:00Z",
        "registered_at": "2026-01-01T00:00:00Z",
        "deleted_at": "2026-01-03T00:00:00Z",
        "version": 2,
    }


async def test_insert_account_changed_empty_dates_writes_null_to_payload(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Пустые даты уходят как ``null``, а не пропадают: без них читатель отверг бы каждую новую регистрацию."""
    user_credentials_entity = make_user_credentials(
        email_verified_at=None,
        created_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        deleted_at=None,
    )

    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_event_repository.insert_account_changed(user_credentials_entity)
            await uow.commit()

    async with session_factory() as reader:
        event = (await reader.scalars(sa.select(AuthOutboxEvent))).one()

    assert {name for name, value in event.payload.items() if value is None} == {"email_verified_at", "deleted_at"}


async def test_insert_account_changed_without_commit_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Транзакция не закоммичена — события нет: подписчики не узнают об изменении, которого не было."""
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_event_repository.insert_account_changed(
                make_user_credentials(created_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
            )

    async with session_factory() as reader:
        assert (await reader.scalars(sa.select(AuthOutboxEvent))).all() == []
