from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class PublishedIntegrationEvent(BaseModel, ABC):
    """База для событий, которые домен отправляет другим доменам. Кто их читает, отправитель не знает."""

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    name: ClassVar[str]

    @property
    @abstractmethod
    def key(self) -> str:
        """
        Ключ порядка: события с одним именем и ключом приходят подписчику в порядке публикации.

        Scenarios:
            - публикация события
        """


class ConsumedIntegrationEvent(BaseModel):
    """
    База для событий, которые домен получает от других доменов.

    Наследник описывает только нужные ему поля, остальные отбрасываются. Проверять значения не нужно: это уже сделал
    отправитель.
    """

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    name: ClassVar[str]
