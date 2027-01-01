from app.composition.tasks import TASK_BLUEPRINTS


def test_task_blueprints_schedule_auth_cleanup_daily() -> None:
    """Чистка истёкших сессий, кодов и отправленных событий стоит в расписании воркера раз в сутки, в 03:00."""
    scheduled_tasks = {
        (periodic_task.task.name, periodic_task.cron)
        for blueprint in TASK_BLUEPRINTS
        for periodic_task in blueprint.periodic_registry.periodic_tasks.values()
    }

    assert {
        ("auth.delete_expired_sessions", "0 3 * * *"),
        ("auth.delete_expired_challenges", "0 3 * * *"),
        ("auth.delete_sent_outbox_events", "0 3 * * *"),
    } <= scheduled_tasks
