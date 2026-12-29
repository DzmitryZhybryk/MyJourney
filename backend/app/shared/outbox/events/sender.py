import asyncio
import datetime as dt
import json
import time
from typing import NoReturn

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaError
from sqlalchemy.exc import OperationalError

from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.shared.logging import get_logger
from app.shared.outbox.events.models import BaseOutboxEventModel
from app.shared.outbox.events.repository import OutboxEventRepository

logger = get_logger(__name__)


class OutboxEventSender:
    """
    Отправляет события из outbox одного домена в Kafka: в порядке записи, каждое хотя бы один раз.

    Событие уходит повторно, если Kafka его приняла, а отметка об отправке не сохранилась: подписчик обязан
    пережить повтор.
    """

    def __init__(
        self,
        *,
        session_maker: SessionMaker,
        producer: AIOKafkaProducer,
        outbox_model: type[BaseOutboxEventModel],
        stalled_after_seconds: float = 300,
    ) -> None:
        self._session_maker = session_maker
        self._producer = producer
        self._outbox_model = outbox_model
        self._stalled_after_seconds = stalled_after_seconds

    async def run(self) -> NoReturn:
        """
        Отправляет события, пока процесс не остановят, и раз в сутки удаляет давно отправленные.

        Недоступность Kafka и базы пережидает с растущей паузой.

        Scenarios:
            - работа процесса событий

        Raises:
            KafkaError: Kafka давно не принимает события
            OperationalError: База давно недоступна
            TimeoutError: Kafka или база давно не отвечает
        """
        retry_pause_seconds = 1
        last_success_at = time.monotonic()
        next_cleanup_at = last_success_at
        while True:
            try:
                # Замолчавшее соединение с базой ошибки не даёт: без предела отправка встала бы без строки в логе.
                async with asyncio.timeout(60):
                    sent_count = await self._send_unsent_events()
                    last_success_at = time.monotonic()
                    if last_success_at >= next_cleanup_at:
                        # До удаления, а не после: иначе неудачная чистка повторялась бы каждый проход.
                        next_cleanup_at = last_success_at + dt.timedelta(days=1).total_seconds()
                        await self._delete_expired_events()
            except (KafkaError, OperationalError, TimeoutError) as exc:
                if time.monotonic() - last_success_at > self._stalled_after_seconds:
                    raise

                logger.warning(
                    "outbox.events_send_failed",
                    domain=self._outbox_model.metadata.schema,
                    error=repr(exc),
                    retry_in_seconds=retry_pause_seconds,
                )
                await asyncio.sleep(retry_pause_seconds)
                retry_pause_seconds = min(retry_pause_seconds * 2, 30)
                continue

            retry_pause_seconds = 1
            if sent_count == 0:
                await asyncio.sleep(1)

    async def _send_unsent_events(self) -> int:
        """
        Отправляет первые неотправленные события и помечает их одной транзакцией.

        Scenarios:
            - один проход отправки

        Returns:
            Сколько событий отправлено

        Raises:
            KafkaError: Kafka не подтвердила запись; ни одно событие прохода не помечено
            OperationalError: База недоступна
        """
        async with self._session_maker() as session:
            uow = BaseUnitOfWork(session)
            async with uow.transaction():
                outbox_event_repository = OutboxEventRepository(session=session, model=self._outbox_model)
                events = await outbox_event_repository.find_unsent_events_for_update(100)
                if not events:
                    return 0

                for event in events:
                    await self._producer.send_and_wait(
                        topic=event.event_name,
                        key=event.event_key.encode(),
                        value=json.dumps(event.payload, ensure_ascii=False).encode(),
                    )

                await outbox_event_repository.mark_events_sent(
                    event_ids=[event.id for event in events],
                    sent_at=dt.datetime.now(tz=dt.UTC),
                )
                await uow.commit()

        logger.info("outbox.events_sent", domain=self._outbox_model.metadata.schema, count=len(events))
        return len(events)

    async def _delete_expired_events(self) -> None:
        """
        Удаляет события, отправленные больше недели назад: до этого они нужны для отладки и восстановления топиков.

        Scenarios:
            - чистка outbox раз в сутки

        Raises:
            OperationalError: База недоступна
        """
        async with self._session_maker() as session:
            uow = BaseUnitOfWork(session)
            async with uow.transaction():
                outbox_event_repository = OutboxEventRepository(session=session, model=self._outbox_model)
                moment = dt.datetime.now(tz=dt.UTC) - dt.timedelta(days=7)
                deleted_count = await outbox_event_repository.delete_events_sent_before(moment)
                await uow.commit()

        logger.info("outbox.sent_events_deleted", domain=self._outbox_model.metadata.schema, count=deleted_count)
