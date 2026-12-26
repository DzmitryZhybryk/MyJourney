import pytest
from procrastinate import JobContext

from app.shared.exceptions import TemporaryError
from app.shared.infra.centrifugo.tasks import send_publication
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError
from tests.fakes import FakeBrowserChannelTransport


async def test_send_publication_hands_channel_and_data_to_transport(
    job_context: JobContext,
    fake_browser_channel_transport: FakeBrowserChannelTransport,
) -> None:
    """Канал и содержимое из аргументов задачи доходят до транспорта без изменений."""
    await send_publication(job_context, channel="signals:#user-1", data={"type": "auth.token_stale"})

    assert fake_browser_channel_transport.sent == [("signals:#user-1", {"type": "auth.token_stale"})]


async def test_send_publication_propagates_transport_error(
    job_context: JobContext,
    fake_browser_channel_transport: FakeBrowserChannelTransport,
) -> None:
    """Ошибка транспорта не глотается: по ней очередь решает, повторять ли задачу."""
    fake_browser_channel_transport.error = ExternalAPITemporaryError(method="POST", url="u", status=503, message="m")

    with pytest.raises(ExternalAPITemporaryError):
        await send_publication(job_context, channel="signals:#user-1", data={})


@pytest.mark.parametrize(
    ("error", "is_retried"),
    [
        (ExternalAPITemporaryError(method="POST", url="u", status=503, message="m"), True),
        (TemporaryError(), True),
        (ExternalAPIPersistentError(method="POST", url="u", status=404, message="m"), False),
    ],
)
def test_send_publication_retries_any_temporary_error(
    job_context: JobContext, error: Exception, is_retried: bool
) -> None:
    """Временный сбой повторяется, постоянный — нет."""
    retry_strategy = send_publication.retry_strategy
    assert retry_strategy is not None

    decision = retry_strategy.get_retry_decision(exception=error, job=job_context.job)

    assert (decision is not None) is is_retried
