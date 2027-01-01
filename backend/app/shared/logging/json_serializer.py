from collections.abc import Callable
from typing import Any

import pydantic_core


def serialize_to_json(obj: Any, *, default: Callable[[Any], Any] | None = None) -> str:
    """
    Сериализует значение в JSON: кириллица пишется как есть, ``UUID``, ``datetime``, dataclass и
    ``Enum`` — без помощи ``default``.

    ``NaN`` и бесконечность пишутся как ``null``: в JSON для них нет записи, а строку с ``NaN`` сборщик
    логов не разберёт. Байты пишутся в base64: байты не в UTF-8 иначе роняют сериализацию, и строка лога
    теряется.

    Scenarios:
        - запись логов в JSON: кириллица пишется как есть

    Args:
        obj: Значение для сериализации
        default: Чем заменить значение неизвестного типа; без него такое значение — ошибка

    Returns:
        JSON-строка
    """
    return pydantic_core.to_json(obj, fallback=default, inf_nan_mode="null", bytes_mode="base64").decode("utf-8")
