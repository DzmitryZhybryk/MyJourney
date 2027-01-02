"""
Отправку и удаление строк проверяет ``integration/shared/outbox/browser_messages/test_outbox_browser_message_sender.py``
на настоящей базе, паузы и повторы — ``unit/shared/outbox/test_loop.py``; здесь — какие сбои отправитель пережидает.
"""

import pytest
from structlog.testing import capture_logs

from app.auth.infra.models import AuthOutboxBrowserMessage
from app.shared.heartbeat import Heartbeat
from app.shared.infra.http.exceptions import ExternalAPITemporaryError
from app.shared.outbox.browser_messages.sender import OutboxBrowserMessageSender
from tests.builders import make_database_unavailable_error
from tests.fakes import FakeBrowserChannelTransport, FakeFailingSessionMaker


@pytest.mark.usefixtures("recorded_pauses")
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(
            ExternalAPITemporaryError(method="POST", url="/publish", status=503, message="unavailable"),
            id="channel-server",
        ),
        pytest.param(make_database_unavailable_error(), id="database"),
    ],
)
async def test_run_unavailable_dependency_is_logged_and_retried(
    error: Exception,
    fake_browser_channel_transport: FakeBrowserChannelTransport,
    heartbeat: Heartbeat,
) -> None:
    """
    Недоступность сервера каналов и базы пережидается, в логе — домен и пауза. Любой другой сбой останавливает отправку.
    """
    outbox_browser_message_sender = OutboxBrowserMessageSender(
        session_maker=FakeFailingSessionMaker(iter([error, RuntimeError("bug")])),
        transport=fake_browser_channel_transport,
        outbox_model=AuthOutboxBrowserMessage,
        heartbeat=heartbeat,
    )

    with capture_logs() as logs, pytest.raises(RuntimeError, match="bug"):
        await outbox_browser_message_sender.run()

    assert logs == [
        {
            "event": "outbox.browser_messages_send_failed",
            "domain": "auth",
            "error": repr(error),
            "retry_in_seconds": 1,
            "log_level": "warning",
        }
    ]
