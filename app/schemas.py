import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import Channel, RunStatus, TaskStatus


class TaskCreate(BaseModel):
    channel: Channel
    recipient: str = Field(min_length=1, max_length=512)
    subject: str | None = Field(default=None, max_length=512)
    message: str = Field(min_length=1)
    scheduled_at: datetime | None = None
    payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_channel_fields(self) -> "TaskCreate":
        if self.channel == Channel.email and not self.subject:
            raise ValueError("subject is required for email notifications")
        if self.scheduled_at and self.scheduled_at.tzinfo is None:
            raise ValueError("scheduled_at must include a timezone")
        return self

    @property
    def is_due(self) -> bool:
        return self.scheduled_at is None or self.scheduled_at <= datetime.now(timezone.utc)


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    attempt: int
    status: RunStatus
    worker_task_id: str | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    idempotency_key: str
    channel: Channel
    recipient: str
    subject: str | None
    message: str
    payload: dict
    status: TaskStatus
    scheduled_at: datetime | None
    attempt_count: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class TaskDetail(TaskRead):
    runs: list[RunRead]


class TaskList(BaseModel):
    items: list[TaskRead]
    total: int
    limit: int
    offset: int

