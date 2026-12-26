import uuid
from typing import Final

from sqlalchemy import REAL, Index, SmallInteger, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.journeys.infra.models.base import JourneysBaseDBModel
from app.shared.fractional_index.models import SortKeyModel
from app.shared.infra.db.postgres.models import DateTimeMixin


class Journey(DateTimeMixin, SortKeyModel, JourneysBaseDBModel):
    """
    Поездка пользователя: откуда, куда, на чём и когда.

    Города — ссылки на справочник городов плюс страна и координаты, названий здесь нет. Внешних
    ключей ни на города, ни на владельца нет: это таблицы других доменов. Когда — только год.

    Индексы:
        ix_journeys_active_user_id_year_sort_key: две живые поездки одного года не встают на одно
            место в ручном порядке. Ключ считается между соседями под блокировкой этого года
            пользователя, индекс — страховка, если расчёт ошибётся. Предикат ``deleted_at IS NULL``
            обязателен: удалённая поездка хранит свой ключ, и новая в конце года может получить
            такой же. Колонки и направления повторяют ленту (``ORDER BY traveled_year DESC,
            sort_key`` одного пользователя), поэтому страница с курсором читается из индекса без
            сортировки; без ``DESC`` у года такой смешанный порядок дала бы только сортировка. Им же
            ищутся соседние ключи внутри года.
    """

    __tablename__ = "journeys"

    ACTIVE_USER_ID_YEAR_SORT_KEY_INDEX_NAME: Final[str] = "ix_journeys_active_user_id_year_sort_key"
    __table_args__ = (
        Index(
            ACTIVE_USER_ID_YEAR_SORT_KEY_INDEX_NAME,
            "user_id",
            text("traveled_year DESC"),
            "sort_key",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column()

    origin_city_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    origin_country_code: Mapped[str] = mapped_column(String(2))
    origin_latitude: Mapped[float] = mapped_column(REAL)
    origin_longitude: Mapped[float] = mapped_column(REAL)

    destination_city_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    destination_country_code: Mapped[str] = mapped_column(String(2))
    destination_latitude: Mapped[float] = mapped_column(REAL)
    destination_longitude: Mapped[float] = mapped_column(REAL)

    transport_type: Mapped[str] = mapped_column(String(20))
    distance_km: Mapped[int] = mapped_column(SmallInteger)
    traveled_year: Mapped[int] = mapped_column(SmallInteger)
