import datetime as dt
from collections.abc import Sequence
from uuid import UUID

import sqlalchemy as sa

from app.shared.infra.centrifugo import Signal
from app.shared.infra.db.postgres.repository import BaseDBRepository
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel


class OutboxBrowserMessageRepository[ModelT: BaseOutboxBrowserMessageModel](BaseDBRepository[ModelT]):
    """
    Таблица сообщений домена браузеру — одна реализация на все такие таблицы.

    Запись защищённая: наружу доменный репозиторий отдаёт по методу на сообщение и собирает его сам.
    """

    async def _insert_personal_signal(self, *, user_id: UUID, signal: Signal) -> None:
        """
        Добавляет сигнал во все открытые вкладки пользователя без коммита: он уйдёт, только если use case закоммитит.

        Старше пяти минут сигнал не отправляется: потерянный ничего не ломает, вкладка узнает об изменении сама.

        Scenarios:
            - домен сообщает открытым вкладкам пользователя, что показанные ими данные изменились

        Args:
            user_id: Пользователь, чьим вкладкам нужен сигнал
            signal: Сигнал
        """
        await self.insert(
            self._model(
                channel=f"signals:#{user_id}",
                data=signal.model_dump(mode="json"),
                expires_at=dt.datetime.now(tz=dt.UTC) + dt.timedelta(minutes=5),
            )
        )

    async def find_browser_messages_for_update(self, limit: int) -> tuple[ModelT, ...]:
        """
        Находит первые сообщения в порядке записи и блокирует их строки до конца транзакции.

        Второй такой же отправитель ждёт на блокировке и после коммита первого этих строк уже не получает.

        Scenarios:
            - отправка сообщений из outbox браузерам

        Args:
            limit: Сколько сообщений взять за один раз

        Returns:
            Строки по возрастанию ``id``; пустой кортеж, если отправлять нечего
        """
        query = sa.select(self._model).order_by(self._model.id).limit(limit).with_for_update()
        return tuple(await self._session.scalars(query))

    async def delete_browser_messages(self, message_ids: Sequence[int]) -> None:
        """
        Удаляет разобранные сообщения: отправленные, просроченные и отвергнутые.

        Scenarios:
            - отправка сообщений из outbox браузерам: проход закончен

        Args:
            message_ids: ``id`` разобранных сообщений
        """
        query = sa.delete(self._model).where(self._model.id.in_(message_ids))
        await self._session.execute(query)
