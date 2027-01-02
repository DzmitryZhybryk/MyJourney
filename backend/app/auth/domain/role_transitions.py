from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from app.auth.domain.enums import UserRoleEnum

ROLE_TRANSITIONS: Final[Mapping[UserRoleEnum, frozenset[UserRoleEnum]]] = MappingProxyType(
    {
        UserRoleEnum.USER: frozenset({UserRoleEnum.ADMIN}),
        UserRoleEnum.ADMIN: frozenset({UserRoleEnum.USER}),
    },
)
