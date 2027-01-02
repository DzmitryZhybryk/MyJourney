"""Отметку об отправке проверяет тест отправителя, удаление старых строк — тест ночной задачи домена."""

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import AuthOutboxEvent
from app.shared.outbox.events.repository import OutboxEventRepository
from tests.builders import make_outbox_event


async def test_find_unsent_events_for_update_second_sender_waits(
    session_factory: async_sessionmaker[AsyncSession],
    db_session: AsyncSession,
    contender_session: AsyncSession,
) -> None:
    """Второй отправитель ждёт строки, взятые первым: иначе событие ушло бы дважды и не по порядку."""
    async with session_factory() as writer:
        writer.add(make_outbox_event(model=AuthOutboxEvent))
        await writer.commit()

    await OutboxEventRepository(session=db_session, model=AuthOutboxEvent).find_unsent_events_for_update(1)

    with pytest.raises(OperationalError):
        await OutboxEventRepository(session=contender_session, model=AuthOutboxEvent).find_unsent_events_for_update(1)
