from typing import Final
from uuid import uuid4

import jwt

from app.auth.infra.access_token_signer import JWTAccessTokenSigner
from app.shared.infra.jwt import AccessTokenClaims
from app.shared.infra.jwt.verifier import JWTAccessTokenVerifier

_EXPIRE_MINUTES: Final[int] = 7


def test_sign_access_token_roundtrips_through_verifier(
    access_token_signer: JWTAccessTokenSigner,
    access_token_verifier: JWTAccessTokenVerifier,
) -> None:
    """Токен проходит проверку открытым ключом пары и отдаёт те же claims, права — тем же набором."""
    claims = AccessTokenClaims(
        user_id=uuid4(),
        role="admin",
        plan="premium",
        permissions=frozenset({"b.permission", "a.permission"}),
        email_verified=True,
    )

    token = access_token_signer.sign_access_token(claims)

    assert access_token_verifier.verify_access_token(token) == claims


def test_sign_access_token_carries_configured_issuer_audience_and_lifetime(jwt_key_pair: tuple[str, str]) -> None:
    """Издатель и аудитория — из конфига подписи, срок жизни — ровно заданное число минут."""
    private_key_pem, _ = jwt_key_pair
    signer = JWTAccessTokenSigner(
        private_key=private_key_pem,
        algorithm="ES256",
        issuer="configured-issuer",
        audience="configured-audience",
        access_token_expire_minutes=_EXPIRE_MINUTES,
    )

    token = signer.sign_access_token(
        AccessTokenClaims(user_id=uuid4(), role="user", plan="free", permissions=frozenset(), email_verified=False),
    )

    payload = jwt.decode(token, options={"verify_signature": False})
    assert payload["iss"] == "configured-issuer"
    assert payload["aud"] == "configured-audience"
    assert payload["exp"] - payload["iat"] == _EXPIRE_MINUTES * 60
