import pytest

from app.shared.types import DictStrAny


@pytest.fixture
def update_auth_config_body() -> DictStrAny:
    """Валидное тело правки конфига, как его шлёт экран администратора: camelCase, все группы."""
    return {
        "editedVersion": 1,
        "snapshot": {
            "emailVerification": {
                "ttlMinutes": 15,
                "maxAttempts": 5,
                "resendCooldownSeconds": 60,
                "retentionDays": 7,
            },
            "refreshToken": {"ttlDays": 30, "retentionDays": 7, "reuseWindowSeconds": 30},
            "outboxEvent": {"retentionDays": 7},
        },
    }
