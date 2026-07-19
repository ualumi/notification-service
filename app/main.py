import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import async_engine, get_session
from app.models import NotificationTask, TaskStatus
from app.schemas import TaskCreate, TaskDetail, TaskList, TaskRead
from app.security import require_api_key
from app.tasks import deliver_notification


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await async_engine.dispose()


app = FastAPI(
    title="Notification Service",
    version="0.1.0",
    lifespan=lifespan,
    dependencies=[Depends(require_api_key)],
)


@app.get("/health", include_in_schema=False, dependencies=[])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/tasks", response_model=TaskRead)
async def create_task(
    body: TaskCreate,
    response: Response,
    session: AsyncSession = Depends(get_session),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=255),
) -> NotificationTask:
    existing = await session.scalar(
        select(NotificationTask).where(NotificationTask.idempotency_key == idempotency_key)
    )
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing

    due = body.is_due
    task = NotificationTask(
        **body.model_dump(),
        idempotency_key=idempotency_key,
        status=TaskStatus.queued if due else TaskStatus.pending,
        queued_at=datetime.now(timezone.utc) if due else None,
    )
    session.add(task)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(NotificationTask).where(NotificationTask.idempotency_key == idempotency_key)
        )
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return existing
    await session.refresh(task)
    if due:
        deliver_notification.delay(str(task.id))
    response.status_code = status.HTTP_201_CREATED
    return task


@app.get("/api/v1/tasks", response_model=TaskList)
async def list_tasks(
    task_status: TaskStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> TaskList:
    filters = [NotificationTask.status == task_status] if task_status else []
    total = await session.scalar(select(func.count(NotificationTask.id)).where(*filters))
    items = list(
        await session.scalars(
            select(NotificationTask)
            .where(*filters)
            .order_by(NotificationTask.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return TaskList(items=items, total=total or 0, limit=limit, offset=offset)


@app.get("/api/v1/tasks/{task_id}", response_model=TaskDetail)
async def get_task(
    task_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> NotificationTask:
    task = await session.scalar(
        select(NotificationTask)
        .where(NotificationTask.id == task_id)
        .options(selectinload(NotificationTask.runs))
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.post("/api/v1/tasks/{task_id}/retry", response_model=TaskRead)
async def retry_failed_task(
    task_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> NotificationTask:
    task = await session.get(NotificationTask, task_id, with_for_update=True)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status != TaskStatus.failed:
        raise HTTPException(status_code=409, detail="Only failed tasks can be retried")
    task.status = TaskStatus.queued
    task.completed_at = None
    task.queued_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(task)
    deliver_notification.delay(str(task.id))
    return task


@app.delete("/api/v1/tasks/{task_id}", status_code=204)
async def cancel_task(task_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> None:
    task = await session.get(NotificationTask, task_id, with_for_update=True)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status not in {TaskStatus.pending, TaskStatus.queued, TaskStatus.retrying}:
        raise HTTPException(status_code=409, detail="Task can no longer be cancelled")
    task.status = TaskStatus.cancelled
    task.completed_at = datetime.now(timezone.utc)
    await session.commit()

