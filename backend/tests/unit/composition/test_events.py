"""
Обработчик или outbox, забытый в списках сборки, ничего не ломает: события просто не доходят. Поэтому списки
сверяются с кодом доменов.
"""

import inspect
from collections.abc import Callable
from types import ModuleType

from app.composition.events import CONSUMER_GROUPS, EVENT_TOPICS, OUTBOX_EVENT_MODELS
from app.shared.events import IntegrationEvent
from app.shared.infra.kafka import KafkaTopic
from app.shared.outbox.events.models import BaseOutboxEventModel


def test_consumer_groups_include_every_event_handler(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Каждый обработчик событий из ``infra/events/handlers.py`` подписан в своей группе."""
    handlers = {
        function
        for module in import_app_modules("*/infra/events/handlers.py")
        for _, function in inspect.getmembers(module, inspect.iscoroutinefunction)
        if function.__module__ == module.__name__
    }

    assert handlers
    assert handlers == {
        subscription.handle for subscriptions in CONSUMER_GROUPS.values() for subscription in subscriptions
    }


def test_consumer_groups_read_each_topic_once() -> None:
    """Топик в группе один раз: вторая подписка на него делила бы с первой одну отметку о прочтении."""
    for group, subscriptions in CONSUMER_GROUPS.items():
        topics = [subscription.topic for subscription in subscriptions]
        assert len(topics) == len(set(topics)), group


def test_event_topics_include_every_read_topic_and_dead_letters() -> None:
    """Процесс событий создаёт все топики, которые читают группы, и топик отложенных каждой группы."""
    topic_names = [topic.name for topic in EVENT_TOPICS]
    read_topics = {subscription.topic for subscriptions in CONSUMER_GROUPS.values() for subscription in subscriptions}
    dead_letters = {KafkaTopic.dead_letters(group).name for group in CONSUMER_GROUPS}

    assert read_topics | dead_letters <= set(topic_names)
    assert len(topic_names) == len(set(topic_names))


def test_event_topics_include_every_event(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """У каждого события есть топик: сам брокер его не создаст, и событие остановит отправку всех следующих."""
    event_names = {
        event.name
        for module in import_app_modules("shared/events/contracts/*.py")
        for _, event in inspect.getmembers(module, inspect.isclass)
        if issubclass(event, IntegrationEvent) and event.__module__ == module.__name__
    }

    assert event_names
    assert event_names <= {topic.name for topic in EVENT_TOPICS}


def test_outbox_event_models_include_every_outbox_table(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """События каждой таблицы outbox кто-то отправляет."""
    import_app_modules("*/infra/models/*.py")

    assert set(OUTBOX_EVENT_MODELS) == set(BaseOutboxEventModel.__subclasses__())
