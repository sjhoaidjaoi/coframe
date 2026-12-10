"""Opt-in loopback task API for the configured local media scope."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from coframe_backend.config import Settings
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_service import TaskService
from coframe_contracts.task import TaskEvent, TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/media-tasks", tags=["media tasks"])


def _service(request: Request) -> TaskService:
    settings: Settings = request.app.state.settings
    if not settings.media_task_api_enabled or settings.app_env == "production":
        raise MediaError(code="TASK_API_DISABLED", message="Task API is disabled", status_code=403)
    host = request.url.hostname
    if host not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="TASK_API_LOCAL_ONLY", message="Task API requires a local host", status_code=403
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="TASK_API_ORIGIN_DENIED",
            message="Cross-origin task request denied",
            status_code=403,
        )
    return TaskService(settings, _local_engine(request))


@router.post("", response_model=TaskStatus, status_code=202)
async def submit_task(request: Request) -> TaskStatus:
    service = _service(request)
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise MediaError(
            code="TASK_JSON_REQUIRED", message="Submit an application/json body", status_code=415
        )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > service.settings.media_max_plan_bytes:
            raise MediaError(
                code="TASK_REQUEST_TOO_LARGE",
                message="Task request exceeds size limit",
                status_code=413,
            )
        data.extend(chunk)
    try:
        submission = TaskSubmission.model_validate_json(data)
    except ValidationError as exc:
        raise MediaError(
            code="TASK_REQUEST_INVALID",
            message="Task request does not match its contract",
            status_code=422,
        ) from exc
    return await run_in_threadpool(service.submit, submission)


@router.get("", response_model=list[TaskStatus])
def list_tasks(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000),
) -> list[TaskStatus]:
    return _service(request).queue.list_tasks(limit, offset)


@router.get("/{task_id}", response_model=TaskStatus)
def get_task(request: Request, task_id: UUID) -> TaskStatus:
    return _service(request).queue.get(task_id)


@router.get("/{task_id}/events", response_model=list[TaskEvent])
def events(
    request: Request,
    task_id: UUID,
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> list[TaskEvent]:
    return _service(request).queue.events(task_id, after, limit)


@router.post("/{task_id}/cancel", response_model=TaskStatus)
def cancel(request: Request, task_id: UUID) -> TaskStatus:
    return _service(request).queue.cancel(task_id)


@router.post("/{task_id}/retry", response_model=TaskStatus)
def retry(request: Request, task_id: UUID) -> TaskStatus:
    return _service(request).queue.retry_failed(task_id)


@router.get("/{task_id}/result", response_model=TaskStatus)
def result(request: Request, task_id: UUID) -> TaskStatus:
    return _service(request).result(task_id)
