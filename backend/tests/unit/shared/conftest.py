"""
Читатель Kafka и возврат отложенных сами создают клиентов aiokafka и не дают их подставить, поэтому подменяются имена
классов в их модулях.
"""

import asyncio
from collections.abc import Callable
from functools import partial
from types import ModuleType

import pytest

from app.shared.exceptions import AppError
from app.shared.infra.centrifugo import Signal
from app.shared.infra.kafka import consumer, dead_letters
from tests.fakes import FakeKafkaAdminClient, FakeKafkaBroker, FakeKafkaConsumer, FakeKafkaProducer


def _qualified_name(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _find_app_subclasses[T](root: type[T]) -> set[type[T]]:
    """
    Наследники ``root`` любой глубины из модулей ``app``.

    Классы из тестовых модулей отброшены, чтобы чужой тестовый наследник не делал результат зависимым от порядка
    запуска.
    """
    found: set[type[T]] = set()
    pending: list[type[T]] = [root]
    while pending:
        for subclass in pending.pop().__subclasses__():
            if subclass.__module__.startswith("app.") and subclass not in found:
                found.add(subclass)
                pending.append(subclass)

    return found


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

    return tuple(sorted(_find_app_subclasses(Signal), key=_qualified_name))


@pytest.fixture(scope="module")
def app_error_tree(import_app_modules: Callable[[str], tuple[ModuleType, ...]]) -> tuple[type[AppError], ...]:
    """
    Все классы дерева ``AppError`` из модулей приложения, корень включительно.

    Импортируется весь ``app``: класс, объявленный вне ``exceptions``-модулей, иначе попадал бы в проверку лишь тогда,
    когда его успел импортировать предыдущий тест.
    """
    import_app_modules("**/*.py")

    return tuple(sorted({AppError, *_find_app_subclasses(AppError)}, key=_qualified_name))


@pytest.fixture(scope="module")
def app_error_leaves(app_error_tree: tuple[type[AppError], ...]) -> tuple[type[AppError], ...]:
    """Листья дерева ``AppError``: классы без наследников внутри ``app``."""
    return tuple(
        cls for cls in app_error_tree if not any(issubclass(other, cls) for other in app_error_tree if other is not cls)
    )
