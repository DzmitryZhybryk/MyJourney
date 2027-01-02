import datetime as dt
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.users.infra.models import UsersOutboxEvent
from app.users.infra.uow import UserUnitOfWork
from tests.builders import make_user_entity


async def test_insert_profile_changed_writes_every_field_to_payload(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Событие несёт всё публичное состояние профиля, ключ порядка — его владелец."""
    user_entity = make_user_entity(
        user_id=UUID(int=1),
        display_name="Нео",
        terms_accepted_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        marketing_emails_consent=True,
        version=2,
    )

    async with session_factory() as session:
        uow = UserUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_event_repository.insert_profile_changed(user_entity)
            await uow.commit()

    async with session_factory() as reader:
        event = (await reader.scalars(sa.select(UsersOutboxEvent))).one()

    assert (event.event_name, event.event_key, event.sent_at) == ("users.profile_changed", str(UUID(int=1)), None)
    assert event.payload == {
        "user_id": str(UUID(int=1)),
        "display_name": "Нео",
        "marketing_emails_consent": True,
        "terms_accepted_at": "2026-01-01T00:00:00Z",
        "version": 2,
    }
