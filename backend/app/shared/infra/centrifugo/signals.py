from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.shared.infra.centrifugo.ports import Publication


class Signal(BaseModel):
    """
    Сообщение бэкенда браузеру: тип и, у типа с объектом, обязательный ``id``; данных для показа нет.

    Правда остаётся в данных домена: получив сигнал, экран перечитывает их обычным запросом, поэтому
    потерянный сигнал ничего не ломает. Подклассы и енам их типов (значение — ``<домен>.<имя>``) объявляет
    домен-отправитель. Подкласс сужает ``type`` до ``Literal`` со своим членом енама, без значения по умолчанию:
    генератор фронта делает поле со значением по умолчанию необязательным, и разбор принял бы сообщение без ``type``.
    """

    model_config = ConfigDict(frozen=True)

    type: StrEnum


@dataclass(frozen=True, slots=True)
class PersonalSignal(Publication):
    """Сигнал во все открытые вкладки пользователя: на его канал подписывается только соединение этого пользователя."""

    user_id: UUID
    signal: Signal

    @property
    def channel(self) -> str:
        return f"signals:#{self.user_id}"

    @property
    def data(self) -> Signal:
        return self.signal
