import datetime as dt
import hashlib
from collections.abc import Callable
from typing import Final
from uuid import UUID, uuid4

import httpx
import psycopg
from aiokafka import ConsumerRecord
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from procrastinate import App, JobContext
from procrastinate.jobs import Job
from procrastinate.testing import InMemoryConnector
from sqlalchemy.exc import OperationalError

from app.auth.application.schemas.metadata import ClientMetadata
from app.auth.domain.entities import (
    AuthConfigEntity,
    AuthSessionEntity,
    ChallengeEntity,
    RefreshTokenEntity,
    UserCredentialsEntity,
)
from app.auth.domain.enums import ChallengeTypeEnum, UserPlanEnum, UserRoleEnum
from app.auth.domain.value_objects import (
    AuthConfigSnapshot,
    EmailVerificationRules,
    OutboxEventRules,
    Password,
    RefreshTokenRules,
)
from app.backoffice.application.ports.account_repository import AccountAuthPart, AccountFilters, AccountProfilePart
from app.geo.domain.entities import CityEntity
from app.geo.domain.value_objects import LocalizedNames
from app.geo.infra.datasets.manifest import DatasetFormatEnum, DatasetSpec
from app.geo.infra.models import GeoCity
from app.journeys.application.ports.cities_client import CityLocation
from app.journeys.domain.entities import JourneyEntity
from app.journeys.domain.enums import TransportTypeEnum
from app.journeys.domain.value_objects import GeoPoint
from app.media.domain.entities import MediaConfigEntity
from app.media.domain.enums import ImageFormatEnum, VideoFormatEnum
from app.media.domain.value_objects import ImageKindRules, MediaConfigSnapshot, VideoKindRules
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.infra.procrastinate.component import WORKER_REGISTRY_KEY
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel
from app.shared.outbox.events.models import BaseOutboxEventModel
from app.shared.types import DictStrAny
from app.users.domain.entities import UserEntity, UsersConfigEntity
from app.users.domain.value_objects import OutboxEventRules as UsersOutboxEventRules
from app.users.domain.value_objects import UsersConfigSnapshot

# Опорные координаты для детерминированных journeys/geo тестов (Москва→Лондон ≈ 2500 км).
_MOSCOW_LAT: Final[float] = 55.75
_MOSCOW_LNG: Final[float] = 37.62
_LONDON_LAT: Final[float] = 51.5
_LONDON_LNG: Final[float] = -0.12
MOSCOW_CITY_ID: Final[UUID] = UUID("00000000-0000-0000-0000-000000000001")
LONDON_CITY_ID: Final[UUID] = UUID("00000000-0000-0000-0000-000000000002")
ADMIN_ID: Final[UUID] = UUID("00000000-0000-0000-0000-0000000000ad")
TARGET_ACCOUNT_ID: Final[UUID] = UUID("00000000-0000-0000-0000-0000000000ff")
CLIENT_METADATA: Final[ClientMetadata] = ClientMetadata(ip_address="1.2.3.4", user_agent="UA")
MOSCOW_POINT: Final[GeoPoint] = GeoPoint(
    city_id=MOSCOW_CITY_ID, country_code="RU", latitude=_MOSCOW_LAT, longitude=_MOSCOW_LNG
)
LONDON_POINT: Final[GeoPoint] = GeoPoint(
    city_id=LONDON_CITY_ID, country_code="GB", latitude=_LONDON_LAT, longitude=_LONDON_LNG
)
CITY_CSV_HEADER: Final[str] = "external_id,name_en,name_ru,country_code,latitude,longitude,population"
PLACE_CSV_HEADER: Final[str] = "external_id,kind,name_en,name_ru,country_codes,latitude,longitude,notability"
THRESHOLD_MARGIN: Final[dt.timedelta] = dt.timedelta(hours=1)
DELETED_AT: Final[dt.datetime] = dt.datetime(2026, 1, 3, tzinfo=dt.UTC)
REUSE_WINDOW_SECONDS: Final[int] = 30
ACCESS_TOKEN_ISSUER: Final[str] = "test-issuer"
ACCESS_TOKEN_AUDIENCE: Final[str] = "test-audience"
KAFKA_GROUP: Final[str] = "test-group"
KAFKA_TOPIC: Final[str] = "test.something_changed"
KAFKA_DEAD_LETTERS: Final[str] = f"{KAFKA_GROUP}.dlq"

