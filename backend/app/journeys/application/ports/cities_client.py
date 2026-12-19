from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

__all__ = ["CitiesClientPort", "CityLocation", "GetCityLocationsResponse"]


@dataclass(frozen=True, slots=True)
class CityLocation:
    """
    Что journeys получает от geo о городе: страну и координаты.

    Свой тип даже при совпадении полей с результатом geo: фиксирует набор полей, который нужен
    journeys, и не пускает изменения схемы geo в код journeys.
    """

    city_id: UUID
    country_code: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class GetCityLocationsResponse:
    """Найденные города; несуществующих id здесь нет."""

    items: frozenset[CityLocation]


class CitiesClientPort(Protocol):
    """Исходящий вызов в geo, справочник городов."""

    async def get_city_locations(self, city_ids: Collection[UUID]) -> GetCityLocationsResponse:
        """
        Находит страну и координаты городов по id: поездка хранит их из справочника, а не те, что
        прислал клиент.

        Scenarios:
            - добавление поездки
            - правка поездки в ленте «Все путешествия»
            - расстояние нового маршрута при правке поездки

        Args:
            city_ids: Id городов

        Returns:
            Найденные города; несуществующих id в ответе нет
        """
        ...
