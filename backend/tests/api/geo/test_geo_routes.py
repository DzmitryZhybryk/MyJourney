from collections.abc import Callable
from typing import Final
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from tests.builders import make_city
from tests.fakes import FakeCityRepository

_SEARCH_PATH: Final[str] = "/v1/geo/cities/search/"
_RESOLVE_PATH: Final[str] = "/v1/geo/cities/resolve/"


async def test_search_cities_returns_200_camelcase_candidates(
    client: AsyncClient,
    fake_city_repository: FakeCityRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """200: имена резолвятся под язык, ответ camelCase (``cityId``/``countryCode``), порядок по населению."""
    moscow = make_city(en="Moscow", ru="Москва", country_code="RU", population=10_000_000)
    mostar = make_city(en="Mostar", ru=None, country_code="BA", population=100_000)
    fake_city_repository.cities.extend([mostar, moscow])

    response = await client.get(
        _SEARCH_PATH,
        params={"searchText": "Mos", "language": "ru", "limit": 10},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["name"] for item in items] == ["Москва", "Mostar"]
    first = items[0]
    assert UUID(first["cityId"]) == moscow.city_id
    assert first["countryCode"] == "RU"
    assert "city_id" not in first
    assert "country_code" not in first


async def test_search_cities_query_with_surrounding_spaces_returns_200_trimmed(
    client: AsyncClient,
    fake_city_repository: FakeCityRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """200: пробелы по краям ``searchText`` срезаются, префикс «Mos» находит Moscow."""
    fake_city_repository.cities.append(make_city(en="Moscow", ru="Москва", country_code="RU"))

    response = await client.get(
        _SEARCH_PATH,
        params={"searchText": "  Mos  ", "language": "en"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["items"]] == ["Moscow"]


async def test_search_cities_limit_returns_200_with_at_most_that_many(
    client: AsyncClient,
    fake_city_repository: FakeCityRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """200: ``limit`` из query режет выдачу — остаётся самый населённый город."""
    fake_city_repository.cities.extend(
        [make_city(en="Mostar", population=100_000), make_city(en="Moscow", population=10_000_000)]
    )

    response = await client.get(
        _SEARCH_PATH,
        params={"searchText": "Mos", "language": "en", "limit": 1},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["items"]] == ["Moscow"]


async def test_search_cities_missing_language_returns_422(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """422: обязательный query-параметр ``language`` отсутствует → ``validation_error``."""
    response = await client.get(
        _SEARCH_PATH,
        params={"searchText": "Mos"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


@pytest.mark.parametrize("search_text", ["M", "  M  ", "   "])
async def test_search_cities_too_short_query_returns_422(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
    search_text: str,
) -> None:
    """422: поиск короче двух символов (в т.ч. после обрезки пробелов) отклоняется."""
    response = await client.get(
        _SEARCH_PATH,
        params={"searchText": search_text, "language": "en"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 422


async def test_get_city_names_returns_200_names_and_omits_unknown(
    client: AsyncClient,
    fake_city_repository: FakeCityRepository,
    mint_access_token: Callable[..., str],
) -> None:
    """200: названия на языке запроса в camelCase, неизвестный id в ответ не попадает."""
    moscow = make_city(en="Moscow", ru="Москва")
    fake_city_repository.cities.append(moscow)

    response = await client.post(
        _RESOLVE_PATH,
        json={"cityIds": [str(moscow.city_id), str(uuid4())], "language": "ru"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 200
    assert response.json() == {"items": [{"cityId": str(moscow.city_id), "name": "Москва"}]}


async def test_get_city_names_empty_list_returns_422(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """422: пустой список id — нечего спрашивать."""
    response = await client.post(
        _RESOLVE_PATH,
        json={"cityIds": [], "language": "en"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 422


async def test_get_city_names_more_than_1000_ids_returns_422(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """422: больше 1000 id за запрос — фронт обязан резать список на части."""
    response = await client.post(
        _RESOLVE_PATH,
        json={"cityIds": [str(uuid4()) for _ in range(1001)], "language": "en"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 422


async def test_get_city_names_exactly_1000_ids_returns_200(
    client: AsyncClient,
    mint_access_token: Callable[..., str],
) -> None:
    """200: ровно 1000 id — это ещё в пределах лимита, по которому фронт режет список."""
    response = await client.post(
        _RESOLVE_PATH,
        json={"cityIds": [str(uuid4()) for _ in range(1000)], "language": "en"},
        headers={"Authorization": f"Bearer {mint_access_token(user_id=uuid4())}"},
    )

    assert response.status_code == 200
