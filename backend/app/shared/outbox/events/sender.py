import datetime as dt
import json
from typing import NoReturn

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaError

from app.shared.heartbeat import Heartbeat
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.db.postgres.failures import TRANSIENT_DATABASE_ERRORS
from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.shared.logging import get_logger
from app.shared.outbox.events.models import BaseOutboxEventModel
from app.shared.outbox.events.repository import OutboxEventRepository
from app.shared.outbox.loop import run_outbox_loop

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
        heartbeat: Heartbeat,
    ) -> None:
        self._session_maker = session_maker
        self._producer = producer
        self._outbox_model = outbox_model
        self._heartbeat = heartbeat

    async def run(self) -> NoReturn:
        """
        Отправляет события, пока процесс не остановят.

        Недоступность Kafka и базы пережидает с растущей паузой.

        Scenarios:
            - работа процесса событий

        Raises:
            KafkaError: Kafka давно не принимает события
            OperationalError: База давно недоступна
            TimeoutError: Kafka или база давно не отвечает
        """
        await run_outbox_loop(
            run_pass=self._send_unsent_events,
            transient_errors=(KafkaError, *TRANSIENT_DATABASE_ERRORS),
            failure_event="outbox.events_send_failed",
            domain=self._outbox_model.metadata.schema,
            heartbeat=self._heartbeat,
        )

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
