import uuid
from datetime import datetime, timedelta, timezone

from celery import Task
from sqlalchemy import or_, select

from app.celery_app import celery_app
from app.config import get_settings
from app.database import SyncSessionLocal
from app.models import DeadLetter, NotificationTask, RunStatus, TaskRun, TaskStatus
from app.notifications import send_notification


@celery_app.task(name="notifications.dispatch_due")
def dispatch_due() -> int:
    """Claim due rows and recover jobs whose broker publication was lost."""
    now = datetime.now(timezone.utc)
    stale = now - timedelta(minutes=1)
    with SyncSessionLocal.begin() as session:
        tasks = list(
            session.scalars(
                select(NotificationTask)
                .where(
                    or_(
                        (
                            (NotificationTask.status == TaskStatus.pending)
                            & (NotificationTask.scheduled_at <= now)
                        ),
                        (
                            (NotificationTask.status == TaskStatus.queued)
                            & (NotificationTask.queued_at <= stale)
                        ),
                    )
                )
                .with_for_update(skip_locked=True)
                .limit(100)
            )
        )
        ids = [str(task.id) for task in tasks]
        for task in tasks:
            task.status = TaskStatus.queued
            task.queued_at = now
    for task_id in ids:
        deliver_notification.delay(task_id)
    return len(ids)


@celery_app.task(
    bind=True,
    name="notifications.deliver",
    max_retries=get_settings().max_retries,
    acks_late=True,
)
def deliver_notification(self: Task, task_id: str) -> str:
    task_uuid = uuid.UUID(task_id)
    now = datetime.now(timezone.utc)
    with SyncSessionLocal.begin() as session:
        task = session.get(NotificationTask, task_uuid, with_for_update=True)
        if task is None:
            return "missing"
        # Terminal state makes redelivery after worker/broker failure harmless.
        if task.status in {TaskStatus.succeeded, TaskStatus.cancelled, TaskStatus.failed}:
            return task.status.value
        if task.status == TaskStatus.running:
            return "already_running"
        task.attempt_count += 1
        task.status = TaskStatus.running
        run = TaskRun(
            task_id=task.id,
            attempt=task.attempt_count,
            status=RunStatus.running,
            worker_task_id=self.request.id,
        )
        session.add(run)
        session.flush()
        run_id = run.id

    try:
        with SyncSessionLocal() as session:
            task = session.get(NotificationTask, task_uuid)
            if task is None:
                return "missing"
            send_notification(task)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"[:4000]
        retries = self.request.retries
        exhausted = retries >= self.max_retries
        with SyncSessionLocal.begin() as session:
            task = session.get(NotificationTask, task_uuid, with_for_update=True)
            run = session.get(TaskRun, run_id)
            if task is None or run is None:
                raise
            run.error = error
            run.finished_at = datetime.now(timezone.utc)
            task.last_error = error
            if exhausted:
                run.status = RunStatus.failed
                task.status = TaskStatus.failed
                task.completed_at = run.finished_at
                session.add(
                    DeadLetter(
                        task_id=task.id,
                        reason=error,
                        payload={
                            "channel": task.channel.value,
                            "recipient": task.recipient,
                            "subject": task.subject,
                            "message": task.message,
                            "payload": task.payload,
                        },
                    )
                )
            else:
                run.status = RunStatus.retrying
                task.status = TaskStatus.retrying
        if exhausted:
            return "failed"
        countdown = get_settings().retry_base_seconds * (2**retries)
        raise self.retry(exc=exc, countdown=countdown)

    with SyncSessionLocal.begin() as session:
        task = session.get(NotificationTask, task_uuid, with_for_update=True)
        run = session.get(TaskRun, run_id)
        if task is not None and run is not None:
            run.status = RunStatus.succeeded
            run.finished_at = now = datetime.now(timezone.utc)
            task.status = TaskStatus.succeeded
            task.completed_at = now
            task.last_error = None
    return "succeeded"
