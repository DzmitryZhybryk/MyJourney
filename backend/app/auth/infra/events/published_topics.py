from typing import Final

from app.auth.contracts.published_events import PublishedAccountChangedEvent
from app.shared.infra.kafka import KafkaTopic

AUTH_PUBLISHED_TOPICS: Final[tuple[KafkaTopic, ...]] = (KafkaTopic.compacted(PublishedAccountChangedEvent.name),)
