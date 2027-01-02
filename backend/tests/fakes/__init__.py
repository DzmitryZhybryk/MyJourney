"""
Переиспользуемые in-memory фейки, модуль на владельца порта: домен (``auth``, ``backoffice``, ``geo``,
``journeys``, ``media``, ``users``) или shared-вертикаль (``centrifugo``, ``crypto``, ``db``, ``di``, ``email``,
``kafka``, ``procrastinate``). ``session`` — деталь самих фейков: сессия с откатом, общая для UoW, шины и outbox.
"""

from tests.fakes.auth import (
    FakeAuthConfigRepository,
    FakeAuthOutboxBrowserMessageRepository,
    FakeAuthOutboxEventRepository,
    FakeAuthSessionRepository,
    FakeAuthUnitOfWork,
    FakeChallengeRepository,
    FakeEmailVerificationService,
    FakeRefreshTokenRepository,
    FakeUserCredentialsRepository,
    FakeUsersClient,
)
from tests.fakes.backoffice import AccountsPageQuery, FakeAccountRepository, FakeBackofficeUnitOfWork
from tests.fakes.centrifugo import FakeBrowserChannelTransport
from tests.fakes.crypto import FakeSaltedHasher
from tests.fakes.db import FakeFailingSessionMaker
from tests.fakes.di import FakeComponent
from tests.fakes.email import FakeEmailTransport
from tests.fakes.geo import FakeCityRepository, FakeGeoUnitOfWork
from tests.fakes.journeys import FakeCitiesClient, FakeJourneyRepository, FakeJourneyUnitOfWork, MovementConnectionQuery
from tests.fakes.kafka import FakeKafkaAdminClient, FakeKafkaBroker, FakeKafkaConsumer, FakeKafkaProducer
from tests.fakes.media import FakeMediaConfigRepository, FakeMediaUnitOfWork, FakeS3ResponseStream
from tests.fakes.procrastinate import DeferredTask, FakeSessionBoundTaskBus, FakeTaskBus
from tests.fakes.users import (
    FakeUserRepository,
    FakeUsersConfigRepository,
    FakeUsersOutboxEventRepository,
    FakeUserUnitOfWork,
)

__all__ = [
    "AccountsPageQuery",
    "DeferredTask",
    "FakeAccountRepository",
    "FakeAuthConfigRepository",
    "FakeAuthOutboxBrowserMessageRepository",
    "FakeAuthOutboxEventRepository",
    "FakeAuthSessionRepository",
    "FakeAuthUnitOfWork",
    "FakeBackofficeUnitOfWork",
    "FakeBrowserChannelTransport",
    "FakeChallengeRepository",
    "FakeCitiesClient",
    "FakeCityRepository",
    "FakeComponent",
    "FakeEmailTransport",
    "FakeEmailVerificationService",
    "FakeFailingSessionMaker",
    "FakeGeoUnitOfWork",
    "FakeJourneyRepository",
    "FakeJourneyUnitOfWork",
    "FakeKafkaAdminClient",
    "FakeKafkaBroker",
    "FakeKafkaConsumer",
    "FakeKafkaProducer",
    "FakeMediaConfigRepository",
    "FakeMediaUnitOfWork",
    "FakeRefreshTokenRepository",
    "FakeS3ResponseStream",
    "FakeSaltedHasher",
    "FakeSessionBoundTaskBus",
    "FakeTaskBus",
    "FakeUserCredentialsRepository",
    "FakeUserRepository",
    "FakeUserUnitOfWork",
    "FakeUsersClient",
    "FakeUsersConfigRepository",
    "FakeUsersOutboxEventRepository",
    "MovementConnectionQuery",
]
