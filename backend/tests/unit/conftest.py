"""
Фикстуры unit-уровня, нужные больше чем одному домену.

``jwt_service`` собран с литеральным секретом в обход ``settings``; api-уровень его переиспользовать не
может — приложение декодирует токен секретом из ``settings``.
"""

import importlib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Final

import pytest

from app.geo.application.services.city import CityService
from app.shared.infra.jwt.service import JWTService
from app.users.application.services.user import UserService
from app.users.infra.event_publisher import UserEventPublisher
from tests.fakes import FakeEventPublisher, FakeGeoUnitOfWork, FakeUserUnitOfWork

# tests/unit/<этот файл> → backend/
_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[2]
_JWT_SECRET: Final[str] = "unit-test-secret-at-least-32-bytes-long"
_JWT_ALGORITHM: Final[str] = "HS256"
_ACCESS_TOKEN_EXPIRE_MINUTES: Final[int] = 15


@pytest.fixture
def jwt_secret() -> str:
    return _JWT_SECRET


@pytest.fixture
def jwt_algorithm() -> str:
    return _JWT_ALGORITHM


@pytest.fixture
def jwt_service() -> JWTService:
    return JWTService(
        secret=_JWT_SECRET,
        algorithm=_JWT_ALGORITHM,
        access_token_expire_minutes=_ACCESS_TOKEN_EXPIRE_MINUTES,
    )


@pytest.fixture
def user_service(fake_user_uow: FakeUserUnitOfWork, fake_event_publisher: FakeEventPublisher) -> UserService:
    return UserService(uow=fake_user_uow, event_publisher=UserEventPublisher(fake_event_publisher))


@pytest.fixture
def city_service(fake_geo_uow: FakeGeoUnitOfWork) -> CityService:
    return CityService(uow=fake_geo_uow)


@pytest.fixture(scope="session")
def module_name_of() -> Callable[[Path], str]:
    """
    Имя модуля по пути его файла в ``backend/``: ``app/geo/domain/city.py`` → ``app.geo.domain.city``,
    ``app/geo/__init__.py`` → ``app.geo``.
    """

    def _module_name(path: Path) -> str:
        parts = path.resolve().relative_to(_BACKEND_DIR).with_suffix("").parts
        return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)

    return _module_name


@pytest.fixture(scope="session")
def import_app_modules(module_name_of: Callable[[Path], str]) -> Callable[[str], tuple[ModuleType, ...]]:
    """Импортирует модули ``app/`` по glob-шаблону от корня пакета: ``*/application/services/*.py``."""

    def _import_modules(pattern: str) -> tuple[ModuleType, ...]:
        return tuple(
            importlib.import_module(module_name_of(path)) for path in sorted((_BACKEND_DIR / "app").glob(pattern))
        )

    return _import_modules
