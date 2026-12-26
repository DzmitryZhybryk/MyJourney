from collections.abc import Sequence

from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.admin.config_resource import ConfigResource, ConfigResourceType
from aiokafka.errors import NoError, TopicAlreadyExistsError

from app.shared.infra.kafka.exceptions import KafkaTopicConfigurationError, KafkaTopicCreationError
from app.shared.infra.kafka.topic import KafkaTopic
from app.shared.logging import get_logger
from app.shared.settings import KafkaSettings

logger = get_logger(__name__)


async def ensure_topics(*, settings: KafkaSettings, topics: Sequence[KafkaTopic]) -> None:
    """
    Создаёт недостающие топики и приводит настройки существующих к объявленным.

    Число партиций существующего топика не меняется: с другим числом ключ попадёт в другую партицию, и порядок
    его сообщений потеряется.

    Scenarios:
        - старт процесса, который отправляет и читает события: брокер сам топики не создаёт

    Args:
        settings: Подключение к Kafka
        topics: Топики, которые должны существовать

    Raises:
        KafkaError: Брокер недоступен
        KafkaTopicCreationError: Брокер отказался создать топик
        KafkaTopicConfigurationError: Брокер отказался применить настройки топика
    """
    admin_client = AIOKafkaAdminClient(**settings.kafka_connection_kwargs)
    try:
        await admin_client.start()

        create_response = await admin_client.create_topics(
            [
                NewTopic(
                    name=topic.name,
                    num_partitions=topic.partition_count,
                    replication_factor=1,
                    topic_configs=dict(topic.configs),
                )
                for topic in topics
            ],
        )
        for creation in create_response.to_object()["topic_errors"]:
            if creation["error_code"] == TopicAlreadyExistsError.errno:
                logger.info("kafka.topic.already_exists", topic=creation["topic"])
                continue

            if creation["error_code"] != NoError.errno:
                raise KafkaTopicCreationError(
                    topic=creation["topic"],
                    error_code=creation["error_code"],
                    reason=creation["error_message"],
                )

            logger.info("kafka.topic.created", topic=creation["topic"])

        alter_responses = await admin_client.alter_configs(
            [ConfigResource(ConfigResourceType.TOPIC, topic.name, configs=dict(topic.configs)) for topic in topics],
        )
        for alter_response in alter_responses:
            for alteration in alter_response.to_object()["resources"]:
                if alteration["error_code"] != NoError.errno:
                    raise KafkaTopicConfigurationError(
                        topic=alteration["resource_name"],
                        error_code=alteration["error_code"],
                        reason=alteration["error_message"],
                    )
    finally:
        await admin_client.close()
