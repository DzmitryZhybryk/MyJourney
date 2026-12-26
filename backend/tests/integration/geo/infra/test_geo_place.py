"""Проверяется база, а не загрузчик: место без стран он отвергает сам, и до ограничения такая строка не доходит."""

from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.domain.enums import PlaceKindEnum
from app.geo.infra.models import GeoPlace


async def test_geo_place_empty_country_codes_raises_integrity_error(db_session: AsyncSession) -> None:
    """Место с пустым списком стран база не принимает."""
    place_id = uuid4()
    db_session.add(
        GeoPlace(
            id=place_id,
            external_id=f"Test:{place_id}",
            kind=PlaceKindEnum.MOUNTAIN.value,
            name_en="Belukha",
            country_codes=[],
            latitude=49.81,
            longitude=86.59,
            notability=52,
        )
    )

    with pytest.raises(IntegrityError, match=GeoPlace.COUNTRY_CODES_NOT_EMPTY_CHECK_NAME):
        await db_session.commit()
