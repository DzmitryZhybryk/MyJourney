from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import pytest

from app.media.application.ports.private_storage import PrivateStoragePort
from app.media.application.ports.public_storage import PublicStoragePort
from app.media.infra.component import MediaStorageComponent
from app.media.infra.s3_client import open_s3_client
from app.media.infra.s3_object_storage import S3ObjectStorage
from app.shared.infra.di.registry import ComponentRegistry
from app.shared.settings import MediaStorageSettings

if TYPE_CHECKING:
    from types_aiobotocore_s3 import S3Client


async def test_media_storage_component_publishes_storage_of_each_bucket(
    media_storage_settings: MediaStorageSettings,
) -> None:
    """Старт кладёт в реестр хранилище приватного и хранилище публичного бакета — два разных объекта."""
    component = MediaStorageComponent(media_storage_settings)
    registry = ComponentRegistry()

    await component.startup(registry)
    try:
        private_storage = registry.get(PrivateStoragePort)
        public_storage = registry.get(PublicStoragePort)
        assert isinstance(private_storage, S3ObjectStorage)
        assert isinstance(public_storage, S3ObjectStorage)
        assert private_storage is not public_storage
    finally:
        await component.shutdown()


async def test_media_storage_component_shutdown_closes_client(
    media_storage_settings: MediaStorageSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Остановка закрывает клиент S3, и только она: до неё он открыт."""
    closed_clients: list[S3Client] = []

    @asynccontextmanager
    async def _open_recorded_s3_client(settings: MediaStorageSettings) -> AsyncGenerator[S3Client]:
        async with open_s3_client(settings) as client:
            yield client

        closed_clients.append(client)

    monkeypatch.setattr("app.media.infra.component.open_s3_client", _open_recorded_s3_client)
    component = MediaStorageComponent(media_storage_settings)
    await component.startup(ComponentRegistry())
    assert closed_clients == []

    await component.shutdown()

    assert len(closed_clients) == 1
