from typing import Annotated

from pydantic import Field

# Не `type X = ...`: такой тип становится в OpenAPI отдельной схемой.
RetentionDays = Annotated[int, Field(ge=1, le=5 * 365)]


__all__ = [
    "RetentionDays",
]
