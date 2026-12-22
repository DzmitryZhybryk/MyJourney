from typing import Final

from pydantic import BaseModel

from app.shared.infra.centrifugo import TokenStaleSignal

EXTRA_SCHEMAS: Final[tuple[type[BaseModel], ...]] = (TokenStaleSignal,)
