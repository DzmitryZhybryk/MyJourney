"""Транзакционная модель общая для всех доменных UoW и проверяется здесь один раз, на пробной таблице."""

import contextlib
from collections.abc import Awaitable, Callable
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.shared.infra.db.postgres.exceptions import NestedTransactionError
from app.shared.infra.db.postgres.uow import BaseUnitOfWork


async def _raise_boom(_uow: BaseUnitOfWork) -> None:
    raise RuntimeError("boom")


async def test_transaction_commit_persists_across_sessions(
    session_factory: async_sessionmaker[AsyncSession],
    uow_probe_table: sa.Table,
) -> None:
    """``commit()`` внутри ``transaction()`` фиксирует запись — она видна из новой сессии."""
    row_id = uuid4()
    async with session_factory() as session:
        uow = BaseUnitOfWork(session)
        async with uow.transaction():
            await uow.session.execute(sa.insert(uow_probe_table).values(id=row_id))
            await uow.commit()

    async with session_factory() as reader:
        found = await reader.scalar(sa.select(uow_probe_table.c.id).where(uow_probe_table.c.id == row_id))

    assert found == row_id


async def test_transaction_without_commit_rolls_back(
    session_factory: async_sessionmaker[AsyncSession],
    uow_probe_table: sa.Table,
) -> None:
    """Выход из ``transaction()`` без ``commit()`` откатывает запись — commit после выхода её не сохраняет."""
    row_id = uuid4()
    async with session_factory() as session:
        uow = BaseUnitOfWork(session)
        async with uow.transaction():
            await uow.session.execute(sa.insert(uow_probe_table).values(id=row_id))
        # Без rollback'а на выходе из transaction() этот commit сохранил бы запись.
        await uow.commit()

    async with session_factory() as reader:
        found = await reader.scalar(sa.select(uow_probe_table.c.id).where(uow_probe_table.c.id == row_id))

    assert found is None


async def test_exception_in_transaction_rolls_back(
    session_factory: async_sessionmaker[AsyncSession],
    uow_probe_table: sa.Table,
) -> None:
    """Исключение внутри ``transaction()`` пробрасывается и откатывает незакоммиченную запись."""
    row_id = uuid4()
    async with session_factory() as session:
        uow = BaseUnitOfWork(session)
        # PT012: блок намеренно составной — проверяем, что исключение проходит сквозь
        # transaction() (и откатывает), поэтому raise обязан быть внутри async with.
        with pytest.raises(RuntimeError, match="boom"):  # noqa: PT012
            async with uow.transaction():
                await uow.session.execute(sa.insert(uow_probe_table).values(id=row_id))
                raise RuntimeError("boom")
        # Без rollback'а на выходе из transaction() этот commit сохранил бы запись.
        await uow.commit()

    async with session_factory() as reader:
        found = await reader.scalar(sa.select(uow_probe_table.c.id).where(uow_probe_table.c.id == row_id))

    assert found is None


async def test_transaction_inside_open_block_on_same_session_raises_nested_transaction_error(
    session_factory: async_sessionmaker[AsyncSession],
    uow_probe_table: sa.Table,
) -> None:
    """Второй ``transaction()`` на той же сессии, даже у другого UoW, падает и не откатывает работу внешнего блока."""
    row_id = uuid4()
    async with session_factory() as session:
        outer_uow = BaseUnitOfWork(session)
        inner_uow = BaseUnitOfWork(session)
        async with outer_uow.transaction():
            await outer_uow.session.execute(sa.insert(uow_probe_table).values(id=row_id))
            with pytest.raises(NestedTransactionError):
                async with inner_uow.transaction():
                    pass
            await outer_uow.commit()

    async with session_factory() as reader:
        found = await reader.scalar(sa.select(uow_probe_table.c.id).where(uow_probe_table.c.id == row_id))

    assert found == row_id


@pytest.mark.parametrize(
    "end_first_block",
    [
        pytest.param(BaseUnitOfWork.commit, id="commit"),
        pytest.param(BaseUnitOfWork.flush, id="without_commit"),
        pytest.param(_raise_boom, id="exception"),
    ],
)
async def test_transaction_after_block_closed_opens_again(
    session_factory: async_sessionmaker[AsyncSession],
    uow_probe_table: sa.Table,
    end_first_block: Callable[[BaseUnitOfWork], Awaitable[None]],
) -> None:
    """Любой выход из блока снимает отметку с сессии — следующий ``transaction()`` открывается и коммитит."""
    row_id = uuid4()
    async with session_factory() as session:
        uow = BaseUnitOfWork(session)
        with contextlib.suppress(RuntimeError):
            async with uow.transaction():
                await end_first_block(uow)
        async with uow.transaction():
            await uow.session.execute(sa.insert(uow_probe_table).values(id=row_id))
            await uow.commit()

    async with session_factory() as reader:
        found = await reader.scalar(sa.select(uow_probe_table.c.id).where(uow_probe_table.c.id == row_id))

    assert found == row_id


async def test_limit_idle_transaction_applies_until_transaction_ends(db_engine: AsyncEngine) -> None:
    """Предел действует в транзакции, которая его задала, и не остаётся на соединении после коммита."""
    query = sa.text("SHOW idle_in_transaction_session_timeout")
    # Сессия на удержанном соединении: на движке теста она после коммита взяла бы новое и утечки не увидела.
    async with db_engine.connect() as connection, AsyncSession(bind=connection) as session:
        uow = BaseUnitOfWork(session)
        async with uow.transaction():
            await uow.limit_idle_transaction(70)
            limit_inside = await session.scalar(query)
            await uow.commit()

        limit_after = await session.scalar(query)

    assert (limit_inside, limit_after) == ("70s", "0")


async def test_session_property_returns_underlying_session(db_session: AsyncSession) -> None:
    """``session``-property отдаёт ту же сессию — шов для atomic-defer (``task_bus.bind_to(uow.session)``)."""
    uow = BaseUnitOfWork(db_session)

    assert uow.session is db_session
