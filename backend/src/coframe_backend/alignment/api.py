"""Opt-in loopback API for authorized CoAlign tasks and results."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from coframe_backend.alignment.repository import AlignmentRepository
from coframe_backend.alignment.service import AlignmentService
from coframe_backend.db.models import MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_contracts.alignment import AlignmentRunDetail
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/alignment", tags=["alignment"])


def _service(request: Request) -> AlignmentService:
    settings = request.app.state.settings
    if (
        not settings.alignment_enabled
        or not settings.alignment_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="ALIGNMENT_API_DISABLED",
            message="Alignment API is disabled",
            status_code=403,
        )
    if request.url.hostname not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="ALIGNMENT_API_LOCAL_ONLY",
            message="Alignment API requires loopback",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="ALIGNMENT_API_ORIGIN_DENIED",
            message="Cross-origin alignment request denied",
            status_code=403,
        )
    return AlignmentService(settings, _local_engine(request))


def _repository(request: Request) -> tuple[AlignmentRepository, Session]:
    service = _service(request)
    session = create_session_factory(service.engine)()
    scope_id = session.scalar(
        select(MediaScope.id).where(
            MediaScope.code == service.settings.resolved_media_scope_code,
            MediaScope.environment == service.settings.app_env,
        )
    )
    if scope_id is None:
        session.close()
        raise MediaError(
            code="ALIGNMENT_SCOPE_NOT_FOUND",
            message="Alignment media scope is unavailable",
            status_code=404,
        )
    return AlignmentRepository(session, scope_id, service.access), session


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_alignment(request: Request) -> TaskStatus:
    service = _service(request)
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise MediaError(
            code="ALIGNMENT_JSON_REQUIRED",
            message="Submit an application/json body",
            status_code=415,
        )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > service.settings.media_max_plan_bytes:
            raise MediaError(
                code="ALIGNMENT_REQUEST_TOO_LARGE",
                message="Alignment request exceeds its size limit",
                status_code=413,
            )
        data.extend(chunk)
    try:
        submission = TaskSubmission.model_validate_json(data)
    except Exception as exc:
        raise MediaError(
            code="ALIGNMENT_REQUEST_INVALID",
            message="Alignment request does not match its contract",
            status_code=422,
        ) from exc
    if submission.input.task_type != "CROSS_DEVICE_ALIGNMENT":
        raise MediaError(
            code="ALIGNMENT_REQUEST_INVALID",
            message="The endpoint requires CROSS_DEVICE_ALIGNMENT",
            status_code=422,
        )
    return await run_in_threadpool(service.submit, submission)


@router.get("/runs/{run_id}", response_model=AlignmentRunDetail)
def alignment_detail(request: Request, run_id: UUID) -> AlignmentRunDetail:
    repository, session = _repository(request)
    try:
        return repository.detail(run_id)
    finally:
        session.close()
