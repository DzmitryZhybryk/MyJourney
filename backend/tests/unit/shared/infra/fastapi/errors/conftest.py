import pytest
from starlette.requests import Request


@pytest.fixture
def bare_request() -> Request:
    """Минимальный HTTP-запрос для прямого вызова хендлера; свой на каждый тест — хендлер пишет в его состояние."""
    return Request({"type": "http"})
