from typing import Final

from pydantic import BaseModel

from app.auth.contracts.browser_messages import TokenStaleSignal

EXTRA_SCHEMAS: Final[tuple[type[BaseModel], ...]] = (TokenStaleSignal,)
