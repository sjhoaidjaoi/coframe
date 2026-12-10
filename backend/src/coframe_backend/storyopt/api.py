"""Opt-in loopback API for StoryOpt tasks and diagnostics."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from coframe_backend.db.models import MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.storyopt.repository import StoryOptRepository
from coframe_backend.storyopt.service import StoryOptService
from coframe_contracts.storyopt import StoryOptRunDetail
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/storyopt", tags=["storyopt"])


def _service(request: Request) -> StoryOptService:
    settings = request.app.state.settings
    if (
        not settings.storyopt_enabled
        or not settings.storyopt_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="STORYOPT_API_DISABLED",
            message="StoryOpt API is disabled",
            status_code=403,
        )
    if request.url.hostname not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="STORYOPT_API_LOCAL_ONLY",
            message="StoryOpt API requires loopback",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="STORYOPT_API_ORIGIN_DENIED",
            message="Cross-origin StoryOpt request denied",
            status_code=403,
        )
    return StoryOptService(settings, _local_engine(request))


def _repository(request: Request) -> tuple[StoryOptRepository, Session]:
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
            code="STORYOPT_SCOPE_NOT_FOUND",
            message="StoryOpt media scope is unavailable",
            status_code=404,
        )
    return StoryOptRepository(session, scope_id, service.access, service.settings), session


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_storyopt(request: Request) -> TaskStatus:
    service = _service(request)
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise MediaError(
            code="STORYOPT_JSON_REQUIRED",
            message="Submit an application/json body",
            status_code=415,
        )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > service.settings.media_max_plan_bytes:
            raise MediaError(
                code="STORYOPT_REQUEST_TOO_LARGE",
                message="StoryOpt request exceeds its size limit",
                status_code=413,
            )
        data.extend(chunk)
    try:
        submission = TaskSubmission.model_validate_json(data)
    except Exception as exc:
        raise MediaError(
            code="STORYOPT_REQUEST_INVALID",
            message="StoryOpt request does not match its contract",
            status_code=422,
        ) from exc
    if submission.input.task_type != "STORY_OPT":
        raise MediaError(
            code="STORYOPT_REQUEST_INVALID",
            message="The endpoint requires STORY_OPT",
            status_code=422,
        )
    return await run_in_threadpool(service.submit, submission)


@router.get("/runs/{run_id}", response_model=StoryOptRunDetail)
def storyopt_detail(request: Request, run_id: UUID) -> StoryOptRunDetail:
    repository, session = _repository(request)
    try:
        return repository.detail(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/timeline")
def storyopt_timeline(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return repository.timeline(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/clips")
def storyopt_clips(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return {
            "schema_version": "coframe.storyopt-clips/v1",
            "clips": repository.clips(run_id),
        }
    finally:
        session.close()


@router.get("/runs/{run_id}/reasons")
def storyopt_reasons(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return repository.reasons(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/unmet")
def storyopt_unmet(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return repository.unmet(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/visualization", response_class=HTMLResponse)
def storyopt_visualization(request: Request, run_id: UUID) -> HTMLResponse:
    repository, session = _repository(request)
    try:
        return HTMLResponse(repository.visualization_html(run_id))
    finally:
        session.close()
