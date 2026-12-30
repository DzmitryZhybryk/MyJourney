"""
У издателя события и у каждого его читателя свои классы. Если они разойдутся, проверка типов этого не заметит:
сообщения перестанут разбираться и уйдут в отложенные.

Топик хранит и сообщения прежних форм, поэтому на каждую форму есть образцы: ``event_samples/<событие>/001.json``,
``002.json`` и дальше. Событие изменилось — добавьте следующие: сначала с ``null`` во всех полях, где он допустим,
последним — со всеми заполненными полями и временем до микросекунд. Старые не правьте: такие сообщения ещё лежат в
топике, и читатель обязан их разобрать.
"""

import datetime as dt
import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Final, Literal

import pytest
from pydantic import BaseModel, EmailStr, Field, ValidationError, create_model

from app.composition.events import CONSUMER_GROUPS
from app.shared.contracts import PublishedIntegrationEvent
from app.shared.infra.kafka import KafkaSubscription
from app.shared.types import DictStrAny

_DESCRIPTIVE_KEYWORDS: Final[frozenset[str]] = frozenset({"title", "description", "default", "examples"})
_SUBSCRIPTIONS: Final[list[Any]] = [
    pytest.param(subscription, id=f"{group}-{subscription.topic}")
    for group, subscriptions in CONSUMER_GROUPS.items()
    for subscription in subscriptions
]


class _KindEnum(StrEnum):
    FIRST = "first"
    SECOND = "second"


class _Place(BaseModel):
    city: str
    country: str


class _PlaceCity(BaseModel):
    city: str


class _PlaceStreet(BaseModel):
    street: str


class _PlaceWithOptionalCity(BaseModel):
    city: str = "Minsk"


def _inline_references(*, node: Any, definitions: DictStrAny) -> Any:
    """Подставляет вложенные модели вместо ссылок на них: дальше схемы сравниваются без ``$defs``."""
    if isinstance(node, list):
        return [_inline_references(node=item, definitions=definitions) for item in node]

    if not isinstance(node, dict):
        return node

    inlined = {
        key: _inline_references(node=value, definitions=definitions) for key, value in node.items() if key != "$ref"
    }
    if "$ref" not in node:
        return inlined

    definition = definitions[node["$ref"].removeprefix("#/$defs/")]
    return _inline_references(node=definition, definitions=definitions) | inlined


def _allowed_values(schema: DictStrAny) -> frozenset[Any] | None:
    if "const" in schema:
        return frozenset({schema["const"]})

    return frozenset(schema["enum"]) if "enum" in schema else None


def _is_requirement_met(*, published: DictStrAny, keyword: str, requirement: Any) -> bool:
    """Издатель гарантирует то, чего требует одно ключевое слово схемы читателя."""
    match keyword:
        case "anyOf":
            return any(_fits(published=published, consumed=option) for option in requirement)
        case "properties":
            published_fields = published.get("properties", {})
            return all(
                name in published_fields and _fits(published=published_fields[name], consumed=field)
                for name, field in requirement.items()
            )
        case "required":
            return set(requirement) <= set(published.get("required", ()))
        case "items":
            return "items" in published and _fits(published=published["items"], consumed=requirement)
        case "enum" | "const":
            published_values = _allowed_values(published)
            consumed_values = _allowed_values({keyword: requirement})
            return published_values is not None and consumed_values is not None and published_values <= consumed_values
        case _:
            assert not isinstance(requirement, dict | list), f"сравнение схем не умеет ``{keyword}``: научите его"
            return published.get(keyword) == requirement


def _fits(*, published: DictStrAny, consumed: DictStrAny) -> bool:
    """Любое значение по схеме издателя подходит под схему читателя."""
    if "anyOf" in published:
        return all(_fits(published=option, consumed=consumed) for option in published["anyOf"])

    return all(
        _is_requirement_met(published=published, keyword=keyword, requirement=requirement)
        for keyword, requirement in consumed.items()
        if keyword not in _DESCRIPTIVE_KEYWORDS
    )


def _find_mismatched_fields(*, published: type[BaseModel], consumed: type[BaseModel]) -> list[str]:
    """Поля читателя, которых нет у издателя или значения которых читателю подойдут не все."""
    published_schema = published.model_json_schema(mode="serialization")
    published_schema = _inline_references(node=published_schema, definitions=published_schema.get("$defs", {}))
    consumed_schema = consumed.model_json_schema()
    consumed_schema = _inline_references(node=consumed_schema, definitions=consumed_schema.get("$defs", {}))

    return [
        name
        for name, field in consumed_schema["properties"].items()
        if not _fits(
            published=published_schema,
            consumed={
                "properties": {name: field},
                "required": [name] if name in consumed_schema.get("required", ()) else [],
            },
        )
    ]


def _is_current_form(*, event_class: type[PublishedIntegrationEvent], sample_path: Path) -> bool:
    """Образец — ровно то, что издатель отправил бы сейчас: те же поля в том же виде."""
    sample = sample_path.read_bytes()
    try:
        event = event_class.model_validate_json(sample)
    except ValidationError:
        return False

    return event.model_dump(mode="json") == json.loads(sample)


