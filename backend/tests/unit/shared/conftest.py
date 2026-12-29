"""
Читатель Kafka и возврат отложенных сами создают клиентов aiokafka и не дают их подставить, поэтому подменяются имена
классов в их модулях.
"""

import asyncio
from collections.abc import Callable
from functools import partial
from types import ModuleType

import pytest

from app.shared.infra.centrifugo import Signal
from app.shared.infra.kafka import consumer, dead_letters
from tests.fakes import FakeKafkaAdminClient, FakeKafkaBroker, FakeKafkaConsumer, FakeKafkaProducer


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
def shortened_timeouts(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """
    Пределы ``asyncio.timeout``, которые поставил код; наступают они в тысячу раз раньше: секунды кода — миллисекунды
    теста.
    """
    timeouts: list[float] = []
    original_timeout = asyncio.timeout

    def _timeout(seconds: float) -> asyncio.Timeout:
        timeouts.append(seconds)
        return original_timeout(seconds / 1000)

    monkeypatch.setattr(asyncio, "timeout", _timeout)
    return timeouts


@pytest.fixture
def fake_kafka_broker(monkeypatch: pytest.MonkeyPatch) -> FakeKafkaBroker:
    broker = FakeKafkaBroker()
    monkeypatch.setattr(consumer, "AIOKafkaConsumer", partial(FakeKafkaConsumer, broker))
    monkeypatch.setattr(dead_letters, "AIOKafkaConsumer", partial(FakeKafkaConsumer, broker))
    monkeypatch.setattr(dead_letters, "AIOKafkaAdminClient", partial(FakeKafkaAdminClient, broker))
    return broker


@pytest.fixture
def fake_kafka_producer(fake_kafka_broker: FakeKafkaBroker) -> FakeKafkaProducer:
    return FakeKafkaProducer(fake_kafka_broker)


@pytest.fixture(scope="module")
def signal_classes(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> tuple[type[Signal], ...]:
    """Все сигналы приложения; импортируется весь ``app``: иначе наследник вне ``signals.py`` не попал бы в проверку."""
    import_app_modules("**/*.py")

    found: set[type[Signal]] = set()
    pending: list[type[Signal]] = [Signal]
    while pending:
        for subclass in pending.pop().__subclasses__():
            if subclass.__module__.startswith("app.") and subclass not in found:
                found.add(subclass)
                pending.append(subclass)

    return tuple(sorted(found, key=lambda cls: f"{cls.__module__}.{cls.__qualname__}"))
