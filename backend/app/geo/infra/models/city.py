import uuid
from typing import Final

from sqlalchemy import REAL, Index, Integer, String, Uuid, column
from sqlalchemy.orm import Mapped, mapped_column

from app.geo.infra.models.base import GeoBaseDBModel
from app.geo.infra.models.expressions import name_search_key


class GeoCity(GeoBaseDBModel):
    """
    Город газеттира.

    Индексы:
        ix_geo_cities_name_en_prefix, ix_geo_cities_name_ru_prefix: автокомплит города по началу
            имени на любом из языков — ``starts_with`` по ``name_search_key``. Ключ без диакритики и
            с «ё» как «е»: «орел» находит «Орёл», «sao» — «São Paulo». ``text_pattern_ops`` — потому
            что база в языковой коллации, и обычный btree префиксный поиск не берёт. Индекс на каждый
            язык: поиск — ``OR`` двух колонок, и Postgres объединяет оба индекса.

    Ограничения:
        ``external_id``: unique — одна строка на объект поставщика. ``id`` выводится из
            ``external_id``, и загрузка обновляет строки по ``id``; поменяйся правило вывода —
            повторная загрузка упадёт здесь, а не удвоит справочник. Уникальность же делает порядок
            поиска полным: при равном населении города идут по ``external_id``.
    """

    __tablename__ = "geo_cities"

    NAME_EN_PREFIX_INDEX_NAME: Final[str] = "ix_geo_cities_name_en_prefix"
    NAME_RU_PREFIX_INDEX_NAME: Final[str] = "ix_geo_cities_name_ru_prefix"
    __table_args__ = (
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
    name_en: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str | None] = mapped_column(String(200))
    country_code: Mapped[str] = mapped_column(String(2))
    latitude: Mapped[float] = mapped_column(REAL)
    longitude: Mapped[float] = mapped_column(REAL)
    population: Mapped[int | None] = mapped_column(Integer)
