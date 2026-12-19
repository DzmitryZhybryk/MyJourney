from collections.abc import Collection
from uuid import UUID

from sqlalchemy import Select, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.application.ports.city_repository import CityRepositoryPort
from app.geo.domain.entities import CityEntity
from app.geo.domain.value_objects import LocalizedNames
from app.geo.infra.models import GeoCity
from app.geo.infra.models.expressions import name_search_key
from app.shared.infra.db.postgres.repository import BaseDBRepository


class CityRepository(BaseDBRepository[GeoCity], CityRepositoryPort):
    """Чтение городов из газеттира: поиск по началу имени и выборка по id."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session=session, model=GeoCity)

    async def search_cities_by_name(self, *, search_text: str, limit: int) -> tuple[CityEntity, ...]:
        query = self._prefix_query(search_text)
        # По убыванию населения (без населения — в конце), tie-break по external_id.
        query = query.order_by(GeoCity.population.desc().nulls_last(), GeoCity.external_id).limit(limit)
        result = await self._session.execute(query)
        return tuple(self._to_entity(city_model) for city_model in result.scalars())

    async def find_cities_by_ids(self, city_ids: Collection[UUID]) -> frozenset[CityEntity]:
        query = select(GeoCity).where(GeoCity.id.in_(city_ids))
        result = await self._session.execute(query)
        return frozenset(self._to_entity(city_model) for city_model in result.scalars())

    def _prefix_query(self, search_text: str) -> Select[GeoCity]:
        """
        Префиксный матч по ``name_en``/``name_ru`` без учёта регистра и диакритики.

        Ввод нормализуется в базе тем же ``name_search_key``, что и индекс, — правила
        ``unaccent`` живут только там. ``starts_with``, а не ``LIKE``: ключ ввода — SQL-выражение,
        ``autoescape`` его не экранирует, а у ``starts_with`` метасимволов нет. Ложится на btree
        ``text_pattern_ops`` по ключу range-scan'ом для запроса любой длины (даже 1 символ).

        Scenarios:
            - автокомплит города в полях маршрута
        """
        search_key = name_search_key(literal(search_text))
        return select(GeoCity).where(
            or_(
                func.starts_with(name_search_key(GeoCity.name_en), search_key),
                func.starts_with(name_search_key(GeoCity.name_ru), search_key),
            ),
        )

    @staticmethod
    def _to_entity(city_model: GeoCity) -> CityEntity:
        return CityEntity(
            city_id=city_model.id,
            names=LocalizedNames(en=city_model.name_en, ru=city_model.name_ru),
            country_code=city_model.country_code,
            latitude=city_model.latitude,
            longitude=city_model.longitude,
            population=city_model.population,
        )
