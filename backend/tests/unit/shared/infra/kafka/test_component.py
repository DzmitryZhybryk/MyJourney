import pytest
from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaConnectionError

from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.kafka.component import KafkaProducerComponent
from app.shared.settings import KafkaSettings


async def test_startup_failed_connection_stops_producer(
    kafka_settings: KafkaSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Подключиться не вышло — отправитель закрыт: ``shutdown`` не стартовавшего компонента никто не вызовет."""
    stopped: list[AIOKafkaProducer] = []
    original_stop = AIOKafkaProducer.stop

    async def _start(_producer: AIOKafkaProducer) -> None:
        raise KafkaConnectionError

    async def _stop(producer: AIOKafkaProducer) -> None:
        stopped.append(producer)
        await original_stop(producer)

    monkeypatch.setattr(AIOKafkaProducer, "start", _start)
    monkeypatch.setattr(AIOKafkaProducer, "stop", _stop)

    with pytest.raises(KafkaConnectionError):
        await KafkaProducerComponent(kafka_settings).startup(ComponentRegistry())

    assert len(stopped) == 1
