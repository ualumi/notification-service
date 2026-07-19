from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()
celery_app = Celery("notifications", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    beat_schedule={
        "dispatch-due-notifications": {
            "task": "notifications.dispatch_due",
            "schedule": 10.0,
        },
        "cleanup-results": {
            "task": "celery.backend_cleanup",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)
celery_app.autodiscover_tasks(["app"])

