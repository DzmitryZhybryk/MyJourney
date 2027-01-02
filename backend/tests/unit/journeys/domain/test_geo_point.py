import pytest

from tests.builders import LONDON_POINT, MOSCOW_POINT, make_geo_point


def test_distance_km_to_moscow_to_london_is_great_circle_distance() -> None:
    """Москва → Лондон по большой окружности ≈ 2500 км."""
    assert MOSCOW_POINT.distance_km_to(LONDON_POINT) == pytest.approx(2500, abs=60)


def test_distance_km_to_one_degree_of_latitude_is_111_km() -> None:
    """1° широты по тому же меридиану ≈ 111 км (опорная проверка haversine)."""
    origin = make_geo_point(latitude=0.0, longitude=0.0)
    destination = make_geo_point(latitude=1.0, longitude=0.0)

    assert origin.distance_km_to(destination) == pytest.approx(111.2, abs=0.5)


def test_distance_km_to_same_coordinates_is_zero() -> None:
    """Одинаковые координаты — расстояние 0."""
    assert MOSCOW_POINT.distance_km_to(MOSCOW_POINT) == 0
