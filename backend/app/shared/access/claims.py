from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """
    Содержимое access-токена.

    Attributes:
        user_id: Владелец токена, попадает в claim ``sub``
        role: Роль пользователя
        plan: Тариф пользователя
        permissions: Раскрытые права — по ним маршруты решают, пускать ли запрос
        email_verified: Подтверждён ли email
    """

    user_id: UUID
    role: str
    plan: str
    permissions: frozenset[str]
    email_verified: bool
