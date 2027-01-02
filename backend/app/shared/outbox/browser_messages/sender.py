import datetime as dt
from http import HTTPStatus
from typing import NoReturn

from app.shared.heartbeat import Heartbeat
from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.db.postgres.failures import TRANSIENT_DATABASE_ERRORS
from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError
from app.shared.logging import get_logger
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel
from app.shared.outbox.browser_messages.repository import OutboxBrowserMessageRepository
from app.shared.outbox.loop import OUTBOX_PASS_TIMEOUT_SECONDS, run_outbox_loop

logger = get_logger(__name__)


class OutboxBrowserMessageSender:
    """
    Отправляет сообщения браузеру из outbox одного домена: в порядке записи, каждое хотя бы один раз.

    Сообщение уходит повторно, если сервер каналов его принял, а удаление строки не сохранилось.
    """

    def __init__(
        self,
        *,
        session_maker: SessionMaker,
        transport: BrowserChannelTransportPort,
        outbox_model: type[BaseOutboxBrowserMessageModel],
        heartbeat: Heartbeat,
    ) -> None:
        self._session_maker = session_maker
        self._transport = transport
        self._outbox_model = outbox_model
        self._heartbeat = heartbeat

    async def run(self) -> NoReturn:
        """
        Отправляет сообщения, пока процесс не остановят.

        Недоступность сервера каналов и базы пережидает с растущей паузой.

        Scenarios:
            - работа процесса сообщений браузеру

        Raises:
            ExternalAPITemporaryError: Сервер каналов давно недоступен
            ExternalAPIPersistentError: Сервер каналов не принимает ключ
            OperationalError: База давно недоступна
            TimeoutError: Сервер каналов или база давно не отвечает
        """
        await run_outbox_loop(
            run_pass=self._send_browser_messages,
            transient_errors=(ExternalAPITemporaryError, *TRANSIENT_DATABASE_ERRORS),
            failure_event="outbox.browser_messages_send_failed",
            domain=self._outbox_model.metadata.schema,
            heartbeat=self._heartbeat,
        )

    async def _send_browser_messages(self) -> int:
        """
        Отправляет первые сообщения и удаляет их строки одной транзакцией; просроченные удаляет без отправки.

        Сообщение, которое сервер каналов отверг, тоже удаляется: повтор его не спасёт, а следующие оно задержало бы.

        Scenarios:
            - один проход отправки

        Returns:
            Сколько строк взято из outbox

        Raises:
            ExternalAPITemporaryError: Сервер каналов недоступен; все строки прохода остались в outbox
            ExternalAPIPersistentError: Сервер каналов не принимает ключ; все строки прохода остались в outbox
            OperationalError: База недоступна
        """
        async with self._session_maker() as session:
            uow = BaseUnitOfWork(session)
            async with uow.transaction():
                await uow.limit_idle_transaction(OUTBOX_PASS_TIMEOUT_SECONDS + 10)
                outbox_repository = OutboxBrowserMessageRepository(session=session, model=self._outbox_model)
                messages = await outbox_repository.find_browser_messages_for_update(100)
                if not messages:
                    return 0

                now = dt.datetime.now(tz=dt.UTC)
                live_messages = [
                    message for message in messages if message.expires_at is None or message.expires_at > now
                ]
                sent_count = 0
                for message in live_messages:
                    try:
                        await self._transport.send(channel=message.channel, data=message.data)
                    except ExternalAPIPersistentError as exc:
                        if exc.status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                            raise

                        logger.exception(
                            "outbox.browser_message_rejected",
                            domain=self._outbox_model.metadata.schema,
                            channel=message.channel,
                            status=exc.status,
                        )
                    else:
                        sent_count += 1

                await outbox_repository.delete_browser_messages([message.id for message in messages])
                await uow.commit()

        expired_count = len(messages) - len(live_messages)
        if expired_count:
            logger.warning(
                "outbox.browser_messages_expired",
                domain=self._outbox_model.metadata.schema,
                count=expired_count,
            )

        if sent_count:
            logger.info("outbox.browser_messages_sent", domain=self._outbox_model.metadata.schema, count=sent_count)

        return len(messages)
