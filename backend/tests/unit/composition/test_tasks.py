from app.composition.events import OUTBOX_EVENT_MODELS
from app.composition.tasks import TASK_BLUEPRINTS


def _scheduled_tasks() -> set[tuple[str, str]]:
    return {
        (periodic_task.task.name, periodic_task.cron)
        for blueprint in TASK_BLUEPRINTS
        for periodic_task in blueprint.periodic_registry.periodic_tasks.values()
    }


def test_task_blueprints_schedule_auth_cleanup_daily() -> None:
    """Чистка истёкших сессий и кодов стоит в расписании воркера раз в сутки, в 03:00."""
    assert {
        ("auth.delete_expired_sessions", "0 3 * * *"),
        ("auth.delete_expired_challenges", "0 3 * * *"),
    } <= _scheduled_tasks()


def test_task_blueprints_schedule_cleanup_of_every_event_outbox() -> None:
    """У каждой таблицы событий есть своя чистка в расписании воркера: без неё таблица росла бы вечно."""
    expected_tasks = {
        (f"{model.metadata.schema}.delete_sent_outbox_events", "0 3 * * *") for model in OUTBOX_EVENT_MODELS
    }

    assert expected_tasks
    assert expected_tasks <= _scheduled_tasks()
