from aiokafka import AIOKafkaProducer

from app.shared.infra.di.base import BaseComponent
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import KafkaSettings


class KafkaProducerComponent(BaseComponent):
    def __init__(self, settings: KafkaSettings) -> None:
        self._producer = AIOKafkaProducer(**settings.kafka_connection_kwargs, acks="all")

    async def startup(self, registry: ComponentRegistry) -> None:
        try:
            await self._producer.start()
        except BaseException:
            await self._producer.stop()
            raise

        registry.set(key=AIOKafkaProducer, value=self._producer)

    async def shutdown(self) -> None:
        await self._producer.stop()
