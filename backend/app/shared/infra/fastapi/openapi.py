"""Дополнение OpenAPI-документа схемами, которых нет ни в одном маршруте."""

from collections.abc import Sequence

from pydantic import BaseModel

from app.shared.types import DictStrAny


def add_extra_schemas(*, schema: DictStrAny, models: Sequence[type[BaseModel]]) -> None:
    """
    Добавляет в документ схемы моделей, которых нет ни в одном маршруте.

    Схема строится в режиме сериализации — в той форме, что уходит на провод. Вложенные модели переносятся в общий
    список схем документа: иначе ссылка на них из модели вела бы в никуда. FastAPI кэширует документ, и повторный
    вызов перезаписывает те же имена тем же содержимым.

    Scenarios:
        - сборка OpenAPI-документа: схемы сообщений вне HTTP попадают в генерацию клиента фронта

    Args:
        schema: OpenAPI-документ; изменяется на месте
        models: Модели, схемы которых добавляются
    """
    document_schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    for model in models:
        model_schema = model.model_json_schema(mode="serialization", ref_template="#/components/schemas/{model}")
        document_schemas.update(model_schema.pop("$defs", {}))
        document_schemas[model.__name__] = model_schema
