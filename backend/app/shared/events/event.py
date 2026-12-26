from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class IntegrationEvent(BaseModel, ABC):
    """Факт, который модуль сообщает другим модулям, не зная, кто на него подписан."""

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
