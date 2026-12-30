from typing import ClassVar

import pytest
from pydantic import ValidationError

from app.shared.contracts import ConsumedIntegrationEvent


class _UserRenamedEvent(ConsumedIntegrationEvent):
    name: ClassVar[str] = "test.user_renamed"

    email: str
    version: int


def test_consumed_integration_event_unknown_fields_are_dropped() -> None:
    """Издатель прислал больше, чем нужно читателю, — сообщение разбирается, лишнее отброшено."""
    event = _UserRenamedEvent.model_validate_json('{"email": "neo@example.com", "version": 1, "plan": "free"}')

    assert event.model_dump() == {"email": "neo@example.com", "version": 1}


def test_consumed_integration_event_parsing_error_hides_values() -> None:
    """Ошибка разбора называет поле, но не показывает данные из сообщения: она уходит в лог."""
    with pytest.raises(ValidationError) as exc_info:
        _UserRenamedEvent.model_validate_json('{"email": "neo@example.com", "version": "neo@example.com"}')

    assert "version" in str(exc_info.value)
    assert "neo@example.com" not in str(exc_info.value)
