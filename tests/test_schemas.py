from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models import Channel
from app.schemas import TaskCreate


def test_email_requires_subject() -> None:
    with pytest.raises(ValidationError):
        TaskCreate(channel=Channel.email, recipient="user@example.com", message="hello")


def test_naive_schedule_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskCreate(
            channel=Channel.telegram,
            recipient="42",
            message="hello",
            scheduled_at=datetime.now(),
        )


def test_future_task_is_not_due() -> None:
    task = TaskCreate(
        channel=Channel.telegram,
        recipient="42",
        message="hello",
        scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    assert task.is_due is False

