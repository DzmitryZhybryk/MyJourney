from typing import cast

from pydantic import BaseModel

from app.shared.infra.fastapi.openapi import add_extra_schemas
from app.shared.types import DictStrAny


def test_add_extra_schemas_moves_nested_model_to_document_schemas() -> None:
    """Вложенная модель становится схемой документа, и ссылка на неё из внешней модели ведёт туда же."""

    class Inner(BaseModel):
        value: int

    class Outer(BaseModel):
        inner: Inner

    schema: DictStrAny = {"components": {"schemas": {"Existing": {"type": "object"}}}}

    add_extra_schemas(schema=schema, models=(Outer,))

    schemas = cast(DictStrAny, schema["components"]["schemas"])
    assert set(schemas) == {"Existing", "Inner", "Outer"}
    assert "$defs" not in schemas["Outer"]
    assert schemas["Outer"]["properties"]["inner"] == {"$ref": "#/components/schemas/Inner"}


def test_add_extra_schemas_repeated_call_leaves_document_unchanged() -> None:
    """FastAPI кэширует документ, поэтому повторный вызов не меняет его."""

    class Message(BaseModel):
        value: int

    schema: DictStrAny = {}
    add_extra_schemas(schema=schema, models=(Message,))
    first = {name: dict(model_schema) for name, model_schema in schema["components"]["schemas"].items()}

    add_extra_schemas(schema=schema, models=(Message,))

    assert schema["components"]["schemas"] == first
