"""
Procrastinate-задача вертикали каналов браузеров.

``centrifugo_blueprint`` подключает composition root вместе с blueprint'ами доменов. Транспорт задача берёт из
реестра компонентов воркера: он лежит в ``context.additional_context`` под ``WORKER_REGISTRY_KEY``.
"""

from procrastinate import Blueprint, JobContext

from app.shared.exceptions import TemporaryError
from app.shared.infra.centrifugo.ports import BrowserChannelTransportPort
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.procrastinate.component import WORKER_REGISTRY_KEY
from app.shared.infra.procrastinate.retry import RetryAfterStrategy
from app.shared.types import DictStrAny

centrifugo_blueprint = Blueprint()


@centrifugo_blueprint.task(
    name="centrifugo.send_publication",
    pass_context=True,
    retry=RetryAfterStrategy(
        max_attempts=3,
        wait=2,
        exponential_wait=2,
        retry_exceptions={TemporaryError},
    ),
)
async def send_publication(context: JobContext, *, channel: str, data: DictStrAny) -> None:
    """
    Отправляет публикацию в канал, на который подписаны браузеры.

    Временный сбой сервера каналов (``TemporaryError``) повторяется: до 3 повторов, экспоненциальный backoff
    от 2 сек; если сервер назвал срок (до 5 мин) — через него. Постоянный падает сразу.

    Scenarios:
        - домен сообщает открытым вкладкам пользователя, что показанные ими данные изменились

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в ``additional_context``; из реестра
            берётся ``BrowserChannelTransportPort``
        channel: Имя канала
        data: Содержимое публикации в JSON
    """
    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    await registry.get(BrowserChannelTransportPort).send(channel=channel, data=data)
