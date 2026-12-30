"""
Фикстуры unit-уровня, нужные больше чем одному домену.

``access_token_verifier`` собран на паре ключей ``jwt_key_pair`` в обход ``settings``; api-уровень его
переиспользовать не может — приложение проверяет токен ключом из ``settings``.
"""

import importlib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Final

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.geo.application.services.city import CityService
from app.shared.contracts import PublishedIntegrationEvent
from app.shared.infra.jwt.verifier import JWTAccessTokenVerifier
from app.users.application.services.user import UserService
from tests.builders import ACCESS_TOKEN_AUDIENCE, ACCESS_TOKEN_ISSUER, make_pem_key_pair
from tests.fakes import FakeGeoUnitOfWork, FakeUserUnitOfWork

# tests/unit/<этот файл> → backend/
_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[2]


@pytest.fixture
def jwt_key_pair() -> tuple[str, str]:
    """Закрытый и открытый ключ ES256 в PEM — пара, которой подписывают и проверяют токены теста."""
    return make_pem_key_pair(ec.generate_private_key(ec.SECP256R1()))


@pytest.fixture
def access_token_verifier(jwt_key_pair: tuple[str, str]) -> JWTAccessTokenVerifier:
    _, public_key_pem = jwt_key_pair
    return JWTAccessTokenVerifier(
        public_key=public_key_pem,
        algorithm="ES256",
        issuer=ACCESS_TOKEN_ISSUER,
        audience=ACCESS_TOKEN_AUDIENCE,
    )


@pytest.fixture
def user_service(fake_user_uow: FakeUserUnitOfWork) -> UserService:
    return UserService(fake_user_uow)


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


@pytest.fixture(scope="session")
def published_event_classes(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> tuple[type[PublishedIntegrationEvent], ...]:
    """События, которые публикуют домены: классы из всех ``contracts/published_events.py``."""
    return tuple(
        cls
        for module in import_app_modules("*/contracts/published_events.py")
        for cls in vars(module).values()
        if isinstance(cls, type) and issubclass(cls, PublishedIntegrationEvent) and cls.__module__ == module.__name__
    )
