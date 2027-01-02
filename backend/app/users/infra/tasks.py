"""Фоновые задачи домена users; их список собирает и подключает точка сборки процесса."""

from procrastinate import Blueprint, JobContext, RetryStrategy

from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.procrastinate.component import WORKER_REGISTRY_KEY
from app.users.application.services.cleanup import CleanupService
from app.users.infra.uow import UserUnitOfWork

users_blueprint = Blueprint()


@users_blueprint.periodic(cron="0 3 * * *")
@users_blueprint.task(
    name="users.delete_sent_outbox_events",
    pass_context=True,
    retry=RetryStrategy(max_attempts=3, wait=10, exponential_wait=2),
)
async def delete_sent_outbox_events(context: JobContext, *, timestamp: int) -> None:
    """
    Каждую ночь удаляет старые события, которые уже отправлены другим модулям.

    Если не получилось, пробует ещё до 3 раз с растущей паузой, начиная с 10 секунд. Повторять безопасно:
    удалённое второй раз не удалится.

    Scenarios:
        - ночная чистка отправленных событий

    Args:
        context: Procrastinate JobContext с реестром компонентов воркера в ``additional_context``
        timestamp: Момент запуска по расписанию; procrastinate передаёт его каждой периодической задаче
    """
    registry: ComponentRegistry = context.additional_context[WORKER_REGISTRY_KEY]
    async with registry.get(SessionMaker)() as session:
        cleanup_service = CleanupService(UserUnitOfWork(session))
        await cleanup_service.delete_sent_outbox_events()
