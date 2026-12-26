"""
In-memory фейки geo: репозиторий поверх ``list[CityEntity]`` и UoW вокруг него.

Реализуют порты ``app.geo.application.ports.*`` — тот же контракт, что и боевые реализации,
поэтому ``ty`` ловит расхождение сигнатур. Репозиторий ищет по префиксу имени en/ru без учёта регистра,
сортирует по убыванию населения и режет по лимиту, чтобы тот же фейк годился и на api-уровне через
``app.dependency_overrides``. Диакритику и «ё» сворачивает SQL — это проверяет integration-тест репозитория.
"""

from collections.abc import AsyncGenerator, Collection
from contextlib import asynccontextmanager
from uuid import UUID

from app.geo.application.ports.city_repository import CityRepositoryPort
from app.geo.application.ports.unit_of_work import GeoUnitOfWorkPort
from app.geo.domain.entities import CityEntity
from app.geo.domain.enums import LanguageEnum


class FakeCityRepository(CityRepositoryPort):
    """Фейк read-only поиска городов поверх ``list`` с префиксным матчем по имени."""

    def __init__(self) -> None:
        self.cities: list[CityEntity] = []

    async def search_cities_by_name(self, *, search_text: str, limit: int) -> tuple[CityEntity, ...]:
        matched = [
            city_entity
            for city_entity in self.cities
            if self._matches_prefix(city_entity=city_entity, prefix=search_text.lower())
        ]
        matched.sort(key=lambda city_entity: (city_entity.population is None, -(city_entity.population or 0)))
        return tuple(matched[:limit])

    async def find_cities_by_ids(self, city_ids: Collection[UUID]) -> frozenset[CityEntity]:
        return frozenset(city_entity for city_entity in self.cities if city_entity.city_id in city_ids)

    @staticmethod
    def _matches_prefix(*, city_entity: CityEntity, prefix: str) -> bool:
        """Совпадение, если имя на en ИЛИ ru начинается с префикса без учёта регистра."""
        names = (
            city_entity.localized_name(LanguageEnum.EN),
            city_entity.localized_name(LanguageEnum.RU),
        )
        return any(name is not None and name.lower().startswith(prefix) for name in names)


class FakeGeoUnitOfWork(GeoUnitOfWorkPort):
    """In-memory UoW geo: фейк-репозиторий и no-op ``transaction``, считающая открытые области."""

    def __init__(self, city_repository: CityRepositoryPort) -> None:
        self.city_repository = city_repository
        self.transactions_started = 0

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        self.transactions_started += 1
        yield
