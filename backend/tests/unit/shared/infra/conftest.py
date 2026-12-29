"""
``BaseHTTPClient`` создаёт свой ``httpx.AsyncClient`` в ``__init__`` и не даёт подставить транспорт, поэтому
подменяется конструктор ``httpx.AsyncClient``.
"""

import asyncio
from collections.abc import Callable

import httpx
import pytest

from tests.builders import InstallTransport


@pytest.fixture
def install_mock_transport(monkeypatch: pytest.MonkeyPatch) -> InstallTransport:
    """
    Возвращает ``install(handler)``: подменяет ``httpx.AsyncClient`` на mock-транспортный.

    Вызови ``install(handler)`` ДО конструирования клиента. ``handler`` — ``Request -> Response``;
    может бросать httpx-ошибки (``ReadTimeout``, ``ConnectError``) для проверки их маппинга.
    """

    def _install(handler: Callable[[httpx.Request], httpx.Response]) -> None:
        original_async_client = httpx.AsyncClient

        def patched(*, base_url: str = "", **_ignored: object) -> httpx.AsyncClient:
            return original_async_client(transport=httpx.MockTransport(handler), base_url=base_url)

        monkeypatch.setattr(httpx, "AsyncClient", patched)

    return _install


@pytest.fixture
def recorded_pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Длины пауз, которые выдержал код; сами паузы не ждём."""
    pauses: list[float] = []
    original_sleep = asyncio.sleep

    async def _sleep(delay: float) -> None:
        pauses.append(delay)
        await original_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", _sleep)
    return pauses


@pytest.fixture
def shortened_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Предел ``asyncio.timeout`` наступает в тысячу раз раньше: секунды кода — миллисекунды теста."""
    original_timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda seconds: original_timeout(seconds / 1000))
