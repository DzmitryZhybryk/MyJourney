from typing import Final

from pydantic import BaseModel

from app.auth.application.schemas.signals import TokenStaleSignal

EXTRA_SCHEMAS: Final[tuple[type[BaseModel], ...]] = (TokenStaleSignal,)
