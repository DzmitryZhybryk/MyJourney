import math
from uuid import UUID


class GeoPoint:
    """
    Точка маршрута поездки — город из справочника geo.

    Название города здесь не хранится: фронт запрашивает его у geo на нужном языке.
    """

    def __init__(
        self,
        *,
        city_id: UUID,
        country_code: str,
        latitude: float,
        longitude: float,
    ) -> None:
        self._city_id = city_id
        self._country_code = country_code
        self._latitude = latitude
        self._longitude = longitude

    @property
    def city_id(self) -> UUID:
        return self._city_id

    @property
    def country_code(self) -> str:
        return self._country_code

    @property
    def latitude(self) -> float:
        return self._latitude

    @property
    def longitude(self) -> float:
        return self._longitude

    def distance_km_to(self, destination: GeoPoint) -> int:
        """
        Считает расстояние маршрута до точки назначения — так его хранит поездка.

        Расстояние — по большой окружности (haversine). Земля считается шаром со средним радиусом: для
        схематичной карты этого достаточно.

        Scenarios:
            - добавление поездки
            - правка поездки в ленте «Все путешествия»
            - расстояние нового маршрута при правке поездки

        Args:
            destination: Точка назначения

        Returns:
            Расстояние в километрах, округлённое до ближайшего целого
        """
        earth_radius_km = 6371.0
        start_phi = math.radians(self.latitude)
        end_phi = math.radians(destination.latitude)
        delta_phi = math.radians(destination.latitude - self.latitude)
        delta_lambda = math.radians(destination.longitude - self.longitude)
        a = math.sin(delta_phi / 2) ** 2 + math.cos(start_phi) * math.cos(end_phi) * math.sin(delta_lambda / 2) ** 2
        return round(2 * earth_radius_km * math.asin(math.sqrt(a)))
