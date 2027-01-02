import base64
import datetime as dt
import json
import math
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

import pytest

from app.shared.logging.json_serializer import serialize_to_json


def test_serialize_to_json_preserves_cyrillic_as_utf8() -> None:
    """Кириллица сериализуется как UTF-8, а не как ``\\uXXXX``-эскейпы."""
    result = serialize_to_json({"ключ": "значение"})

    assert json.loads(result) == {"ключ": "значение"}
    assert "значение" in result


def test_serialize_to_json_handles_uuid_and_datetime() -> None:
    """``UUID`` → строка, ``datetime`` → ISO-строка, без ``default``."""
    identifier = UUID("12345678-1234-5678-1234-567812345678")
    moment = dt.datetime(2030, 1, 1, 12, 30, tzinfo=dt.UTC)

    parsed = json.loads(serialize_to_json({"id": identifier, "at": moment}))

    assert parsed["id"] == str(identifier)
    assert parsed["at"].startswith("2030-01-01T12:30")


def test_serialize_to_json_handles_dataclass_and_enum() -> None:
    """Dataclass → объект с его полями, ``Enum`` → его значение, без ``default``."""

    class ColorEnum(Enum):
        RED = "red"

    @dataclass(frozen=True, slots=True)
    class Item:
        name: str
        color: ColorEnum

    parsed = json.loads(serialize_to_json({"item": Item(name="лампа", color=ColorEnum.RED)}))

    assert parsed == {"item": {"name": "лампа", "color": "red"}}


def test_serialize_to_json_unknown_type_returns_default_result() -> None:
    """Значение неизвестного типа заменяется тем, что вернул ``default``."""
    parsed = json.loads(serialize_to_json({"value": object()}, default=lambda _: "заглушка"))

    assert parsed == {"value": "заглушка"}


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf], ids=["nan", "inf", "minus-inf"])
def test_serialize_to_json_non_finite_float_writes_null(value: float) -> None:
    """``NaN`` и бесконечность → ``null``, а не ``NaN``/``Infinity``, которых нет в JSON."""
    assert serialize_to_json({"value": value}) == '{"value":null}'


def test_serialize_to_json_non_utf8_bytes_writes_base64() -> None:
    """Байты не в UTF-8 не роняют сериализацию: пишутся в base64 и читаются обратно без потерь."""
    raw = b"\x89PNG\r\n\x1a\n"

    parsed = json.loads(serialize_to_json({"head": raw}))

    assert base64.urlsafe_b64decode(parsed["head"]) == raw
