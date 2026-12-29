"""
База настоящая, сервер каналов — фейк: здесь проверяется, какие строки outbox отправлены и удалены, в том числе при
сбое. Настоящий Centrifugo — в одном тесте: путь от записи сигнала до вкладки.
"""

import datetime as dt
import itertools
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.event import listen
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from structlog.testing import capture_logs

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.auth.infra.uow import AuthUnitOfWork
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.centrifugo.outbox_browser_message_sender import OutboxBrowserMessageSender
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError
from app.shared.types import DictStrAny
from tests.builders import THRESHOLD_MARGIN, make_database_unavailable_error, make_outbox_browser_message
from tests.fakes import FakeBrowserChannelTransport


async def _find_channels(session_factory: async_sessionmaker[AsyncSession]) -> list[str]:
    async with session_factory() as reader:
        query = sa.select(AuthOutboxBrowserMessage.channel).order_by(AuthOutboxBrowserMessage.id)
        return list(await reader.scalars(query))


async def test_run_delivers_committed_signal_to_browser_tab(
    session_factory: async_sessionmaker[AsyncSession],
    browser_channel_transport: BrowserChannelTransportPort,
    open_browser_tab: Callable[[UUID], AbstractAsyncContextManager[Callable[[], Awaitable[DictStrAny]]]],
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Сигнал, записанный вместе с изменением, доходит до открытой вкладки пользователя, и его строки больше нет."""
    user_id = uuid4()
    async with open_browser_tab(user_id) as receive_message:
        async with session_factory() as session:
            uow = AuthUnitOfWork(session)
            async with uow.transaction():
                await uow.outbox_browser_message_repository.insert_token_stale(user_id)
                await uow.commit()

        await send_until_pause(browser_channel_transport)

        assert await receive_message() == {"type": "auth.token_stale"}

    assert await _find_channels(session_factory) == []


async def test_run_sends_messages_once_in_order_and_deletes_them(
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Все сообщения уходят в порядке записи и по одному разу, таблица после отправки пуста."""
    # Больше, чем отправитель берёт за один проход.
    channels = [str(number) for number in range(101)]
    async with session_factory() as writer:
        for channel in channels:
            writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel=channel))
            await writer.flush()

        await writer.commit()

    await send_until_pause(fake_browser_channel_transport)
    await send_until_pause(fake_browser_channel_transport)

    assert fake_browser_channel_transport.sent == [
        (channel, {"type": "test.something_changed"}) for channel in channels
    ]
    assert await _find_channels(session_factory) == []


async def test_run_expired_message_is_deleted_unsent(
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Просроченное удалено без отправки, число — в логе; непросроченное и бессрочное ушли."""
    now = dt.datetime.now(tz=dt.UTC)
    async with session_factory() as writer:
        for channel, expires_at in (
            ("expired", now - THRESHOLD_MARGIN),
            ("live", now + THRESHOLD_MARGIN),
            ("endless", None),
        ):
            writer.add(
                make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel=channel, expires_at=expires_at)
            )
            await writer.flush()

        await writer.commit()

    with capture_logs() as logs:
        await send_until_pause(fake_browser_channel_transport)

    assert [channel for channel, _ in fake_browser_channel_transport.sent] == ["live", "endless"]
    assert await _find_channels(session_factory) == []
    assert logs == [
        {"event": "outbox.browser_messages_expired", "domain": "auth", "count": 1, "log_level": "warning"},
        {"event": "outbox.browser_messages_sent", "domain": "auth", "count": 2, "log_level": "info"},
    ]


async def test_run_rejected_message_does_not_hold_next(
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Сообщение, которое сервер каналов отверг, удалено с ошибкой в логе, а следующее ушло."""
    async with session_factory() as writer:
        for channel in ("rejected", "next"):
            writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel=channel))
            await writer.flush()

        await writer.commit()

    fake_browser_channel_transport.error_by_channel["rejected"] = ExternalAPIPersistentError(
        method="POST", url="/publish", status=404, message="unknown channel"
    )

    with capture_logs() as logs:
        await send_until_pause(fake_browser_channel_transport)

    assert [channel for channel, _ in fake_browser_channel_transport.sent] == ["next"]
    assert await _find_channels(session_factory) == []
    assert [entry for entry in logs if entry["log_level"] == "error"] == [
        {
            "event": "outbox.browser_message_rejected",
            "domain": "auth",
            "channel": "rejected",
            "status": 404,
            "exc_info": True,
            "log_level": "error",
        }
    ]


