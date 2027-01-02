from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.shared.infra.di.registry import ComponentRegistry


@dataclass(frozen=True, slots=True)
class KafkaSubscription[MessageT]:
    """
    Подписка группы на топик: как разобрать сообщение и чем его обработать.

    Разбор отделён от обработки: сообщение, которое не разбирается, повторять бесполезно, а сбой обработчика
    может пройти сам.
    """

    topic: str
    parse: Callable[[bytes], MessageT]
    handle: Callable[[MessageT, ComponentRegistry], Awaitable[None]]