def test_event_samples_exist_for_every_published_event(
    published_event_classes: tuple[type[PublishedIntegrationEvent], ...],
    event_samples: dict[str, tuple[Path, ...]],
) -> None:
    """Образцы есть у каждого события, а папок от исчезнувших событий не осталось."""
    assert published_event_classes
    assert {name for name, paths in event_samples.items() if paths} == {cls.name for cls in published_event_classes}


def test_event_samples_end_with_current_form(
    published_event_classes: tuple[type[PublishedIntegrationEvent], ...],
    event_samples: dict[str, tuple[Path, ...]],
) -> None:
    """Последний образец совпадает с тем, что издатель отправляет сейчас."""
    outdated = [
        event_class.name
        for event_class in published_event_classes
        if not _is_current_form(event_class=event_class, sample_path=event_samples[event_class.name][-1])
    ]

    assert outdated == [], "событие изменилось: добавьте образец со следующим номером, а старые не правьте"


@pytest.mark.parametrize("subscription", _SUBSCRIPTIONS)
def test_subscription_topic_is_published_event(
    subscription: KafkaSubscription[Any],
    published_event_classes: tuple[type[PublishedIntegrationEvent], ...],
) -> None:
    """Событие, на которое подписана группа, кто-то публикует."""
    assert subscription.topic in {event_class.name for event_class in published_event_classes}


@pytest.mark.parametrize("subscription", _SUBSCRIPTIONS)
def test_subscription_parses_samples_of_every_form(
    subscription: KafkaSubscription[Any],
    event_samples: dict[str, tuple[Path, ...]],
) -> None:
    """Читатель разбирает сообщения всех форм, которые ещё могут лежать в топике."""
    rejected: dict[str, str] = {}
    for sample_path in event_samples[subscription.topic]:
        try:
            subscription.parse(sample_path.read_bytes())
        except ValidationError as exc:
            rejected[sample_path.name] = str(exc)

    assert rejected == {}


@pytest.mark.parametrize("subscription", _SUBSCRIPTIONS)
def test_subscription_fields_fit_published_event(
    subscription: KafkaSubscription[Any],
    published_event_classes: tuple[type[PublishedIntegrationEvent], ...],
    event_samples: dict[str, tuple[Path, ...]],
) -> None:
    """Каждое поле читателя, даже с умолчанием, есть у издателя и примет любое его значение."""
    [event_class] = [cls for cls in published_event_classes if cls.name == subscription.topic]
    consumed_event = subscription.parse(event_samples[subscription.topic][-1].read_bytes())

    assert _find_mismatched_fields(published=event_class, consumed=type(consumed_event)) == []


@pytest.mark.parametrize(
    ("published_type", "consumed_type"),
    [
        (str, str),
        (str, str | None),
        (str | None, str | None),
        (EmailStr, str),
        (dt.datetime, str),
        (_KindEnum, str),
        (Literal["first"], str),
        (_KindEnum, Literal["first", "second", "third"]),
        (Annotated[str, Field(max_length=10)], str),
        (Annotated[str, Field(max_length=10)], Annotated[str, Field(max_length=10)]),
        (_Place, _PlaceCity),
        (_Place | None, _PlaceCity | None),
        (tuple[_Place, ...], tuple[_PlaceCity, ...]),
    ],
)
def test_find_mismatched_fields_every_published_value_accepted_returns_nothing(
    published_type: Any, consumed_type: Any
) -> None:
    """Читатель примет всё, что пришлёт издатель, — расхождения нет, даже если типы разные."""
    published = create_model("Published", value=(published_type, ...))
    consumed = create_model("Consumed", value=(consumed_type, ...))

    assert _find_mismatched_fields(published=published, consumed=consumed) == []


@pytest.mark.parametrize(
    ("published_type", "consumed_type"),
    [
        (str | None, str),
        (int, str),
        (str, EmailStr),
        (str, dt.datetime),
        (str, _KindEnum),
        (_KindEnum, Literal["first"]),
        (str, Annotated[str, Field(min_length=1)]),
        (str, Annotated[str, Field(max_length=10)]),
        (str, Annotated[str, Field(pattern="^[a-z]+$")]),
        (int, Annotated[int, Field(ge=0)]),
        (_Place, _PlaceStreet),
        (_PlaceWithOptionalCity, _PlaceCity),
        (tuple[_Place, ...], tuple[_PlaceStreet, ...]),
        pytest.param(int, float, id="int-float-safe-but-rejected"),
    ],
)
def test_find_mismatched_fields_some_published_value_rejected_returns_field(
    published_type: Any, consumed_type: Any
) -> None:
    """Читатель принял бы не всё, что пришлёт издатель, — поле названо."""
    published = create_model("Published", value=(published_type, ...))
    consumed = create_model("Consumed", value=(consumed_type, ...))

    assert _find_mismatched_fields(published=published, consumed=consumed) == ["value"]


def test_find_mismatched_fields_misspelled_field_with_default_returns_field() -> None:
    """Опечатка в поле с умолчанием: разбор прошёл бы, а читатель молча взял бы умолчание."""
    published = create_model("Published", display_name=(str, ...))
    consumed = create_model("Consumed", dispaly_name=(str | None, None))

    assert _find_mismatched_fields(published=published, consumed=consumed) == ["dispaly_name"]
