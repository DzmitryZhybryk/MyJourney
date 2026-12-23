"""FastAPI-зависимость издателя в каналы браузеров."""

from fastapi import Request

from app.shared.infra.centrifugo.ports import BrowserChannelPublisherPort
from app.shared.infra.centrifugo.publisher import TaskBusBrowserChannelPublisher
from app.shared.infra.fastapi.app import BFastAPI
from app.shared.infra.procrastinate.bus import ProcrastinateTaskBus

__all__ = [
    "browser_channel_publisher_dependency",
]


def browser_channel_publisher_dependency(request: Request) -> BrowserChannelPublisherPort:
    """
    Возвращает издателя в каналы браузеров поверх шины задач из реестра приложения.

    Scenarios:
        - запрос, после use case'а которого открытые вкладки должны перечитать данные
    """
    app: BFastAPI = request.app
    return TaskBusBrowserChannelPublisher(app.registry.get(ProcrastinateTaskBus))
