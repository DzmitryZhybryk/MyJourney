"""
Отправку и удаление строк проверяет ``integration/shared/infra/centrifugo/test_outbox_browser_message_sender.py`` на
настоящей базе; здесь — чем заканчивается каждый сбой прохода.
"""

import pytest
from sqlalchemy.exc import OperationalError

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.infra.centrifugo.outbox_browser_message_sender import OutboxBrowserMessageSender
from tests.builders import make_database_unavailable_error
from tests.fakes import FakeBrowserChannelTransport, FakeFailingSessionMaker, FakeSilentSessionMaker


async def test_run_unavailable_database_is_retried_with_growing_pause(
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    recorded_pauses: list[float],
) -> None:
    """Недоступность базы пережидается: пауза растёт до 30 секунд. Любой другой сбой останавливает отправку."""
    errors = iter([*(make_database_unavailable_error() for _ in range(7)), RuntimeError("bug")])
    outbox_browser_message_sender = OutboxBrowserMessageSender(
        session_maker=FakeFailingSessionMaker(errors),
        transport=fake_browser_channel_transport,
        outbox_model=AuthOutboxBrowserMessage,
    )

    with pytest.raises(RuntimeError, match="bug"):
        await outbox_browser_message_sender.run()

    assert recorded_pauses == [1, 2, 4, 8, 16, 30, 30]


@pytest.mark.usefixtures("shortened_timeouts")
async def test_run_silent_database_is_interrupted_and_retried(
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    recorded_pauses: list[float],
) -> None:
    """Соединение с базой замолчало без ошибки: проход прерывается по времени и повторяется, а не висит вечно."""
    outbox_browser_message_sender = OutboxBrowserMessageSender(
        session_maker=FakeSilentSessionMaker(RuntimeError("bug")),
        transport=fake_browser_channel_transport,
        outbox_model=AuthOutboxBrowserMessage,
    )

    with pytest.raises(RuntimeError, match="bug"):
        await outbox_browser_message_sender.run()

    assert recorded_pauses == [1]


@pytest.mark.usefixtures("recorded_pauses")
async def test_run_long_unavailable_database_raises(
    fake_browser_channel_transport: FakeBrowserChannelTransport,
) -> None:
    """Ни одного удачного прохода дольше отведённого времени — сбой выходит наружу, и процесс перезапускается."""
    errors = iter(make_database_unavailable_error, None)
    outbox_browser_message_sender = OutboxBrowserMessageSender(
        session_maker=FakeFailingSessionMaker(errors),
        transport=fake_browser_channel_transport,
        outbox_model=AuthOutboxBrowserMessage,
        stalled_after_seconds=0.01,
    )

    with pytest.raises(OperationalError):
        await outbox_browser_message_sender.run()
