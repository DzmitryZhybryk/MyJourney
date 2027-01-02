from abc import ABC, abstractmethod
from collections.abc import Sequence

import sqlalchemy as sa

from app.shared.fractional_index.enums import MovePlacementEnum
from app.shared.fractional_index.models import SortKeyModel
from app.shared.infra.db.postgres.repository import BaseDBRepository


class BaseSortKeyRepository[ModelT: SortKeyModel, ScopeT](BaseDBRepository[ModelT], ABC):
    """
    Реализация ``SortKeyRepositoryPort`` поверх SQLAlchemy — одна на все модели с ``sort_key``.

    Наследник задаёт только область: ``_sort_key_scope`` переводит её в условия ``WHERE``
    (владелец, год, неудалённые…). Ключ блокировки выводится из области и имени таблицы.
    """

    @abstractmethod
    def _sort_key_scope(self, scope: ScopeT) -> Sequence[sa.ColumnElement[bool]]:
        """
        Переводит область порядка в условия выборки её строк.

        Scenarios:
            - любой список с ручным порядком: блокировка области и поиск ключей в ней

        Args:
            scope: Область порядка

        Returns:
            Условия ``WHERE``, вместе выделяющие строки области
        """
        raise NotImplementedError

    async def lock_sort_keys(self, scope: ScopeT) -> None:
        lock_key = f"{self._model.__tablename__}:{scope}"
        await self._session.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtextextended(lock_key, 0))))

    async def find_last_sort_key(self, scope: ScopeT) -> str | None:
        query = sa.select(sa.func.max(self._model.sort_key)).where(*self._sort_key_scope(scope))
        return await self._session.scalar(query)

    async def find_move_bounds(
        self, *, scope: ScopeT, neighbor_sort_key: str, placement: MovePlacementEnum
    ) -> tuple[str | None, str | None]:
        if placement is MovePlacementEnum.AFTER:
            next_query = sa.select(sa.func.min(self._model.sort_key)).where(
                *self._sort_key_scope(scope),
                self._model.sort_key > neighbor_sort_key,
            )
            return neighbor_sort_key, await self._session.scalar(next_query)

        previous_query = sa.select(sa.func.max(self._model.sort_key)).where(
            *self._sort_key_scope(scope),
            self._model.sort_key < neighbor_sort_key,
        )
        return await self._session.scalar(previous_query), neighbor_sort_key
