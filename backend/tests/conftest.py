"""
Корневой conftest тест-suite.

Содержит две инфраструктурные вещи на весь suite:

1. **Bootstrap настроек** — цикл ``os.environ.setdefault`` ниже выполняется на
   импорте conftest, то есть **до** импорта любого ``app``-модуля. Почти любой
   импорт ``app`` тянет ``app.shared.settings.settings`` (синглтон строится на
   импорте, ``@cache`` + ``frozen``), которому нужны обязательные поля ``Settings``.
   Значения — мусорные заглушки, чтобы ``Settings()`` не падал на коллекции;
   unit-тесты читают конфиг из конструктора, а не из синглтона (см.
   ``.claude/rules/python/testing.md``). ``setdefault`` оставляет приоритет за
   реальным окружением/CI. Исключение — ключи JWT: ``Settings`` проверяет, что это
   пара P-256, поэтому пара генерируется здесь же. Билдер ``make_pem_key_pair``
   здесь не годится: ``tests.builders`` импортирует ``app`` раньше bootstrap.
2. **Авто-маркировка** — хук ``pytest_collection_modifyitems`` проставляет маркеры
   по пути файла (подробности — в его докстринге).
"""

import os
from collections.abc import Callable
from pathlib import Path
from typing import Final
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

_JWT_SIGNING_KEY: Final[ec.EllipticCurvePrivateKey] = ec.generate_private_key(ec.SECP256R1())
_TEST_ENV_DEFAULTS: Final[dict[str, str]] = {
    "POSTGRES_USER": "test",
    "POSTGRES_PASSWORD": "test",
    "POSTGRES_DB": "test",
    "HOST": "localhost",
    "PORT": "8000",
    "ENVIRONMENT": "local",
    "JWT_PRIVATE_KEY": _JWT_SIGNING_KEY.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode(),
    "JWT_PUBLIC_KEY": _JWT_SIGNING_KEY.public_key()
    .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    .decode(),
    "CHALLENGE_CODE_ENCRYPTION_KEY": "oh_PRYy2ap1CNNTxWoeJY-mNqAOYdnFYPEB7df0H63k=",
    "RESEND_API_KEY": "test-resend-key",
    "RESEND_FROM_EMAIL": "test@example.com",
    "CENTRIFUGO_HTTP_API_KEY": "test-centrifugo-key",
    "KAFKA_PASSWORD": "test-kafka-password",
    "MEDIA_S3_ENDPOINT_URL": "http://s3.localhost:9050",
    "MEDIA_S3_ACCESS_KEY_ID": "test-access-key",
    "MEDIA_S3_SECRET_ACCESS_KEY": "test-secret-key",
}

for _key, _value in _TEST_ENV_DEFAULTS.items():
    os.environ.setdefault(_key, _value)


# Импорты app/tests.fakes — строго ПОСЛЕ env-bootstrap: ``app`` на импорте строит
# синглтон ``settings``, которому нужны заполненные env-поля (E402 осознанно).
from app.auth.domain.value_objects import AuthConfigSnapshot  # noqa: E402
from app.auth.infra.access_token_signer import get_access_token_signer  # noqa: E402
from app.auth.infra.challenge_code_cipher import get_challenge_code_cipher  # noqa: E402
from app.shared.access import AccessTokenClaims  # noqa: E402
from app.shared.heartbeat import Heartbeat  # noqa: E402
from app.shared.infra.crypto.fernet import FernetSecretCipher  # noqa: E402
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher  # noqa: E402
from app.users.domain.value_objects import UsersConfigSnapshot  # noqa: E402
from tests.builders import (  # noqa: E402
    LONDON_POINT,
    MOSCOW_POINT,
    make_auth_config_entity,
    make_auth_config_snapshot,
    make_city_location,
    make_users_config_entity,
    make_users_config_snapshot,
)
from tests.fakes import (  # noqa: E402
    FakeAccountRepository,
    FakeAuthConfigRepository,
    FakeAuthOutboxBrowserMessageRepository,
    FakeAuthOutboxEventRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeBackofficeUnitOfWork,
    FakeBrowserChannelTransport,
    FakeChallengeRepository,
    FakeCitiesClient,
    FakeCityRepository,
    FakeGeoUnitOfWork,
    FakeJourneyRepository,
    FakeJourneyUnitOfWork,
    FakeMediaConfigRepository,
    FakeMediaUnitOfWork,
    FakeRefreshTokenRepository,
    FakeSaltedHasher,
    FakeTaskBus,
    FakeUserCredentialsRepository,
    FakeUserRepository,
    FakeUsersClient,
    FakeUsersConfigRepository,
    FakeUsersOutboxEventRepository,
    FakeUserUnitOfWork,
)

