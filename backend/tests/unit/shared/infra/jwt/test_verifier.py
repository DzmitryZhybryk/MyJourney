import datetime as dt
import hashlib
import hmac
import json
from typing import Final
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.utils import base64url_encode

from app.shared.access import AccessTokenClaims
from app.shared.infra.jwt import JWTDecodeError
from app.shared.infra.jwt.verifier import JWTAccessTokenVerifier
from app.shared.types import DictStrAny
from tests.builders import ACCESS_TOKEN_AUDIENCE, ACCESS_TOKEN_ISSUER

_ISSUED_AT: Final[int] = int(dt.datetime(2026, 1, 1, tzinfo=dt.UTC).timestamp())
_FAR_FUTURE: Final[int] = int(dt.datetime(2100, 1, 1, tzinfo=dt.UTC).timestamp())
_VALID_CLAIMS: Final[DictStrAny] = {
    "role": "user",
    "plan": "free",
    "email_verified": True,
    "permissions": [],
    "iss": ACCESS_TOKEN_ISSUER,
    "aud": ACCESS_TOKEN_AUDIENCE,
    "iat": _ISSUED_AT,
    "exp": _FAR_FUTURE,
}


def test_verify_access_token_returns_claims(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
) -> None:
    """Подпись парным закрытым ключом и валидные claims → те же claims, права — тем же набором."""
    private_key_pem, _ = jwt_key_pair
    user_id = uuid4()
    token = jwt.encode(
        {
            "sub": str(user_id),
            **_VALID_CLAIMS,
            "role": "admin",
            "plan": "premium",
            "permissions": ["b.permission", "a.permission"],
        },
        private_key_pem,
        algorithm="ES256",
    )

    assert access_token_verifier.verify_access_token(token) == AccessTokenClaims(
        user_id=user_id,
        role="admin",
        plan="premium",
        permissions=frozenset({"a.permission", "b.permission"}),
        email_verified=True,
    )


@pytest.mark.parametrize("permissions", ["media.config.edit", ["media.config.edit", 1], {"a": 1}])
def test_verify_access_token_malformed_permissions_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
    permissions: object,
) -> None:
    """Claim permissions есть, но это не список строк — ошибка выпуска → JWTDecodeError, а не тихий 403."""
    private_key_pem, _ = jwt_key_pair
    token = jwt.encode(
        {"sub": str(uuid4()), **_VALID_CLAIMS, "permissions": permissions},
        private_key_pem,
        algorithm="ES256",
    )

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


@pytest.mark.parametrize(
    "broken_claims",
    [
        {"role": None},
        {"plan": None},
        {"email_verified": None},
        {"permissions": None},
        {"iss": None},
        {"aud": None},
        {"role": 1},
        {"plan": 1},
        {"email_verified": "true"},
        {"iat": None},
        {"exp": None},
    ],
)
def test_verify_access_token_missing_or_mistyped_claim_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
    broken_claims: DictStrAny,
) -> None:
    """Обязательный claim отсутствует или неверного типа → JWTDecodeError."""
    private_key_pem, _ = jwt_key_pair
    payload = {"sub": str(uuid4()), **_VALID_CLAIMS, **broken_claims}
    payload = {key: value for key, value in payload.items() if value is not None}
    token = jwt.encode(payload, private_key_pem, algorithm="ES256")

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


@pytest.mark.parametrize("foreign_claim", [{"iss": "another-issuer"}, {"aud": "another-audience"}])
def test_verify_access_token_foreign_issuer_or_audience_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
    foreign_claim: DictStrAny,
) -> None:
    """Токен другого издателя или для другой аудитории → JWTDecodeError, хотя подпись верна."""
    private_key_pem, _ = jwt_key_pair
    token = jwt.encode({"sub": str(uuid4()), **_VALID_CLAIMS, **foreign_claim}, private_key_pem, algorithm="ES256")

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


def test_verify_access_token_foreign_key_signature_raises(access_token_verifier: JWTAccessTokenVerifier) -> None:
    """Подпись закрытым ключом не из пары → JWTDecodeError."""
    token = jwt.encode(
        {"sub": str(uuid4()), **_VALID_CLAIMS},
        ec.generate_private_key(ec.SECP256R1()),
        algorithm="ES256",
    )

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


def test_verify_access_token_unsigned_raises(access_token_verifier: JWTAccessTokenVerifier) -> None:
    """Токен с ``alg: none`` → JWTDecodeError: его отвергает пин ES256, а не проверка ключа в PyJWT."""
    token = jwt.encode({"sub": str(uuid4()), **_VALID_CLAIMS}, "", algorithm="none")

    with pytest.raises(JWTDecodeError) as exc_info:
        access_token_verifier.verify_access_token(token)

    assert isinstance(exc_info.value.__cause__, jwt.InvalidAlgorithmError)


def test_verify_access_token_hs256_keyed_with_public_key_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
) -> None:
    """HS256, где секрет HMAC — открытый ключ, → JWTDecodeError: его отвергает пин ES256, а не проверка ключа."""
    _, public_key_pem = jwt_key_pair
    payload = {"sub": str(uuid4()), **_VALID_CLAIMS}
    signing_input = (
        base64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        + b"."
        + base64url_encode(json.dumps(payload).encode())
    )
    signature = base64url_encode(hmac.new(public_key_pem.encode(), signing_input, hashlib.sha256).digest())
    token = (signing_input + b"." + signature).decode()
    assert jwt.decode(token, options={"verify_signature": False}) == payload

    with pytest.raises(JWTDecodeError) as exc_info:
        access_token_verifier.verify_access_token(token)

    assert isinstance(exc_info.value.__cause__, jwt.InvalidAlgorithmError)


def test_verify_access_token_expired_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
) -> None:
    """Истёкший токен (exp в прошлом) → JWTDecodeError."""
    private_key_pem, _ = jwt_key_pair
    token = jwt.encode(
        {"sub": str(uuid4()), **_VALID_CLAIMS, "exp": _ISSUED_AT + 60}, private_key_pem, algorithm="ES256"
    )

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


def test_verify_access_token_malformed_raises(access_token_verifier: JWTAccessTokenVerifier) -> None:
    """Строка, не являющаяся JWT, → JWTDecodeError."""
    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token("not-a-jwt")


def test_verify_access_token_missing_sub_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
) -> None:
    """Валидная подпись, но claim sub отсутствует → JWTDecodeError."""
    private_key_pem, _ = jwt_key_pair
    token = jwt.encode(_VALID_CLAIMS, private_key_pem, algorithm="ES256")

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)


def test_verify_access_token_non_uuid_sub_raises(
    access_token_verifier: JWTAccessTokenVerifier,
    jwt_key_pair: tuple[str, str],
) -> None:
    """Валидная подпись, sub-строка, но не UUID → JWTDecodeError."""
    private_key_pem, _ = jwt_key_pair
    token = jwt.encode({"sub": "not-a-uuid", **_VALID_CLAIMS}, private_key_pem, algorithm="ES256")

    with pytest.raises(JWTDecodeError):
        access_token_verifier.verify_access_token(token)
