from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.shared.infra.procrastinate.bus import ProcrastinateTaskBus
from app.shared.infra.procrastinate.component import ProcrastinateApp

_TASK_NAME: Final[str] = "send_email"


async def test_session_bound_defer_enqueues_job_on_commit(
    procrastinate_app: ProcrastinateApp,
    queue_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """До ``commit()`` транзакции очередь пуста, после — задача в ней с lock'ом и аргументами."""
    await procrastinate_app.schema_manager.apply_schema_async()
    async with queue_session_factory() as session:
        uow = BaseUnitOfWork(session)
        async with uow.transaction():
            await (
                ProcrastinateTaskBus(procrastinate_app)
                .bind_to(uow.session)
                .defer(task_name=_TASK_NAME, lock="user-1", to="user@example.com")
            )
            jobs_before_commit = list(await procrastinate_app.job_manager.list_jobs_async())
            await uow.commit()

    jobs = await procrastinate_app.job_manager.list_jobs_async()

    assert jobs_before_commit == []
    assert [(job.task_name, job.lock, job.task_kwargs) for job in jobs] == [
        (_TASK_NAME, "user-1", {"to": "user@example.com"})
    ]


async def test_session_bound_defer_without_commit_leaves_queue_empty(
    procrastinate_app: ProcrastinateApp,
    queue_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Транзакция закончилась без ``commit()`` → задачи в очереди нет."""
    await procrastinate_app.schema_manager.apply_schema_async()
    async with queue_session_factory() as session:
        uow = BaseUnitOfWork(session)
        async with uow.transaction():
            await ProcrastinateTaskBus(procrastinate_app).bind_to(uow.session).defer(task_name=_TASK_NAME)

    assert list(await procrastinate_app.job_manager.list_jobs_async()) == []
