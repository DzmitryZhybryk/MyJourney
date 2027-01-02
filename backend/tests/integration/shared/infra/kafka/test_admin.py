from uuid import uuid4

import pytest
from aiokafka.admin import AIOKafkaAdminClient
from aiokafka.admin.config_resource import ConfigResource, ConfigResourceType

from app.shared.infra.kafka import KafkaTopic
from app.shared.infra.kafka.admin import ensure_topics
from app.shared.infra.kafka.exceptions import KafkaTopicConfigurationError, KafkaTopicCreationError
from app.shared.settings import KafkaSettings


async def _read_topic(
    *,
    admin_client: AIOKafkaAdminClient,
    name: str,
    config_names: tuple[str, ...],
) -> tuple[int, dict[str, str]]:
    """Число партиций топика и значения его настроек, как их хранит брокер."""
    [description] = await admin_client.describe_topics([name])
    resource = ConfigResource(ConfigResourceType.TOPIC, name, configs=dict.fromkeys(config_names, ""))
    [response] = await admin_client.describe_configs([resource])
    [described] = response.to_object()["resources"]
    configs = {entry["config_names"]: entry["config_value"] for entry in described["config_entries"]}
    return len(description["partitions"]), configs


@pytest.mark.parametrize(
    "topic", [KafkaTopic.compacted(f"topic-{uuid4()}"), KafkaTopic.dead_letters(f"group-{uuid4()}")]
)
async def test_ensure_topics_creates_declared_topic(
    kafka_settings: KafkaSettings,
    kafka_admin_client: AIOKafkaAdminClient,
    topic: KafkaTopic,
) -> None:
    """Топика нет — он создан с объявленными партициями и настройками."""
    await ensure_topics(settings=kafka_settings, topics=(topic,))

    created = await _read_topic(admin_client=kafka_admin_client, name=topic.name, config_names=tuple(topic.configs))
    assert created == (topic.partition_count, dict(topic.configs))


async def test_ensure_topics_existing_topic_updates_configs_only(
    kafka_settings: KafkaSettings,
    kafka_admin_client: AIOKafkaAdminClient,
) -> None:
    """Топик есть — настройки приведены к объявленным, а число партиций прежнее: иначе ключи сменили бы партицию."""
    name = f"topic-{uuid4()}"
    await ensure_topics(
        settings=kafka_settings, topics=(KafkaTopic(name=name, configs={"segment.ms": "1000"}, partition_count=1),)
    )

    await ensure_topics(
        settings=kafka_settings, topics=(KafkaTopic(name=name, configs={"segment.ms": "2000"}, partition_count=3),)
    )

    updated = await _read_topic(admin_client=kafka_admin_client, name=name, config_names=("segment.ms",))
    assert updated == (1, {"segment.ms": "2000"})


async def test_ensure_topics_refused_creation_raises(kafka_settings: KafkaSettings) -> None:
    """Брокер отказался создать топик — процесс событий не стартует, а не читает несуществующий топик."""
    topic = KafkaTopic(name="не латиница", configs={})

    with pytest.raises(KafkaTopicCreationError):
        await ensure_topics(settings=kafka_settings, topics=(topic,))


async def test_ensure_topics_refused_configs_raises(kafka_settings: KafkaSettings, kafka_topic: str) -> None:
    """Брокер отказался менять настройки существующего топика — это ошибка, а не молчаливое расхождение."""
    topic = KafkaTopic(name=kafka_topic, configs={"cleanup.policy": "nonsense"})

    with pytest.raises(KafkaTopicConfigurationError):
        await ensure_topics(settings=kafka_settings, topics=(topic,))
