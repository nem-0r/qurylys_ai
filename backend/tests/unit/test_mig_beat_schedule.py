from qurylys.jobs.celery_app import celery_app


def test_beat_schedules_sweeper_and_idempotency_purge() -> None:
    tasks = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
    assert {"qurylys.sweep_stuck_jobs", "qurylys.purge_idempotency_records"} <= tasks
    celery_app.loader.import_default_modules()
    assert "qurylys.purge_idempotency_records" in celery_app.tasks
