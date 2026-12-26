import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, Encoding, PrivateFormat
from pydantic import SecretStr, ValidationError

from app.shared.settings import ChallengeSettings, JWTSignerSettings, JWTVerifierSettings, PostgresSettings, Settings
from tests.builders import make_pem_key_pair


def test_postgres_settings_password_hidden_in_repr_but_present_in_dsn() -> None:
    """Пароль БД не попадает в repr, но развёрнут в обоих DSN."""
    postgres_settings = PostgresSettings(
        POSTGRES_USER="user",
        POSTGRES_PASSWORD=SecretStr("s3cret-pw"),
        POSTGRES_DB="db",
    )

    assert "s3cret-pw" not in repr(postgres_settings)
    assert postgres_settings.postgres_dsn == "postgresql+psycopg://user:s3cret-pw@myjourney_pg:5432/db"
    assert postgres_settings.postgres_libpq_dsn == "postgresql://user:s3cret-pw@myjourney_pg:5432/db"


def test_jwt_signer_settings_accepts_key_pair_and_hides_private_key_in_repr(jwt_key_pair: tuple[str, str]) -> None:
    """Пара P-256 принимается, алгоритм — ES256, закрытый ключ не попадает в repr настроек."""
    private_key_pem, public_key_pem = jwt_key_pair

    jwt_settings = JWTSignerSettings(JWT_PRIVATE_KEY=SecretStr(private_key_pem), JWT_PUBLIC_KEY=public_key_pem)

    assert jwt_settings.JWT_ALGORITHM == "ES256"
    assert private_key_pem not in repr(jwt_settings)


def test_jwt_verifier_settings_accepts_public_key_without_private_key(jwt_key_pair: tuple[str, str]) -> None:
    """Для проверки токенов хватает открытого ключа: закрытого настройки не требуют."""
    _, public_key_pem = jwt_key_pair

    verifier_settings = JWTVerifierSettings(JWT_PUBLIC_KEY=public_key_pem)

    assert public_key_pem == verifier_settings.JWT_PUBLIC_KEY


@pytest.mark.parametrize("unreadable_field", ["JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY"])
def test_jwt_signer_settings_unreadable_key_raises(jwt_key_pair: tuple[str, str], unreadable_field: str) -> None:
    """Один из ключей не читается как PEM → настройки не собираются, ошибка называет этот ключ."""
    private_key_pem, public_key_pem = jwt_key_pair
    fields = {"JWT_PRIVATE_KEY": private_key_pem, "JWT_PUBLIC_KEY": public_key_pem, unreadable_field: "not-a-pem"}

    with pytest.raises(
        ValidationError,
        match=f"{unreadable_field} не читается как PEM: сгенерируй пару через `make jwt-keys`",
    ):
        JWTSignerSettings.model_validate(fields)


def test_jwt_signer_settings_passphrase_protected_private_key_raises() -> None:
    """Закрытый ключ под паролем не читается: пароль настройкам не передать."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    _, public_key_pem = make_pem_key_pair(private_key)
    encrypted_private_key_pem = private_key.private_bytes(
        Encoding.PEM,
        PrivateFormat.PKCS8,
        BestAvailableEncryption(b"passphrase"),
    ).decode()

    with pytest.raises(ValidationError, match="JWT_PRIVATE_KEY не читается как PEM"):
        JWTSignerSettings(JWT_PRIVATE_KEY=SecretStr(encrypted_private_key_pem), JWT_PUBLIC_KEY=public_key_pem)


@pytest.mark.parametrize(
    "private_key",
    [ec.generate_private_key(ec.SECP384R1()), ed25519.Ed25519PrivateKey.generate()],
    ids=["ec-p384", "ed25519"],
)
def test_jwt_verifier_settings_key_not_p256_raises(
    private_key: ec.EllipticCurvePrivateKey | ed25519.Ed25519PrivateKey,
) -> None:
    """Открытый ключ читается, но это не EC P-256 → настройки не собираются."""
    _, public_key_pem = make_pem_key_pair(private_key)

    with pytest.raises(
        ValidationError, match="JWT_PUBLIC_KEY — не ключ EC P-256: сгенерируй пару через `make jwt-keys`"
    ):
        JWTVerifierSettings(JWT_PUBLIC_KEY=public_key_pem)


@pytest.mark.parametrize(
    "foreign_private_key",
    [
        ec.generate_private_key(ec.SECP256R1()),
        ec.generate_private_key(ec.SECP384R1()),
        ed25519.Ed25519PrivateKey.generate(),
    ],
    ids=["ec-p256", "ec-p384", "ed25519"],
)
def test_jwt_signer_settings_private_key_from_other_pair_raises(
    jwt_key_pair: tuple[str, str],
    foreign_private_key: ec.EllipticCurvePrivateKey | ed25519.Ed25519PrivateKey,
) -> None:
    """Закрытый ключ не от этого открытого → настройки не собираются, а не 401 на каждый запрос."""
    _, public_key_pem = jwt_key_pair
    foreign_private_key_pem, _ = make_pem_key_pair(foreign_private_key)

    with pytest.raises(ValidationError, match="не одна пара: сгенерируй её через `make jwt-keys`"):
        JWTSignerSettings(JWT_PRIVATE_KEY=SecretStr(foreign_private_key_pem), JWT_PUBLIC_KEY=public_key_pem)


def test_jwt_verifier_settings_algorithm_other_than_es256_raises(jwt_key_pair: tuple[str, str]) -> None:
    """Алгоритм подписи не переключается: любое значение, кроме ES256, отклоняется."""
    _, public_key_pem = jwt_key_pair

    with pytest.raises(ValidationError, match="ES256"):
        JWTVerifierSettings.model_validate({"JWT_PUBLIC_KEY": public_key_pem, "JWT_ALGORITHM": "HS256"})


def test_settings_rejected_value_absent_from_error_text() -> None:
    """Отклонённое значение не печатается в тексте ошибки старта — секрет не уходит в лог."""
    leaked_value = "leaked-secret-value"

    with pytest.raises(ValidationError, match="CHALLENGE_CODE_ENCRYPTION_KEY должен быть ключом Fernet") as exc_info:
        Settings(CHALLENGE_CODE_ENCRYPTION_KEY=leaked_value)

    assert leaked_value not in str(exc_info.value)


def test_challenge_settings_accepts_fernet_key_and_hides_it_in_repr() -> None:
    """Валидный ключ Fernet принимается и не попадает в repr настроек."""
    key = Fernet.generate_key().decode()

    challenge_settings = ChallengeSettings(CHALLENGE_CODE_ENCRYPTION_KEY=SecretStr(key))

    assert challenge_settings.CHALLENGE_CODE_ENCRYPTION_KEY.get_secret_value() == key
    assert key not in repr(challenge_settings)


@pytest.mark.parametrize("key", ["", "not-a-fernet-key", "c2hvcnQ="])
def test_challenge_settings_rejects_malformed_key(key: str) -> None:
    """Ключ не формата Fernet (пустой, не base64, не 32 байта) останавливает сборку настроек."""
    with pytest.raises(ValidationError, match="CHALLENGE_CODE_ENCRYPTION_KEY должен быть ключом Fernet"):
        ChallengeSettings(CHALLENGE_CODE_ENCRYPTION_KEY=SecretStr(key))
