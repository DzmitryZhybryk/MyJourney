from typing import Final

from procrastinate import Blueprint

from app.auth.infra import auth_blueprint
from app.shared.infra.centrifugo.tasks import centrifugo_blueprint
from app.users.infra import users_blueprint

# Таски всех модулей: один список на API-процесс (он ставит задачи) и воркер (он их исполняет).
TASK_BLUEPRINTS: Final[tuple[Blueprint, ...]] = (auth_blueprint, users_blueprint, centrifugo_blueprint)
