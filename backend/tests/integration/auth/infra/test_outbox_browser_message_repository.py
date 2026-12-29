import datetime as dt
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.auth.infra.uow import AuthUnitOfWork


async def test_insert_token_stale_writes_signal_for_five_minutes(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Сигнал ложится в личный канал пользователя и через пять минут уже не нужен."""
    user_id = UUID(int=1)
    started_at = dt.datetime.now(tz=dt.UTC)
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_browser_message_repository.insert_token_stale(user_id)
            await uow.commit()

    finished_at = dt.datetime.now(tz=dt.UTC)
    async with session_factory() as reader:
        message = (await reader.scalars(sa.select(AuthOutboxBrowserMessage))).one()

    lifetime = dt.timedelta(minutes=5)
    assert (message.channel, message.data) == (f"signals:#{user_id}", {"type": "auth.token_stale"})
    assert message.expires_at is not None
    assert started_at + lifetime <= message.expires_at <= finished_at + lifetime


async def test_insert_token_stale_without_commit_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Транзакция не закоммичена — сигнала нет: вкладки не узнают об изменении, которого не было."""
    async with session_factory() as session:
        uow = AuthUnitOfWork(session)
        async with uow.transaction():
            await uow.outbox_browser_message_repository.insert_token_stale(UUID(int=1))

    async with session_factory() as reader:
        assert (await reader.scalars(sa.select(AuthOutboxBrowserMessage))).all() == []
