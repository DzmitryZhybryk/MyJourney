import json
from collections.abc import Callable
from typing import Final

import httpx
import pytest

from app.shared.infra.centrifugo.centrifugo_client import CentrifugoClient
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError

_BASE_URL: Final[str] = "http://centrifugo.test/api"

type _InstallTransport = Callable[[Callable[[httpx.Request], httpx.Response]], None]


async def test_send_posts_channel_and_data_in_transport_error_mode(
    install_mock_transport: _InstallTransport,
    make_centrifugo_client: Callable[[str], CentrifugoClient],
) -> None:
    """POST ``/publish`` с каналом и содержимым; заголовок просит отдавать ошибку HTTP-статусом, а не в теле 200."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"result": {}})

    install_mock_transport(handler)

    await make_centrifugo_client(_BASE_URL).send(channel="signals:#user-1", data={"type": "auth.token_stale"})

    assert len(requests) == 1
    assert (requests[0].method, str(requests[0].url)) == ("POST", f"{_BASE_URL}/publish")
    assert requests[0].headers["X-Centrifugo-Error-Mode"] == "transport"
    assert json.loads(requests[0].content) == {"channel": "signals:#user-1", "data": {"type": "auth.token_stale"}}


@pytest.mark.parametrize(
    ("status", "expected_error"),
    [
        pytest.param(500, ExternalAPITemporaryError, id="internal"),
        pytest.param(429, ExternalAPITemporaryError, id="too-many-requests"),
        pytest.param(404, ExternalAPIPersistentError, id="unknown-channel"),
    ],
)
async def test_send_error_status_raises_error_of_its_kind(
    install_mock_transport: _InstallTransport,
    make_centrifugo_client: Callable[[str], CentrifugoClient],
    status: int,
    expected_error: type[Exception],
) -> None:
    """Сбой, который может пройти, — временная ошибка; неизвестный канал — постоянная, повтор не поможет."""
    install_mock_transport(lambda request: httpx.Response(status, json={"code": 100, "message": "error"}))

    with pytest.raises(expected_error):
        await make_centrifugo_client(_BASE_URL).send(channel="signals:#user-1", data={})
