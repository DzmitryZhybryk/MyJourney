from typing import Final

from procrastinate import Blueprint

from app.auth.infra import auth_blueprint
from app.backoffice.infra import backoffice_blueprint
from app.shared.infra.centrifugo.tasks import centrifugo_blueprint

# Таски всех модулей: один список на API-процесс (он ставит задачи) и воркер (он их исполняет).
TASK_BLUEPRINTS: Final[tuple[Blueprint, ...]] = (auth_blueprint, backoffice_blueprint, centrifugo_blueprint)
