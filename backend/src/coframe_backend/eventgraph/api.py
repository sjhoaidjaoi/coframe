"""Opt-in loopback API for authorized EventGraph tasks and reads."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from coframe_backend.db.models import MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.eventgraph.repository import EventGraphRepository
from coframe_backend.eventgraph.service import EventGraphService
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_contracts.eventgraph import EventGraphRunDetail
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/eventgraph", tags=["eventgraph"])


def _service(request: Request) -> EventGraphService:
    settings = request.app.state.settings
    if (
        not settings.eventgraph_enabled
        or not settings.eventgraph_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="EVENTGRAPH_API_DISABLED",
            message="EventGraph API is disabled",
            status_code=403,
        )
    if request.url.hostname not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="EVENTGRAPH_API_LOCAL_ONLY",
            message="EventGraph API requires loopback",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="EVENTGRAPH_API_ORIGIN_DENIED",
            message="Cross-origin EventGraph request denied",
            status_code=403,
        )
    return EventGraphService(settings, _local_engine(request))


def _repository(request: Request) -> tuple[EventGraphRepository, Session]:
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
            code="EVENTGRAPH_SCOPE_NOT_FOUND",
            message="EventGraph media scope is unavailable",
            status_code=404,
        )
    return EventGraphRepository(session, scope_id, service.access), session


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_eventgraph(request: Request) -> TaskStatus:
    service = _service(request)
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise MediaError(
            code="EVENTGRAPH_JSON_REQUIRED",
            message="Submit an application/json body",
            status_code=415,
        )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > service.settings.media_max_plan_bytes:
            raise MediaError(
                code="EVENTGRAPH_REQUEST_TOO_LARGE",
                message="EventGraph request exceeds its size limit",
                status_code=413,
            )
        data.extend(chunk)
    try:
        submission = TaskSubmission.model_validate_json(data)
    except Exception as exc:
        raise MediaError(
            code="EVENTGRAPH_REQUEST_INVALID",
            message="EventGraph request does not match its contract",
            status_code=422,
        ) from exc
    if submission.input.task_type != "EVENT_GRAPH":
        raise MediaError(
            code="EVENTGRAPH_REQUEST_INVALID",
            message="The endpoint requires EVENT_GRAPH",
            status_code=422,
        )
    return await run_in_threadpool(service.submit, submission)


@router.get("/runs/{run_id}", response_model=EventGraphRunDetail)
def eventgraph_detail(request: Request, run_id: UUID) -> EventGraphRunDetail:
    repository, session = _repository(request)
    try:
        return repository.detail(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/events")
def eventgraph_events(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return {
            "schema_version": "coframe.eventgraph-events/v1",
            "events": repository.events(run_id),
        }
    finally:
        session.close()


@router.get("/runs/{run_id}/graph")
def eventgraph_graph(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return repository.graph(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/assets")
def eventgraph_assets(request: Request, run_id: UUID) -> dict[str, object]:
    repository, session = _repository(request)
    try:
        return {
            "schema_version": "coframe.eventgraph-assets/v1",
            "assets": repository.assets(run_id),
        }
    finally:
        session.close()


@router.get("/runs/{run_id}/visualization", response_class=HTMLResponse)
def eventgraph_visualization(request: Request, run_id: UUID) -> HTMLResponse:
    repository, session = _repository(request)
    try:
        return HTMLResponse(repository.visualization_html(run_id))
    finally:
        session.close()