type InstallTransport = Callable[[Callable[[httpx.Request], httpx.Response]], None]


def make_password(hash: str = "argon2-hash") -> Password:
    return Password(hash)


def make_user_entity(
    *,
    user_id: UUID | None = None,
    display_name: str = "user",
    terms_accepted_at: dt.datetime | None = None,
    marketing_emails_consent: bool = False,
    version: int = 1,
    created_at: dt.datetime | None = None,
    updated_at: dt.datetime | None = None,
    deleted_at: dt.datetime | None = None,
) -> UserEntity:
    return UserEntity(
        user_id=user_id or uuid4(),
        display_name=display_name,
        terms_accepted_at=terms_accepted_at or dt.datetime.now(tz=dt.UTC),
        marketing_emails_consent=marketing_emails_consent,
        version=version,
        created_at=created_at,
        updated_at=updated_at,
        deleted_at=deleted_at,
    )


def make_auth_session(
    *,
    session_id: UUID | None = None,
    user_id: UUID | None = None,
    created_at: dt.datetime | None = None,
    expires_at: dt.datetime | None = None,
    revoked_at: dt.datetime | None = None,
) -> AuthSessionEntity:
    now = dt.datetime.now(tz=dt.UTC)
    return AuthSessionEntity(
        session_id=session_id or uuid4(),
        user_id=user_id or uuid4(),
        created_at=created_at or now,
        expires_at=expires_at or (now + dt.timedelta(days=30)),
        revoked_at=revoked_at,
    )


