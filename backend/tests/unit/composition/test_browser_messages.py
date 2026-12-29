"""Таблица, забытая в списке сборки, ничего не ломает: её сообщения просто не доходят и копятся."""

from collections.abc import Callable
from types import ModuleType

from app.composition.browser_messages import OUTBOX_BROWSER_MESSAGE_MODELS
from app.shared.outbox.browser_messages.models import BaseOutboxBrowserMessageModel


def test_outbox_browser_message_models_include_every_outbox_table(
    import_app_modules: Callable[[str], tuple[ModuleType, ...]],
) -> None:
    """Сообщения браузеру из каждой таблицы outbox кто-то отправляет."""
    import_app_modules("*/infra/models/*.py")

    assert set(OUTBOX_BROWSER_MESSAGE_MODELS) == set(BaseOutboxBrowserMessageModel.__subclasses__())
