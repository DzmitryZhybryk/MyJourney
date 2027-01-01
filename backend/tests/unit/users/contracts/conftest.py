import pytest

from app.shared.types import DictStrAny


@pytest.fixture
def update_users_config_body() -> DictStrAny:
    """Валидное тело правки конфига, как его шлёт экран администратора: camelCase, все группы."""
    return {"editedVersion": 1, "snapshot": {"outboxEvent": {"retentionDays": 7}}}
