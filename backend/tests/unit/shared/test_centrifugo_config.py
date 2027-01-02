"""
Guard: конфиг Centrifugo не расходится с токеном бэкенда и не открывает подключение в обход токена.

Файл читает Centrifugo, а не бэкенд: ошибка в нём видна только отказом на живом подключении или подключением без
проверки токена.
"""

import json
from pathlib import Path
from typing import Final

import pytest

from app.shared.settings import JWTVerifierSettings
from app.shared.types import DictStrAny

# tests/unit/shared/<этот файл> → корень репозитория
_CONFIG_PATH: Final[Path] = Path(__file__).resolve().parents[4] / "ops" / "centrifugo" / "config.json"
_CONFIG: Final[DictStrAny] = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))


def _channel_sections(config: DictStrAny) -> tuple[tuple[str, DictStrAny], ...]:
    channel = config.get("channel", {})
    namespaces = tuple((namespace["name"], namespace) for namespace in channel.get("namespaces", ()))
    return (("without_namespace", channel.get("without_namespace", {})), *namespaces)


def _enabled_insecure_keys(*, node: object, path: str) -> tuple[str, ...]:
    if isinstance(node, list):
        children: dict[str, object] = {str(index): item for index, item in enumerate(node)}
    elif isinstance(node, dict):
        children = node
    else:
        return ()

    found: list[str] = []
    for key, value in children.items():
        key_path = f"{path}{key}"
        if "insecure" in key and value is True:
            found.append(key_path)

        found.extend(_enabled_insecure_keys(node=value, path=f"{key_path}."))

    return tuple(found)


def test_centrifugo_config_token_claims_equal_jwt_settings_defaults() -> None:
    """``issuer`` и ``audience`` совпадают с тем, что бэкенд пишет в access-токен."""
    token = _CONFIG["client"]["token"]

    assert token["issuer"] == JWTVerifierSettings.model_fields["JWT_ISSUER"].default
    assert token["audience"] == JWTVerifierSettings.model_fields["JWT_AUDIENCE"].default


@pytest.mark.parametrize(
    "options",
    [pytest.param(options, id=name) for name, options in _channel_sections(_CONFIG)],
)
def test_centrifugo_config_channel_section_forbids_subscribe_for_client(options: DictStrAny) -> None:
    """Ни каналы без namespace, ни один namespace не пускают подписку без токена подписки."""
    assert options.get("allow_subscribe_for_client") is not True


def test_centrifugo_config_namespace_is_among_checked_channel_sections() -> None:
    """Namespace из ``channel.namespaces`` попадает в проверку подписки наравне с каналами без namespace."""
    config = {"channel": {"namespaces": [{"name": "auth", "allow_subscribe_for_client": True}]}}

    assert dict(_channel_sections(config))["auth"] == {"name": "auth", "allow_subscribe_for_client": True}


def test_centrifugo_config_signals_namespace_is_limited_to_channel_user() -> None:
    """В ``signals`` пользователь без токена подписки подписывается только на свой канал ``signals:#<user_id>``."""
    signals = dict(_channel_sections(_CONFIG))["signals"]

    assert signals["allow_user_limited_channels"] is True


def test_centrifugo_config_admin_is_disabled() -> None:
    """Веб-админка Centrifugo не включена."""
    assert _CONFIG.get("admin", {}).get("enabled") is not True


def test_centrifugo_config_anonymous_connect_is_disabled() -> None:
    """Подключение без токена не включено."""
    assert _CONFIG.get("client", {}).get("allow_anonymous_connect_without_token") is not True


def test_centrifugo_config_insecure_switches_are_off() -> None:
    """Ни один ``insecure``-флаг не включён: каждый отключает проверку токена, ключа API или админки."""
    assert _enabled_insecure_keys(node=_CONFIG, path="") == ()


def test_centrifugo_config_insecure_switch_at_any_depth_is_found() -> None:
    """Включённый ``insecure``-флаг находится и во вложенных секциях, и в элементах списков."""
    config = {
        "client": {"insecure_skip_token_signature_verify": True, "token": {"insecure": False}},
        "channel": {"namespaces": [{"name": "auth", "insecure": True}]},
    }

    assert _enabled_insecure_keys(node=config, path="") == (
        "client.insecure_skip_token_signature_verify",
        "channel.namespaces.0.insecure",
    )
