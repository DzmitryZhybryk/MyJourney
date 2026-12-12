import datetime as dt
from typing import Final
from uuid import uuid4

import pytest

from app.auth.application.schemas.metadata import ClientMetadata
from app.auth.application.services.token_issuer import TokenIssuer
from app.auth.domain.enums import UserPlanEnum, UserRoleEnum
from app.shared.infra.crypto.sha256 import Sha256DeterministicHasher
from app.shared.infra.jwt import PermissionEnum
from app.shared.infra.jwt.verifier import JWTAccessTokenVerifier
from tests.builders import make_user_credentials

_TTL_DAYS: Final[int] = 2


def test_hash_refresh_secret_is_deterministic(
    token_issuer: TokenIssuer,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """Хеш секрета детерминирован и равен digest'у hasher'а."""
    secret = "refresh-secret"

    first = token_issuer.hash_refresh_secret(secret)
    second = token_issuer.hash_refresh_secret(secret)

    assert first == second
    assert first == deterministic_hasher.digest(secret)


def test_issue_refresh_token_stores_digest_and_propagates_metadata(
    token_issuer: TokenIssuer,
    deterministic_hasher: Sha256DeterministicHasher,
) -> None:
    """В БД ложится digest секрета, метаданные пробрасываются, срок — переданное число дней от выпуска."""
    user_id = uuid4()
    metadata = ClientMetadata(ip_address="10.0.0.1", user_agent="UA/1.0")
    issued_after = dt.datetime.now(tz=dt.UTC)

    plaintext, refresh_token_entity = token_issuer.issue_refresh_token(
        user_id=user_id, client_metadata=metadata, ttl_days=_TTL_DAYS
    )

    issued_before = dt.datetime.now(tz=dt.UTC)
    assert refresh_token_entity.token_hash == deterministic_hasher.digest(plaintext)
    assert refresh_token_entity.user_id == user_id
    assert refresh_token_entity.ip_address == "10.0.0.1"
    assert refresh_token_entity.user_agent == "UA/1.0"
    ttl = dt.timedelta(days=_TTL_DAYS)
    assert issued_after + ttl <= refresh_token_entity.expires_at <= issued_before + ttl


def test_issue_refresh_token_secret_is_unpredictable(token_issuer: TokenIssuer) -> None:
    """Plaintext-секрет каждый раз новый (high-entropy), а не предсказуемый."""
    first_secret, _ = token_issuer.issue_refresh_token(
        user_id=uuid4(), client_metadata=ClientMetadata(), ttl_days=_TTL_DAYS
    )
    second_secret, _ = token_issuer.issue_refresh_token(
        user_id=uuid4(), client_metadata=ClientMetadata(), ttl_days=_TTL_DAYS
    )

    assert first_secret != second_secret


def test_build_token_pair_access_token_decodes_back_to_user(
    token_issuer: TokenIssuer,
    access_token_verifier: JWTAccessTokenVerifier,
) -> None:
    """Access-токен декодируется обратно в user_id; refresh-секрет и срок пробрасываются."""
    user_credentials_entity = make_user_credentials()
    refresh_secret, refresh_token_entity = token_issuer.issue_refresh_token(
        user_id=user_credentials_entity.user_id,
        client_metadata=ClientMetadata(),
        ttl_days=_TTL_DAYS,
    )

    pair = token_issuer.build_token_pair(
        user_credentials_entity=user_credentials_entity,
        refresh_secret=refresh_secret,
        refresh_token_entity=refresh_token_entity,
    )

    claims = access_token_verifier.verify_access_token(pair.access_token.get_secret_value())
    assert claims.user_id == user_credentials_entity.user_id
    assert pair.refresh_token.secret.get_secret_value() == refresh_secret
    assert pair.refresh_token.expires_at == refresh_token_entity.expires_at


@pytest.mark.parametrize(
    ("role", "plan", "expected_permissions"),
    [
        (UserRoleEnum.USER, UserPlanEnum.FREE, frozenset()),
        (
            UserRoleEnum.ADMIN,
            UserPlanEnum.PREMIUM,
            frozenset(
                {
                    PermissionEnum.MEDIA_CONFIG_READ,
                    PermissionEnum.MEDIA_CONFIG_EDIT,
                    PermissionEnum.AUTH_ACCOUNTS_READ,
                    PermissionEnum.AUTH_CONFIG_READ,
                    PermissionEnum.AUTH_CONFIG_EDIT,
                    PermissionEnum.AUTH_ROLES_EDIT,
                    PermissionEnum.BACKOFFICE_ACCOUNTS_READ,
                },
            ),
        ),
    ],
)
def test_build_token_pair_access_token_carries_role_plan_and_expanded_permissions(
    token_issuer: TokenIssuer,
    access_token_verifier: JWTAccessTokenVerifier,
    role: UserRoleEnum,
    plan: UserPlanEnum,
    expected_permissions: frozenset[str],
) -> None:
    """В access-токене роль, тариф, признак подтверждения email и права, раскрытые из роли и тарифа."""
    user_credentials_entity = make_user_credentials(role=role, plan=plan, email_verified_at=dt.datetime.now(tz=dt.UTC))
    refresh_secret, refresh_token_entity = token_issuer.issue_refresh_token(
        user_id=user_credentials_entity.user_id,
        client_metadata=ClientMetadata(),
        ttl_days=_TTL_DAYS,
    )

    pair = token_issuer.build_token_pair(
        user_credentials_entity=user_credentials_entity,
        refresh_secret=refresh_secret,
        refresh_token_entity=refresh_token_entity,
    )

    claims = access_token_verifier.verify_access_token(pair.access_token.get_secret_value())
    assert claims.role == role.value
    assert claims.plan == plan.value
    assert claims.permissions == expected_permissions
    assert claims.email_verified is True
