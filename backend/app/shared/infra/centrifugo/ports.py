"""
Протоколы вертикали каналов браузеров: издатель для use case'ов и транспорт для задачи публикации.

Издатель ставит публикацию в транзакции use case'а: вкладки получают её, только если записи use case'а закоммичены.
Транспорт отправляет её из фоновой задачи, когда изменение уже зафиксировано.
"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel

from app.shared.types import DictStrAny

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class Publication(ABC):
    """Сообщение в канал, на который подписаны браузеры: каждый вид публикации сам знает свой канал и содержимое."""

    @property
    @abstractmethod
    def channel(self) -> str:
        """
        Возвращает канал, в который уходит публикация.

        Scenarios:
            - публикация в каналы браузеров

        Returns:
            Имя канала
        """

    @property
    @abstractmethod
    def data(self) -> BaseModel:
        """
        Возвращает содержимое публикации; на провод уходит его JSON.

        Scenarios:
            - публикация в каналы браузеров

        Returns:
            Содержимое публикации
        """


class SessionBoundBrowserChannelPublisherPort(Protocol):
    """Контракт публикации в каналы браузеров в текущей SA-транзакции."""

    async def publish(self, publication: Publication) -> None:
        """
        Публикует сообщение в той же транзакции, что и записи use case'а; фиксирует его commit UnitOfWork.

        Scenarios:
            - домен сообщает открытым вкладкам пользователя, что показанные ими данные изменились

        Args:
            publication: Публикация
        """
        ...


class BrowserChannelPublisherPort(Protocol):
    """Контракт издателя в каналы браузеров: публикация возможна только в транзакции use case'а."""

    def bind_to(self, session: AsyncSession) -> SessionBoundBrowserChannelPublisherPort:
        """
        Привязывает публикацию к транзакции сессии.

        Scenarios:
            - use case, после которого открытые вкладки должны перечитать данные

        Args:
            session: Активная сессия UnitOfWork

        Returns:
            Издатель, чей ``publish`` попадает в транзакцию сессии
        """
        ...


class BrowserChannelTransportPort(Protocol):
    """
    Абстракция доставки в каналы, на которые подписаны браузеры.

    Отправляет сразу, вне транзакции. Реализация регистрируется в ComponentRegistry воркера под ключом
    ``BrowserChannelTransportPort``.
    """

    async def send(self, *, channel: str, data: DictStrAny) -> None:
        """
        Отправляет содержимое в канал.

        Scenarios:
            - фоновая публикация в каналы браузеров

        Args:
            channel: Имя канала
            data: Содержимое публикации в JSON

        Raises:
            ExternalAPITemporaryError: временный сбой сервера каналов — кандидат на retry
            ExternalAPIPersistentError: постоянный сбой — без retry
        """
        ...
