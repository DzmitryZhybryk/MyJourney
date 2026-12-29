from collections.abc import Mapping
from typing import Any, Final

from app.auth.infra.events.published_topics import AUTH_PUBLISHED_TOPICS
from app.auth.infra.models import AuthOutboxEvent
from app.backoffice.infra.events.subscriptions import BACKOFFICE_SUBSCRIPTIONS
from app.shared.infra.kafka import KafkaSubscription, KafkaTopic
from app.shared.outbox.events.models import BaseOutboxEventModel
from app.users.infra.events.published_topics import USERS_PUBLISHED_TOPICS
from app.users.infra.models import UsersOutboxEvent

OUTBOX_EVENT_MODELS: Final[tuple[type[BaseOutboxEventModel], ...]] = (AuthOutboxEvent, UsersOutboxEvent)

# Kafka помнит прочитанное по имени группы: переименованная группа прочтёт свои топики с начала.
CONSUMER_GROUPS: Final[Mapping[str, tuple[KafkaSubscription[Any], ...]]] = {
    "backoffice": BACKOFFICE_SUBSCRIPTIONS,
}

EVENT_TOPICS: Final[tuple[KafkaTopic, ...]] = (
    *AUTH_PUBLISHED_TOPICS,
    *USERS_PUBLISHED_TOPICS,
    *(KafkaTopic.dead_letters(group) for group in CONSUMER_GROUPS),
)
