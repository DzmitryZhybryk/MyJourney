"""Удаление разобранных строк проверяет тест отправителя."""

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.outbox.browser_messages.repository import OutboxBrowserMessageRepository
from tests.builders import make_outbox_browser_message


async def test_find_browser_messages_for_update_second_sender_waits(
    session_factory: async_sessionmaker[AsyncSession],
    db_session: AsyncSession,
    contender_session: AsyncSession,
) -> None:
    """Второй отправитель ждёт строки, взятые первым: иначе сообщение ушло бы дважды и не по порядку."""
    async with session_factory() as writer:
        writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel="test"))
        await writer.commit()

    await OutboxBrowserMessageRepository(
        session=db_session, model=AuthOutboxBrowserMessage
    ).find_browser_messages_for_update(1)

    with pytest.raises(OperationalError):
        await OutboxBrowserMessageRepository(
            session=contender_session, model=AuthOutboxBrowserMessage
        ).find_browser_messages_for_update(1)
