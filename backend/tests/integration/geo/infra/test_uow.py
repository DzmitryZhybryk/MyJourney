"""Транзакционную модель проверяет ``integration/shared/infra/db/postgres/test_uow.py``; здесь — проводка UoW."""

from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.geo.infra.uow import GeoUnitOfWork
from tests.builders import make_city_model


async def test_city_repository_read_works_inside_uow_transaction(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Чтение через ``uow.city_repository`` внутри ``transaction()`` видит город, зафиксированный другой сессией."""
    city_id = uuid4()
    async with session_factory() as writer:
        writer.add(make_city_model(city_id=city_id))
        await writer.commit()

    async with session_factory() as session:
        uow = GeoUnitOfWork(session)
        async with uow.transaction():
            cities = await uow.city_repository.find_cities_by_ids((city_id,))

    assert [city_entity.city_id for city_entity in cities] == [city_id]
