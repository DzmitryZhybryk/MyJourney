from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.application.schemas.signals import AuthSignalTypeEnum, TokenStaleSignal
from app.shared.infra.centrifugo import PersonalSignal
from app.shared.infra.centrifugo.publisher import TaskBusBrowserChannelPublisher
from tests.fakes import DeferredTask, FakeTaskBus


async def test_publish_personal_signal_defers_one_task_to_channel_of_its_user(fake_task_bus: FakeTaskBus) -> None:
    """Личный сигнал ставит одну задачу в сессии use case'а: канал этого пользователя и содержимое JSON-словарём."""
    session = cast(AsyncSession, object())

    await (
        TaskBusBrowserChannelPublisher(fake_task_bus)
        .bind_to(session)
        .publish(
            PersonalSignal(user_id=UUID(int=1), signal=TokenStaleSignal(type=AuthSignalTypeEnum.TOKEN_STALE)),
        )
    )

    assert fake_task_bus.bound_session is session
    assert fake_task_bus.bound.deferred == [
        DeferredTask(
            task_name="centrifugo.send_publication",
            lock=None,
            kwargs={
                "channel": "signals:#00000000-0000-0000-0000-000000000001",
                "data": {"type": "auth.token_stale"},
            },
        ),
    ]
