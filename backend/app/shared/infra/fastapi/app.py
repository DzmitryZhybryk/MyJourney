from collections.abc import Sequence
from typing import TYPE_CHECKING

from fastapi import FastAPI
from pydantic import BaseModel

from app.shared.infra.fastapi.errors.openapi import rewrite_validation_responses
from app.shared.infra.fastapi.openapi import add_extra_schemas
from app.shared.types import DictStrAny

if TYPE_CHECKING:
    from app.shared.infra.di.base import BaseComponent
    from app.shared.infra.di.registry import ComponentRegistry


class BFastAPI(FastAPI):
    components: Sequence[BaseComponent]
    registry: ComponentRegistry
    extra_schemas: Sequence[type[BaseModel]] = ()

    def openapi(self) -> DictStrAny:
        """
        Возвращает OpenAPI-документ, приведённый к фактическому контракту ошибок и дополненный схемами вне маршрутов.

        Scenarios:
            - сборка OpenAPI-документа: ``/docs``, снапшот контракта и генерация клиента фронта

        Returns:
            OpenAPI-схема приложения
        """
        schema = super().openapi()
        rewrite_validation_responses(schema)
        add_extra_schemas(schema=schema, models=self.extra_schemas)

        return schema
