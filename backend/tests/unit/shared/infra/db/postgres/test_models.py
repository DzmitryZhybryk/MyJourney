import uuid

import pytest
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.infra.models.base import AuthBaseDBModel
from app.shared.infra.db.postgres.models import BaseDBModel


def test_base_db_model_subclass_without_domain_base_raises_type_error() -> None:
    """Модель домена на корневой базе вместо базовой модели домена → ``TypeError`` уже при объявлении."""
    with pytest.raises(TypeError, match="схема None, домен 'geo'"):

        class ForgottenBase(BaseDBModel):
            __module__ = "app.geo.infra.models.forgotten"
            __tablename__ = "forgotten"

            id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


def test_base_db_model_subclass_on_other_domain_base_raises_type_error() -> None:
    """Модель на базовой модели чужого домена → ``TypeError`` уже при объявлении."""
    with pytest.raises(TypeError, match="схема 'auth', домен 'journeys'"):

        class ForeignBase(AuthBaseDBModel):
            __module__ = "app.journeys.infra.models.foreign_base"
            __tablename__ = "foreign_base"

            id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
