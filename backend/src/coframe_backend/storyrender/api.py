"""Loopback-only Phase 07 Story render task and artifact API."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from coframe_backend.config import Settings
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_service import TaskService
from coframe_backend.storyrender.service import StoryRenderService
from coframe_contracts.story_render import (
    StoryRenderRunDetail,
    StoryRenderRunStatus,
    StoryRenderTaskInput,
)
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/story-render", tags=["story render"])


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    if (
        not settings.story_render_enabled
        or not settings.story_render_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="STORY_RENDER_API_DISABLED",
            message="Phase 07 Story render API is disabled",
            status_code=403,
        )
    if request.url.hostname not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="STORY_RENDER_API_LOCAL_ONLY",
            message="Phase 07 Story render API requires loopback",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="STORY_RENDER_API_ORIGIN_DENIED",
            message="Cross-origin Story render request denied",
            status_code=403,
        )
    return settings


def _service(request: Request) -> StoryRenderService:
    settings = _settings(request)
    return StoryRenderService(settings, _local_engine(request))


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_render(request: Request, body: StoryRenderTaskInput) -> TaskStatus:
    settings = _settings(request)
    submission = TaskSubmission(
        media_scope=settings.resolved_media_scope_code,
        input=body,
        max_retries=1,
    )
    service = TaskService(settings, _local_engine(request))
    return await run_in_threadpool(service.submit, submission)


@router.get("/runs/{render_id}", response_model=StoryRenderRunStatus)
def render_status(request: Request, render_id: UUID) -> StoryRenderRunStatus:
    return StoryRenderService(
        _settings(request),
        _local_engine(request),
    ).get(render_id)


@router.get("/runs/{render_id}/detail", response_model=StoryRenderRunDetail)
def render_detail(request: Request, render_id: UUID) -> StoryRenderRunDetail:
    return _service(request).detail(render_id)


@router.get("/runs/{render_id}/content")
def render_content(request: Request, render_id: UUID) -> FileResponse:
    _status, path = _service(request).content(render_id)
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"coframe-{render_id}.mp4",
    )
