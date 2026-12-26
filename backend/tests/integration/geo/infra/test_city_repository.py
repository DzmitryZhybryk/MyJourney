from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.domain.enums import LanguageEnum
from app.geo.infra.repositories import CityRepository
from tests.builders import make_city_model


async def test_search_cities_by_name_matches_en_prefix_ordered_by_population(db_session: AsyncSession) -> None:
    """Префикс по ``name_en`` находит несколько городов, выдача — по убыванию населения."""
    db_session.add_all(
        [
            make_city_model(en="Mostar", population=100_000),
            make_city_model(en="Moscow", population=10_000_000),
            make_city_model(en="Berlin", population=3_500_000),
        ],
    )
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="Mos", limit=10)

    assert [city_entity.display_name(LanguageEnum.EN) for city_entity in cities] == ["Moscow", "Mostar"]


async def test_search_cities_by_name_matches_ru_prefix(db_session: AsyncSession) -> None:
    """Префикс кириллицей находит по ``name_ru``: ``lower()`` работает на UTF-8."""
    moscow_id = uuid4()
    db_session.add_all(
        [
            make_city_model(city_id=moscow_id, en="Moscow", ru="Москва"),
            make_city_model(en="Saint Petersburg", ru="Санкт-Петербург"),
        ],
    )
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="Мос", limit=10)

    assert [city_entity.city_id for city_entity in cities] == [moscow_id]


async def test_search_cities_by_name_prefix_does_not_match_substring(db_session: AsyncSession) -> None:
    """Совпадение ищется по началу имени: 'York' не находит 'New York'."""
    db_session.add(make_city_model(en="New York"))
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="York", limit=10)

    assert cities == ()


@pytest.mark.parametrize(
    ("literal_name", "decoy_name", "search_text"),
    [
        ("A%B", "AXB", "A%"),
        ("A_B", "AXB", "A_"),
        ("A/B", "AB", "A/B"),
    ],
    ids=["percent", "underscore", "escape-char"],
)
async def test_search_cities_by_name_metacharacters_match_literally(
    db_session: AsyncSession,
    literal_name: str,
    decoy_name: str,
    search_text: str,
) -> None:
    """``%``, ``_`` и ``/`` во вводе ищутся как обычные символы, а не как шаблон."""
    literal_id = uuid4()
    db_session.add_all([make_city_model(city_id=literal_id, en=literal_name), make_city_model(en=decoy_name)])
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text=search_text, limit=10)

    assert [city_entity.city_id for city_entity in cities] == [literal_id]


@pytest.mark.parametrize(
    ("name_en", "name_ru", "search_text"),
    [
        ("Oryol", "Орёл", "орел"),
        ("Korolyov", "Королёв", "КОРОЛЕВ"),
        ("Yelets", "Елец", "ёл"),
        ("São Paulo", "Сан-Паулу", "sao paulo"),
        ("Zurich", "Цюрих", "zür"),
    ],
    ids=["yo-in-name", "yo-in-name-upper-input", "yo-in-input", "accent-in-name", "accent-in-input"],
)
async def test_search_cities_by_name_ignores_diacritics_and_yo(
    db_session: AsyncSession,
    name_en: str,
    name_ru: str,
    search_text: str,
) -> None:
    """Диакритика и «ё» не мешают совпадению ни в имени, ни во вводе."""
    city_id = uuid4()
    db_session.add(make_city_model(city_id=city_id, en=name_en, ru=name_ru))
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text=search_text, limit=10)

    assert [city_entity.city_id for city_entity in cities] == [city_id]


async def test_search_cities_by_name_respects_limit(db_session: AsyncSession) -> None:
    """Лимит обрезает выдачу, оставляя самые населённые совпадения."""
    db_session.add_all(make_city_model(en=f"Mos{population}", population=population) for population in (300, 200, 100))
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="Mos", limit=2)

    assert [city_entity.population for city_entity in cities] == [300, 200]


async def test_search_cities_by_name_puts_cities_without_population_last(db_session: AsyncSession) -> None:
    """Город без населения идёт после городов с населением, а не первым (NULLS LAST)."""
    unknown_id, town_id = uuid4(), uuid4()
    db_session.add_all(
        [
            make_city_model(city_id=unknown_id, en="Mounknown", population=None),
            make_city_model(city_id=town_id, en="Mostown", population=100),
        ]
    )
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="Mo", limit=10)

    assert [city_entity.city_id for city_entity in cities] == [town_id, unknown_id]


async def test_search_cities_by_name_equal_population_orders_by_external_id(db_session: AsyncSession) -> None:
    """Одинаковое население → порядок по ``external_id``, а не по порядку строк в таблице."""
    cities_in_reverse = [make_city_model(city_id=UUID(int=number), en="Springfield") for number in (3, 2, 1)]
    db_session.add_all(cities_in_reverse)
    await db_session.commit()

    cities = await CityRepository(db_session).search_cities_by_name(search_text="Spring", limit=10)

    assert [city_entity.city_id for city_entity in cities] == [UUID(int=1), UUID(int=2), UUID(int=3)]


async def test_find_cities_by_ids_returns_only_existing(db_session: AsyncSession) -> None:
    """Города по id с именами; неизвестные id молча пропущены."""
    moscow_id = uuid4()
    db_session.add_all(
        [
            make_city_model(city_id=moscow_id, en="Moscow", ru="Москва"),
            make_city_model(en="Berlin", ru="Берлин", country_code="DE"),
        ]
    )
    await db_session.commit()

    cities = await CityRepository(db_session).find_cities_by_ids(frozenset({moscow_id, uuid4()}))

    [moscow] = cities
    assert moscow.city_id == moscow_id
    assert moscow.display_name(LanguageEnum.RU) == "Москва"