def make_refresh_token(
    *,
    token_id: UUID | None = None,
    session_id: UUID | None = None,
    token_hash: str = "token-hash",
    created_at: dt.datetime | None = None,
    expires_at: dt.datetime | None = None,
    used_at: dt.datetime | None = None,
    used_user_agent: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> RefreshTokenEntity:
    now = dt.datetime.now(tz=dt.UTC)
    return RefreshTokenEntity(
        token_id=token_id or uuid4(),
        session_id=session_id or uuid4(),
        token_hash=token_hash,
        created_at=created_at or now,
        expires_at=expires_at or (now + dt.timedelta(days=30)),
        used_at=used_at,
        used_user_agent=used_user_agent,
        ip_address=ip_address,
        user_agent=user_agent,
    )


def make_user_credentials(
    *,
    user_id: UUID | None = None,
    email: str = "user@example.com",
    username: str = "user",
    password: Password | None = None,
    role: UserRoleEnum = UserRoleEnum.USER,
    plan: UserPlanEnum = UserPlanEnum.FREE,
    email_verified_at: dt.datetime | None = None,
    version: int = 1,
    created_at: dt.datetime | None = None,
    updated_at: dt.datetime | None = None,
    deleted_at: dt.datetime | None = None,
) -> UserCredentialsEntity:
    return UserCredentialsEntity(
        user_id=user_id or uuid4(),
        email=email,
        username=username,
        password=password or make_password(),
        role=role,
        plan=plan,
        email_verified_at=email_verified_at,
        version=version,
        created_at=created_at,
        updated_at=updated_at,
        deleted_at=deleted_at,
    )


def make_challenge(
    *,
    challenge_id: UUID | None = None,
    user_id: UUID | None = None,
    challenge_type: ChallengeTypeEnum = ChallengeTypeEnum.EMAIL_VERIFICATION,
    code_ciphertext: str = "code-ciphertext",
    expires_at: dt.datetime | None = None,
    last_sent_at: dt.datetime | None = None,
    attempts: int = 0,
    used_at: dt.datetime | None = None,
    created_at: dt.datetime | None = None,
    updated_at: dt.datetime | None = None,
) -> ChallengeEntity:
    return ChallengeEntity(
        challenge_id=challenge_id or uuid4(),
        user_id=user_id or uuid4(),
        challenge_type=challenge_type,
        code_ciphertext=code_ciphertext,
        expires_at=expires_at or (dt.datetime.now(tz=dt.UTC) + dt.timedelta(minutes=15)),
        last_sent_at=last_sent_at or dt.datetime.now(tz=dt.UTC),
        attempts=attempts,
        used_at=used_at,
        created_at=created_at,
        updated_at=updated_at,
    )


def make_geo_point(
    *,
    city_id: UUID = MOSCOW_CITY_ID,
    country_code: str = "RU",
    latitude: float = _MOSCOW_LAT,
    longitude: float = _MOSCOW_LNG,
) -> GeoPoint:
    return GeoPoint(city_id=city_id, country_code=country_code, latitude=latitude, longitude=longitude)


def make_city_location(point: GeoPoint = MOSCOW_POINT) -> CityLocation:
    return CityLocation(
        city_id=point.city_id,
        country_code=point.country_code,
        latitude=point.latitude,
        longitude=point.longitude,
    )


def make_journey(
    *,
    journey_id: UUID | None = None,
    user_id: UUID | None = None,
    origin: GeoPoint | None = None,
    destination: GeoPoint | None = None,
    transport_type: TransportTypeEnum = TransportTypeEnum.AIR,
    distance_km: int = 2500,
    traveled_year: int = 2020,
    sort_key: str | None = None,
    created_at: dt.datetime | None = None,
    updated_at: dt.datetime | None = None,
    deleted_at: dt.datetime | None = None,
) -> JourneyEntity:
    return JourneyEntity(
        journey_id=journey_id or uuid4(),
        user_id=user_id or uuid4(),
        origin=origin or MOSCOW_POINT,
        destination=destination or LONDON_POINT,
        transport_type=transport_type,
        distance_km=distance_km,
        traveled_year=traveled_year,
        sort_key=sort_key if sort_key is not None else f"{uuid4().hex}1",
        created_at=created_at,
        updated_at=updated_at,
        deleted_at=deleted_at,
    )


def make_city(
    *,
    city_id: UUID | None = None,
    en: str = "Moscow",
    ru: str | None = "Москва",
    country_code: str = "RU",
    latitude: float = _MOSCOW_LAT,
    longitude: float = _MOSCOW_LNG,
    population: int | None = 10_000_000,
) -> CityEntity:
    return CityEntity(
        city_id=city_id or uuid4(),
        names=LocalizedNames(en=en, ru=ru),
        country_code=country_code,
        latitude=latitude,
        longitude=longitude,
        population=population,
    )


def make_city_model(
    *,
    city_id: UUID | None = None,
    en: str = "Moscow",
    ru: str | None = None,
    country_code: str = "RU",
    population: int | None = 10_000_000,
) -> GeoCity:
    """Строка справочника городов: пишет его загрузчик датасетов, репозиторий только читает."""
    city_id = city_id or uuid4()
    return GeoCity(
        id=city_id,
        external_id=f"Test:{city_id}",
        name_en=en,
        name_ru=ru,
        country_code=country_code,
        latitude=_MOSCOW_LAT,
        longitude=_MOSCOW_LNG,
        population=population,
    )


def make_dataset_spec(
    *,
    content: bytes,
    name: str = "test-cities",
    format: DatasetFormatEnum = DatasetFormatEnum.CITIES,
    version: str = "2026-01-01",
    url: str = "https://example.test/test-cities.csv.gz",
) -> DatasetSpec:
    """Датасет манифеста, чей sha256 совпадает с ``content`` — байтами «скачиваемого» файла."""
    return DatasetSpec(
        name=name,
        format=format,
        version=version,
        url=url,
        sha256=hashlib.sha256(content).hexdigest(),
    )


def make_outbox_event[ModelT: BaseOutboxEventModel](
    *,
    model: type[ModelT],
    event_key: str = "key",
    sent_at: dt.datetime | None = None,
) -> ModelT:
    return model(
        event_name=KAFKA_TOPIC,
        event_key=event_key,
        payload={"city": "Минск"},
        created_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        sent_at=sent_at,
    )


def make_outbox_browser_message[ModelT: BaseOutboxBrowserMessageModel](
    *,
    model: type[ModelT],
    channel: str,
    expires_at: dt.datetime | None = None,
) -> ModelT:
    return model(channel=channel, data={"type": "test.something_changed"}, expires_at=expires_at)


def make_consumer_record(
    *,
    value: bytes | None,
    key: bytes | None = b"key",
    topic: str = KAFKA_TOPIC,
    partition: int = 0,
    offset: int = 0,
) -> ConsumerRecord[bytes, bytes]:
    return ConsumerRecord(
        topic=topic,
        partition=partition,
        offset=offset,
        timestamp=0,
        timestamp_type=0,
        key=key,
        value=value,
        checksum=None,
        serialized_key_size=len(key or b""),
        serialized_value_size=len(value or b""),
        headers=(),
    )


def make_database_unavailable_error() -> OperationalError:
    """Сбой, с которым SQLAlchemy сообщает, что подключиться к базе не вышло."""
    return OperationalError(statement=None, params=None, orig=psycopg.OperationalError("connection failed"))


def make_job(
    *,
    job_id: int | None = None,
    task_name: str = "some_task",
    lock: str | None = None,
    task_kwargs: DictStrAny | None = None,
) -> Job:
    return Job(
        id=job_id,
        queue="default",
        lock=lock,
        queueing_lock=None,
        task_name=task_name,
        task_kwargs=task_kwargs or {},
    )


def make_job_context(*, registry: ComponentRegistry, job: Job | None = None) -> JobContext:
    """Контекст задачи, каким его собирает воркер: реестр компонентов лежит в ``additional_context``."""
    return JobContext(
        app=App(connector=InMemoryConnector()),
        job=job or make_job(),
        start_timestamp=0.0,
        abort_reason=lambda: None,
        additional_context={WORKER_REGISTRY_KEY: registry},
    )


def make_auth_config_snapshot(
    *,
    ttl_minutes: int = 15,
    max_attempts: int = 5,
    resend_cooldown_seconds: int = 60,
    code_retention_days: int = 3,
    session_ttl_days: int = 30,
    session_retention_days: int = 7,
    reuse_window_seconds: int = 0,
    event_retention_days: int = 10,
) -> AuthConfigSnapshot:
    """
    Валидный конфиг auth; все значения по умолчанию разные — сервис, прочитавший не то поле, виден.

    Окно прощения повтора по умолчанию выключено: тест на окно задаёт его сам.
    """
    return AuthConfigSnapshot(
        email_verification=EmailVerificationRules(
            ttl_minutes=ttl_minutes,
            max_attempts=max_attempts,
            resend_cooldown_seconds=resend_cooldown_seconds,
            retention_days=code_retention_days,
        ),
        refresh_token=RefreshTokenRules(
            ttl_days=session_ttl_days,
            retention_days=session_retention_days,
            reuse_window_seconds=reuse_window_seconds,
        ),
        outbox_event=OutboxEventRules(retention_days=event_retention_days),
    )


def make_auth_config_entity(
    *,
    version: int = 1,
    snapshot: AuthConfigSnapshot | None = None,
    created_at: dt.datetime | None = None,
    created_by: UUID | None = None,
) -> AuthConfigEntity:
    """Версия конфига auth; по умолчанию — первая, записанная развёртыванием."""
    return AuthConfigEntity(
        version=version,
        snapshot=snapshot or make_auth_config_snapshot(),
        created_at=created_at or dt.datetime.now(tz=dt.UTC),
        created_by=created_by,
    )


def make_users_config_snapshot(*, event_retention_days: int = 10) -> UsersConfigSnapshot:
    return UsersConfigSnapshot(outbox_event=UsersOutboxEventRules(retention_days=event_retention_days))


def make_users_config_entity(
    *,
    version: int = 1,
    snapshot: UsersConfigSnapshot | None = None,
    created_at: dt.datetime | None = None,
    created_by: UUID | None = None,
) -> UsersConfigEntity:
    """Версия конфига users; по умолчанию — первая, записанная развёртыванием."""
    return UsersConfigEntity(
        version=version,
        snapshot=snapshot or make_users_config_snapshot(),
        created_at=created_at or dt.datetime.now(tz=dt.UTC),
        created_by=created_by,
    )


def make_media_config_snapshot(
    *,
    avatar_max_size_bytes: int = 31_457_280,
    avatar_min_side: int = 512,
) -> MediaConfigSnapshot:
    """Валидный конфиг media: все форматы разрешены; аватар переопределяется для проверки изменений."""
    image_formats = frozenset(ImageFormatEnum)
    return MediaConfigSnapshot(
        avatar=ImageKindRules(max_size_bytes=avatar_max_size_bytes, formats=image_formats, min_side=avatar_min_side),
        journey_photo=ImageKindRules(max_size_bytes=31_457_280, formats=image_formats, min_side=1280),
        journey_video=VideoKindRules(max_size_bytes=209_715_200, formats=frozenset(VideoFormatEnum)),
    )


def make_media_config_entity(
    *,
    version: int = 1,
    snapshot: MediaConfigSnapshot | None = None,
    created_at: dt.datetime | None = None,
    created_by: UUID | None = None,
) -> MediaConfigEntity:
    """Версия конфига media; по умолчанию — первая, записанная развёртыванием."""
    return MediaConfigEntity(
        version=version,
        snapshot=snapshot or make_media_config_snapshot(),
        created_at=created_at or dt.datetime.now(tz=dt.UTC),
        created_by=created_by,
    )


def make_account_auth_part(
    *,
    email: str = "user@example.com",
    username: str = "user",
    role: str = "user",
    plan: str = "free",
    email_verified_at: dt.datetime | None = None,
    registered_at: dt.datetime = dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
    deleted_at: dt.datetime | None = None,
    version: int = 1,
) -> AccountAuthPart:
    return AccountAuthPart(
        email=email,
        username=username,
        role=role,
        plan=plan,
        email_verified_at=email_verified_at,
        registered_at=registered_at,
        deleted_at=deleted_at,
        version=version,
    )


def make_account_profile_part(
    *,
    display_name: str = "user",
    marketing_emails_consent: bool = False,
    terms_accepted_at: dt.datetime = dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
    version: int = 1,
) -> AccountProfilePart:
    return AccountProfilePart(
        display_name=display_name,
        marketing_emails_consent=marketing_emails_consent,
        terms_accepted_at=terms_accepted_at,
        version=version,
    )


def make_pem_key_pair(private_key: ec.EllipticCurvePrivateKey | ed25519.Ed25519PrivateKey) -> tuple[str, str]:
    """Закрытый (PKCS8, без пароля) и открытый ключ в PEM — в том виде, в каком их пишет ``make jwt-keys``."""
    private_key_pem = private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()
    public_key_pem = private_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    return private_key_pem, public_key_pem


def make_account_filters(
    *,
    email_contains: str | None = None,
    display_name_contains: str | None = None,
    role: str | None = None,
    marketing_emails_consent: bool | None = None,
    include_deleted: bool = False,
) -> AccountFilters:
    """Фильтр списка аккаунтов; без аргументов — все неудалённые."""
    return AccountFilters(
        email_contains=email_contains,
        display_name_contains=display_name_contains,
        role=role,
        marketing_emails_consent=marketing_emails_consent,
        include_deleted=include_deleted,
    )
