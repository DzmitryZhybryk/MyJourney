import uuid
from typing import Final

from sqlalchemy import ARRAY, REAL, CheckConstraint, Index, Integer, String, Uuid, column
from sqlalchemy.orm import Mapped, mapped_column

from app.geo.infra.models.base import GeoBaseDBModel
from app.geo.infra.models.expressions import name_search_key


class GeoPlace(GeoBaseDBModel):
    """
    Место газеттира: озеро, гора, хребет, национальный парк.

    ``latitude``/``longitude`` — опорная точка места (подпись, маркер), а не его форма.
    ``notability`` — известность объекта в мире, порядок в поиске; сейчас это число сайтов
    Wikimedia со статьёй о нём.

    Индексы:
        ix_geo_places_name_en_prefix, ix_geo_places_name_ru_prefix: под поиск места по началу имени
            на любом из языков, устроены как у городов: ``starts_with`` по ``name_search_key``,
            ``text_pattern_ops`` из-за языковой коллации базы. Самого поиска пока нет.

    Ограничения:
        ck_geo_places_country_codes_not_empty: у места хотя бы одна страна. Пустой массив проходит
            ``NOT NULL``, поэтому нужен check. Загрузчик такую строку отвергает сам, ограничение
            держит инвариант для любого другого пути записи.
        ``external_id``: unique — одна строка на объект поставщика, как у городов.
    """

    __tablename__ = "geo_places"

    COUNTRY_CODES_NOT_EMPTY_CHECK_NAME: Final[str] = "ck_geo_places_country_codes_not_empty"
    NAME_EN_PREFIX_INDEX_NAME: Final[str] = "ix_geo_places_name_en_prefix"
    NAME_RU_PREFIX_INDEX_NAME: Final[str] = "ix_geo_places_name_ru_prefix"
    __table_args__ = (
        CheckConstraint("cardinality(country_codes) >= 1", name=COUNTRY_CODES_NOT_EMPTY_CHECK_NAME),
        Index(
            NAME_EN_PREFIX_INDEX_NAME,
            name_search_key(column("name_en")).label("name_en_search_key"),
            postgresql_ops={"name_en_search_key": "text_pattern_ops"},
        ),
        Index(
            NAME_RU_PREFIX_INDEX_NAME,
            name_search_key(column("name_ru")).label("name_ru_search_key"),
            postgresql_ops={"name_ru_search_key": "text_pattern_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    external_id: Mapped[str] = mapped_column(String(255), unique=True)
    kind: Mapped[str] = mapped_column(String(30))
    name_en: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str | None] = mapped_column(String(200))
    country_codes: Mapped[list[str]] = mapped_column(ARRAY(String(2)))
    latitude: Mapped[float] = mapped_column(REAL)
    longitude: Mapped[float] = mapped_column(REAL)
    notability: Mapped[int] = mapped_column(Integer)
