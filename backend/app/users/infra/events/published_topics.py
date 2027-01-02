from typing import Final

from app.shared.infra.kafka import KafkaTopic
from app.users.contracts.published_events import PublishedProfileChangedEvent

USERS_PUBLISHED_TOPICS: Final[tuple[KafkaTopic, ...]] = (KafkaTopic.compacted(PublishedProfileChangedEvent.name),)