async def test_run_unavailable_server_keeps_messages(
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Сервер каналов пропал посреди прохода — все строки прохода остались и уходят, когда он вернулся."""
    async with session_factory() as writer:
        for channel in ("first", "second"):
            writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel=channel))
            await writer.flush()

        await writer.commit()

    fake_browser_channel_transport.error_by_channel["second"] = ExternalAPITemporaryError(
        method="POST", url="/publish", status=503, message="unavailable"
    )
    await send_until_pause(fake_browser_channel_transport)

    assert await _find_channels(session_factory) == ["first", "second"]

    fake_browser_channel_transport.error_by_channel.clear()
    await send_until_pause(fake_browser_channel_transport)

    assert [channel for channel, _ in fake_browser_channel_transport.sent] == ["first", "first", "second"]
    assert await _find_channels(session_factory) == []


@pytest.mark.parametrize("status", [401, 403])
async def test_run_rejected_key_raises_and_keeps_messages(
    status: int,
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """Сервер каналов не принял ключ — виновато не сообщение: процесс падает, строка остаётся."""
    async with session_factory() as writer:
        writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel="waiting"))
        await writer.commit()

    fake_browser_channel_transport.error_by_channel["waiting"] = ExternalAPIPersistentError(
        method="POST", url="/publish", status=status, message="wrong key"
    )

    with pytest.raises(ExternalAPIPersistentError):
        await send_until_pause(fake_browser_channel_transport)

    assert await _find_channels(session_factory) == ["waiting"]


async def test_run_successful_pass_resets_retry_pause(
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[..., Awaitable[list[float]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Сбой после удачного прохода снова ждёт секунду, а не столько, до скольких пауза выросла раньше."""
    original_call = SessionMaker.__call__
    session_numbers = itertools.count(1)

    def _open_session(session_maker: SessionMaker) -> AsyncSession:
        if next(session_numbers) == 3:
            return original_call(session_maker)

        raise make_database_unavailable_error()

    monkeypatch.setattr(SessionMaker, "__call__", _open_session)

    pauses = await send_until_pause(fake_browser_channel_transport, pause_count=4)

    # Два сбоя, пустая таблица, снова сбой.
    assert pauses == [1, 2, 1, 1]


async def test_run_failure_after_long_healthy_work_is_retried(
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[..., Awaitable[list[float]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Время без удачи считается от последнего удачного прохода, а не от старта: первый же сбой процесс не роняет."""
    original_call = SessionMaker.__call__
    session_numbers = itertools.count(1)

    def _open_session(session_maker: SessionMaker) -> AsyncSession:
        if next(session_numbers) == 2:
            raise make_database_unavailable_error()

        # Дольше ``stalled_after_seconds``: к сбою отведённое время от старта уже вышло.
        time.sleep(1.1)
        return original_call(session_maker)

    monkeypatch.setattr(SessionMaker, "__call__", _open_session)

    pauses = await send_until_pause(fake_browser_channel_transport, pause_count=2, stalled_after_seconds=1)

    # Пустая таблица, затем сбой.
    assert pauses == [1, 1]


@pytest.mark.parametrize(
    ("command", "channels"),
    [
        pytest.param("commit", ["waiting"], id="commit"),
        pytest.param("rollback", [], id="rollback-of-empty-pass"),
    ],
)
async def test_run_silent_database_at_transaction_end_is_cancellable(
    command: str,
    channels: list[str],
    session_factory: async_sessionmaker[AsyncSession],
    component_registry: ComponentRegistry,
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    cancel_on_silent_database: Callable[..., Awaitable[bool]],
) -> None:
    """База замолчала на COMMIT или ROLLBACK — проход прерывается, а значит, предел времени на нём срабатывает."""
    async with session_factory() as writer:
        for channel in channels:
            writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel=channel))

        await writer.commit()

    outbox_browser_message_sender = OutboxBrowserMessageSender(
        session_maker=component_registry.get(SessionMaker),
        transport=fake_browser_channel_transport,
        outbox_model=AuthOutboxBrowserMessage,
    )

    assert await cancel_on_silent_database(run=outbox_browser_message_sender.run, command=command)


async def test_run_limits_idle_transaction_on_server(
    db_engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    send_until_pause: Callable[[BrowserChannelTransportPort], Awaitable[None]],
) -> None:
    """База сама закрывает транзакцию пропавшего процесса: иначе взятые им строки остались бы заняты на часы."""
    async with session_factory() as writer:
        writer.add(make_outbox_browser_message(model=AuthOutboxBrowserMessage, channel="waiting"))
        await writer.commit()

    limits: list[str | None] = []

    def _record_limit(connection: sa.Connection) -> None:
        limits.append(connection.scalar(sa.text("SHOW idle_in_transaction_session_timeout")))

    listen(db_engine.sync_engine, "commit", _record_limit)

    await send_until_pause(fake_browser_channel_transport)

    assert limits == ["70s"]
