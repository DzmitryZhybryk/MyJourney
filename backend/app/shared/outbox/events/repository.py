import datetime as dt
from collections.abc import Sequence

import sqlalchemy as sa

from app.shared.contracts import PublishedIntegrationEvent
from app.shared.infra.db.postgres.repository import BaseDBRepository
from app.shared.outbox.events.models import BaseOutboxEventModel


class OutboxEventRepository[ModelT: BaseOutboxEventModel](BaseDBRepository[ModelT]):
    """
    Таблица событий домена — одна реализация на все такие таблицы.

    Запись защищённая: наружу доменный репозиторий отдаёт по методу на событие и собирает его из своей сущности.
    """

    async def _insert_event(self, event: PublishedIntegrationEvent) -> None:
        """
        Добавляет событие в outbox без коммита: оно уйдёт подписчикам, только если use case закоммитит транзакцию.

        Scenarios:
            - use case, об изменениях которого должны узнать другие модули

        Args:
            event: Событие с состоянием после изменений use case'а
        """
        await self.insert(
            self._model(
                event_name=event.name,
                event_key=event.key,
                payload=event.model_dump(mode="json"),
                created_at=dt.datetime.now(tz=dt.UTC),
            )
        )

    async def find_unsent_events_for_update(self, limit: int) -> tuple[ModelT, ...]:
        """
        Находит первые неотправленные события в порядке записи и блокирует их строки до конца транзакции.

        Второй такой же отправитель ждёт на блокировке и после коммита первого этих строк уже не получает.

        Scenarios:
            - отправка событий из outbox брокеру

        Args:
            limit: Сколько событий взять за один раз

        Returns:
            Строки по возрастанию ``id``; пустой кортеж, если отправлять нечего
        """
        query = (
            sa.select(self._model)
            .where(self._model.sent_at.is_(None))
            .order_by(self._model.id)
            .limit(limit)
            .with_for_update()
        )
        return tuple(await self._session.scalars(query))

    async def mark_events_sent(self, *, event_ids: Sequence[int], sent_at: dt.datetime) -> None:
        """
        Помечает события отправленными: следующая отправка их не возьмёт.

        Scenarios:
            - отправка событий из outbox: брокер подтвердил запись всех взятых событий

        Args:
            event_ids: ``id`` подтверждённых событий
            sent_at: Время отправки, от него считается срок хранения строки
        """
        query = sa.update(self._model).where(self._model.id.in_(event_ids)).values(sent_at=sent_at)
        await self._session.execute(query)

    async def delete_events_sent_before(self, moment: dt.datetime) -> int:
        """
        Удаляет старые строки уже отправленных событий, чтобы таблица не росла вечно.

        Ещё не отправленная строка не удаляется, даже если она старая: её событие никто не получил.

        Scenarios:
            - чистка outbox раз в сутки

        Args:
            moment: Удаляются строки, отправленные до этого времени

        Returns:
            Число удалённых строк
        """
        query = sa.delete(self._model).where(self._model.sent_at < moment)
        return await self._delete_and_count(query)