# Оси маркеров, выводимые из пути файла: tests/<level>/<domain>/...
# При добавлении нового уровня/домена обнови и эти кортежи, и список ``markers`` в
# pyproject.toml (``--strict-markers`` запрещает незарегистрированные маркеры).
_LEVEL_MARKERS: Final[tuple[str, ...]] = ("unit", "integration", "api")
_DOMAIN_MARKERS: Final[tuple[str, ...]] = (
    "auth",
    "users",
    "shared",
    "journeys",
    "geo",
    "health",
    "media",
    "backoffice",
    "composition",
    "entrypoints",
)

# Потолок времени на один тест по уровню. Integration считает только сам тест: подъём
# контейнера в session-фикстуре приходится на setup первого теста и в лимит не входит.
_LEVEL_TIMEOUTS: Final[dict[str, pytest.MarkDecorator]] = {
    "unit": pytest.mark.timeout(timeout=1),
    "api": pytest.mark.timeout(timeout=1),
    "integration": pytest.mark.timeout(timeout=30, func_only=True),
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """
    Автоматически проставляет тестам маркеры уровня и домена по пути файла.

    Каталог ``tests/<уровень>/<домен>/...`` уже кодирует две оси, по которым мы
    хотим запускать тесты выборочно: уровень (``unit``/``integration``/``api``) и
    домен (``auth``/``users``/``shared``). На этапе сбора хук смотрит ``nodeid``
    каждого теста и, если сегмент пути совпадает с известным маркером, навешивает
    его. Благодаря этому маркеры в самих тест-файлах ставить **не нужно** — и их
    нельзя забыть: разметка следует из расположения файла, а не из ручных
    декораторов (забытый ручной маркер молча выкинул бы тест из выборки).

    Маркеры pytest композируются булевой логикой, поэтому доступна выборка по любой
    комбинации осей:

    - ``pytest -m unit`` / ``make test-unit`` — все юнит-тесты (любой домен);
    - ``pytest -m users`` / ``make test-users`` — все тесты домена users (любой уровень);
    - ``uv run pytest -m "unit and users"`` — пересечение осей (отдельного make-таргета нет).

    Заодно по уровню ставит потолок времени на тест (``_LEVEL_TIMEOUTS``): тест, упёршийся в
    него, сначала разбирают; поднимают лимит понемногу и только по объективной причине.

    Args:
        items: Собранные pytest'ом тест-элементы; маркеры добавляются in-place.
    """
    known_markers = (*_LEVEL_MARKERS, *_DOMAIN_MARKERS)
    for item in items:
        path_segments = item.nodeid.split("/")
        for marker_name in known_markers:
            if marker_name in path_segments:
                item.add_marker(getattr(pytest.mark, marker_name))

        level = next((name for name in _LEVEL_MARKERS if name in path_segments), None)
        if level is not None:
            item.add_marker(_LEVEL_TIMEOUTS[level])


# Фикстуры, переиспользуемые между УРОВНЯМИ (unit + api). Каталоги нарезаны
# уровень→домен, поэтому единственный общий предок ``tests/unit/auth`` и
# ``tests/api/auth`` — этот корневой conftest; иначе фейки дублировались бы в обоих.
# Доменно-специфичную проводку сервисов (``auth_service`` и т.п.) держат per-domain conftest'ы.


@pytest.fixture
def fake_user_credentials_repository() -> FakeUserCredentialsRepository:
    return FakeUserCredentialsRepository()


@pytest.fixture
def fake_auth_session_repository() -> FakeAuthSessionRepository:
    return FakeAuthSessionRepository()


@pytest.fixture
def fake_refresh_token_repository() -> FakeRefreshTokenRepository:
    return FakeRefreshTokenRepository()


@pytest.fixture
def fake_challenge_repository() -> FakeChallengeRepository:
    return FakeChallengeRepository()


@pytest.fixture
def auth_config_snapshot() -> AuthConfigSnapshot:
    return make_auth_config_snapshot()


@pytest.fixture
def fake_auth_config_repository(auth_config_snapshot: AuthConfigSnapshot) -> FakeAuthConfigRepository:
    """Версия 1, записанная развёртыванием: без конфига не работает ни вход, ни отправка кода."""
    fake_auth_config_repository = FakeAuthConfigRepository()
    fake_auth_config_repository.versions[1] = make_auth_config_entity(snapshot=auth_config_snapshot)
    return fake_auth_config_repository


@pytest.fixture
def fake_auth_outbox_event_repository() -> FakeAuthOutboxEventRepository:
    return FakeAuthOutboxEventRepository()


@pytest.fixture
def fake_auth_outbox_browser_message_repository() -> FakeAuthOutboxBrowserMessageRepository:
    return FakeAuthOutboxBrowserMessageRepository()


@pytest.fixture
def fake_auth_uow(
    fake_user_credentials_repository: FakeUserCredentialsRepository,
    fake_auth_session_repository: FakeAuthSessionRepository,
    fake_refresh_token_repository: FakeRefreshTokenRepository,
    fake_challenge_repository: FakeChallengeRepository,
    fake_auth_config_repository: FakeAuthConfigRepository,
    fake_auth_outbox_event_repository: FakeAuthOutboxEventRepository,
    fake_auth_outbox_browser_message_repository: FakeAuthOutboxBrowserMessageRepository,
) -> FakeAuthUnitOfWork:
    # Репозитории — отдельные фикстуры тех же инстансов: тест сидит/ассертит их состояние
    # по конкретному типу (на uow они под port-типом, без .by_user_id/.challenges).
    return FakeAuthUnitOfWork(
        user_credentials_repository=fake_user_credentials_repository,
        auth_session_repository=fake_auth_session_repository,
        refresh_token_repository=fake_refresh_token_repository,
        challenge_repository=fake_challenge_repository,
        auth_config_repository=fake_auth_config_repository,
        outbox_event_repository=fake_auth_outbox_event_repository,
        outbox_browser_message_repository=fake_auth_outbox_browser_message_repository,
    )


@pytest.fixture
def fake_users_client() -> FakeUsersClient:
    return FakeUsersClient()


@pytest.fixture
def fake_user_repository() -> FakeUserRepository:
    return FakeUserRepository()


@pytest.fixture
def users_config_snapshot() -> UsersConfigSnapshot:
    return make_users_config_snapshot()


@pytest.fixture
def fake_users_config_repository(users_config_snapshot: UsersConfigSnapshot) -> FakeUsersConfigRepository:
    """Версия 1, записанная развёртыванием."""
    fake_users_config_repository = FakeUsersConfigRepository()
    fake_users_config_repository.versions[1] = make_users_config_entity(snapshot=users_config_snapshot)
    return fake_users_config_repository


@pytest.fixture
def fake_users_outbox_event_repository() -> FakeUsersOutboxEventRepository:
    return FakeUsersOutboxEventRepository()


@pytest.fixture
def fake_user_uow(
    fake_user_repository: FakeUserRepository,
    fake_users_config_repository: FakeUsersConfigRepository,
    fake_users_outbox_event_repository: FakeUsersOutboxEventRepository,
) -> FakeUserUnitOfWork:
    # Репозитории — отдельные фикстуры тех же инстансов: тест сидит/ассертит их состояние
    # по конкретному типу (на uow они под port-типом, без .by_user_id).
    return FakeUserUnitOfWork(
        user_repository=fake_user_repository,
        users_config_repository=fake_users_config_repository,
        outbox_event_repository=fake_users_outbox_event_repository,
    )


@pytest.fixture
def fake_salted_hasher() -> FakeSaltedHasher:
    return FakeSaltedHasher()


@pytest.fixture
def secret_cipher() -> FernetSecretCipher:
    # Ключ из settings, а не литерал: в api-тестах код шифрует сам тест, а расшифровывает приложение.
    return get_challenge_code_cipher()


@pytest.fixture
def fake_task_bus() -> FakeTaskBus:
    return FakeTaskBus()


@pytest.fixture
def fake_account_repository() -> FakeAccountRepository:
    return FakeAccountRepository()


@pytest.fixture
def fake_backoffice_uow(fake_account_repository: FakeAccountRepository) -> FakeBackofficeUnitOfWork:
    return FakeBackofficeUnitOfWork(fake_account_repository)


@pytest.fixture
def deterministic_hasher() -> Sha256DeterministicHasher:
    """Реальный sha256-hasher для сидинга ``token_hash`` (тот же, что у боевого token_issuer)."""
    return Sha256DeterministicHasher()


@pytest.fixture
def fake_city_repository() -> FakeCityRepository:
    return FakeCityRepository()


@pytest.fixture
def fake_geo_uow(fake_city_repository: FakeCityRepository) -> FakeGeoUnitOfWork:
    return FakeGeoUnitOfWork(fake_city_repository)


@pytest.fixture
def fake_media_config_repository() -> FakeMediaConfigRepository:
    return FakeMediaConfigRepository()


@pytest.fixture
def fake_media_uow(fake_media_config_repository: FakeMediaConfigRepository) -> FakeMediaUnitOfWork:
    return FakeMediaUnitOfWork(fake_media_config_repository)


@pytest.fixture
def fake_cities_client() -> FakeCitiesClient:
    """Справочник с Москвой и Лондоном — в порядке запроса поездки Москва → Лондон."""
    return FakeCitiesClient((make_city_location(MOSCOW_POINT), make_city_location(LONDON_POINT)))


@pytest.fixture
def fake_journey_repository() -> FakeJourneyRepository:
    return FakeJourneyRepository()


@pytest.fixture
def fake_journey_uow(fake_journey_repository: FakeJourneyRepository) -> FakeJourneyUnitOfWork:
    # Репозиторий — отдельная фикстура того же инстанса: тест сидит/ассертит его состояние
    # по конкретному типу (на uow он под port-типом, без .journeys).
    return FakeJourneyUnitOfWork(fake_journey_repository)


@pytest.fixture
def mint_access_token() -> Callable[..., str]:
    """
    Фабрика валидных access-токенов через реальный ``get_access_token_signer()``.

    Токен подписывается закрытым ключом из ``settings``, а приложение и Centrifugo проверяют его
    открытым ключом оттуда же, поэтому токен проходит настоящую проверку без override'а.
    """
    access_token_signer = get_access_token_signer()

    def _mint(
        *,
        user_id: UUID,
        role: str = "user",
        plan: str = "free",
        permissions: frozenset[str] = frozenset(),
        email_verified: bool = False,
    ) -> str:
        return access_token_signer.sign_access_token(
            AccessTokenClaims(
                user_id=user_id,
                role=role,
                plan=plan,
                permissions=permissions,
                email_verified=email_verified,
            ),
        )

    return _mint


@pytest.fixture
def fake_browser_channel_transport() -> FakeBrowserChannelTransport:
    return FakeBrowserChannelTransport()


@pytest.fixture
def heartbeat(tmp_path: Path) -> Heartbeat:
    """Просроченная отметка в ``tmp_path``: ``is_process_healthy(tmp_path)`` скажет, обновил ли её код."""
    return Heartbeat(name="test", directory=tmp_path)
