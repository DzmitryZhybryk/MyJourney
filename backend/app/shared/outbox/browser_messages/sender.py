import asyncio
import datetime as dt
import time
from http import HTTPStatus
from typing import NoReturn

import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from app.shared.infra.centrifugo import BrowserChannelTransportPort
from app.shared.infra.db.postgres.component import SessionMaker
from app.shared.infra.db.postgres.uow import BaseUnitOfWork
from app.shared.infra.http.exceptions import ExternalAPIPersistentError, ExternalAPITemporaryError
from app.shared.logging import get_logger
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel
from app.shared.outbox.browser_messages.repository import OutboxBrowserMessageRepository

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
        stalled_after_seconds: float = 300,
    ) -> None:
        self._session_maker = session_maker
        self._transport = transport
        self._outbox_model = outbox_model
        self._stalled_after_seconds = stalled_after_seconds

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
        retry_pause_seconds = 1
        last_success_at = time.monotonic()
        while True:
            try:
                # Замолчавшее соединение с базой ошибки не даёт: без предела отправка встала бы без строки в логе.
                async with asyncio.timeout(60):
                    taken_count = await self._send_browser_messages()
                    last_success_at = time.monotonic()
            except (ExternalAPITemporaryError, OperationalError, TimeoutError) as exc:
                if time.monotonic() - last_success_at > self._stalled_after_seconds:
                    raise

                logger.warning(
                    "outbox.browser_messages_send_failed",
                    domain=self._outbox_model.metadata.schema,
                    error=repr(exc),
                    retry_in_seconds=retry_pause_seconds,
                )
                await asyncio.sleep(retry_pause_seconds)
                retry_pause_seconds = min(retry_pause_seconds * 2, 30)
                continue

            retry_pause_seconds = 1
            if taken_count == 0:
                await asyncio.sleep(1)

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
                # Процесс может пропасть, не закрыв соединение: без предела база держала бы взятые строки часами.
                await session.execute(sa.text("SET LOCAL idle_in_transaction_session_timeout = '70s'"))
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
