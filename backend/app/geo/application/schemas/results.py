from dataclasses import dataclass
from uuid import UUID

__all__ = [
    "CityLocation",
    "CityName",
    "CitySearchItem",
    "GetCitiesByIdsResult",
    "GetCityNamesResult",
    "SearchCitiesResult",
]


@dataclass(frozen=True, slots=True)
class CitySearchItem:
    """Один вариант в подсказках поиска; имя — на языке запроса."""

    city_id: UUID
    name: str
    country_code: str
    latitude: float
    longitude: float
    population: int | None


@dataclass(frozen=True, slots=True)
class SearchCitiesResult:
    """Результат поиска — упорядоченная выдача кандидатов."""

    items: tuple[CitySearchItem, ...]


@dataclass(frozen=True, slots=True)
class CityName:
    """Название города на языке запроса."""

    city_id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class GetCityNamesResult:
    """Названия найденных городов."""

    items: frozenset[CityName]


@dataclass(frozen=True, slots=True)
class CityLocation:
    """Где находится город: страна и координаты."""

    city_id: UUID
    country_code: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class GetCitiesByIdsResult:
    """Найденные города; несуществующих id здесь нет."""

    items: frozenset[CityLocation]
