"""Opt-in loopback API for persisted Phase 03.6 multimodal analysis results."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from fastapi import APIRouter, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from coframe_backend.analysis.grants import AnalysisPurpose
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.analysis.service import AnalysisService
from coframe_backend.db.models import MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError
from coframe_contracts.analysis import (
    AnalysisRunDetail,
    AnalysisVersionSummary,
    AudioFingerprintEvidence,
    AudioStatus,
    FeatureBundle,
    FeatureBundleV2,
    KeyframePage,
    QualityPage,
    SemanticPage,
    ShotPage,
)
from coframe_contracts.task import TaskStatus, TaskSubmission

router = APIRouter(prefix="/api/v1/analysis", tags=["analysis"])


def _service(request: Request) -> AnalysisService:
    settings = request.app.state.settings
    if (
        not settings.analysis_enabled
        or not settings.analysis_api_enabled
        or settings.app_env == "production"
    ):
        raise MediaError(
            code="ANALYSIS_API_DISABLED",
            message="Analysis API is disabled",
            status_code=403,
        )
    host = request.url.hostname
    if host not in {"127.0.0.1", "::1", "localhost", "testserver"}:
        raise MediaError(
            code="ANALYSIS_API_LOCAL_ONLY",
            message="Analysis API requires a loopback host",
            status_code=403,
        )
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise MediaError(
            code="ANALYSIS_API_ORIGIN_DENIED",
            message="Cross-origin analysis request denied",
            status_code=403,
        )
    return AnalysisService(settings, _local_engine(request))


def _repository(request: Request) -> tuple[AnalysisRepository, AnalysisService, Session]:
    settings = request.app.state.settings
    service = _service(request)
    session = create_session_factory(service.engine)()
    scope_id = session.scalar(
        select(MediaScope.id).where(
            MediaScope.code == settings.resolved_media_scope_code,
            MediaScope.environment == settings.app_env,
        )
    )
    if scope_id is None:
        session.close()
        raise MediaError(
            code="ANALYSIS_SCOPE_NOT_FOUND",
            message="Analysis scope was not found",
            status_code=404,
        )
    return AnalysisRepository(session, scope_id, service.access), service, session


@router.post("/tasks", response_model=TaskStatus, status_code=202)
async def submit_analysis(request: Request) -> TaskStatus:
    service = _service(request)
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise MediaError(
            code="ANALYSIS_JSON_REQUIRED",
            message="Submit an application/json body",
            status_code=415,
        )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > service.settings.media_max_plan_bytes:
            raise MediaError(
                code="ANALYSIS_REQUEST_TOO_LARGE",
                message="Analysis request exceeds its size limit",
                status_code=413,
            )
        data.extend(chunk)
    try:
        submission = TaskSubmission.model_validate_json(data)
    except Exception as exc:
        raise MediaError(
            code="ANALYSIS_REQUEST_INVALID",
            message="Analysis request does not match its contract",
            status_code=422,
        ) from exc
    if submission.input.task_type != "MULTIMODAL_ANALYSIS":
        raise MediaError(
            code="ANALYSIS_REQUEST_INVALID",
            message="The analysis endpoint requires MULTIMODAL_ANALYSIS",
            status_code=422,
        )
    return await run_in_threadpool(service.submit, submission)


@router.get("/media/{asset_id}/versions", response_model=list[AnalysisVersionSummary])
def versions(
    request: Request,
    asset_id: UUID,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100_000),
) -> list[AnalysisVersionSummary]:
    repository, _service_value, session = _repository(request)
    try:
        return repository.list_runs(asset_id, limit, offset)[0]
    finally:
        session.close()


@router.get("/runs/{run_id}", response_model=AnalysisRunDetail)
def run_detail(request: Request, run_id: UUID) -> AnalysisRunDetail:
    repository, _service_value, session = _repository(request)
    try:
        return repository.detail(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/shots", response_model=ShotPage)
def shots(
    request: Request,
    run_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
) -> ShotPage:
    repository, _service_value, session = _repository(request)
    try:
        return repository.shots(run_id, limit, offset)
    finally:
        session.close()


@router.get("/runs/{run_id}/keyframes", response_model=KeyframePage)
def keyframes(
    request: Request,
    run_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
) -> KeyframePage:
    repository, _service_value, session = _repository(request)
    try:
        return repository.keyframes(run_id, limit, offset)
    finally:
        session.close()


@router.get("/runs/{run_id}/quality", response_model=QualityPage)
def quality(
    request: Request,
    run_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
) -> QualityPage:
    repository, _service_value, session = _repository(request)
    try:
        return repository.quality(run_id, limit, offset)
    finally:
        session.close()


@router.get("/runs/{run_id}/audio", response_model=AudioStatus)
def audio(request: Request, run_id: UUID) -> AudioStatus:
    repository, _service_value, session = _repository(request)
    try:
        return repository.audio(run_id)
    finally:
        session.close()


@router.get("/runs/{run_id}/semantics", response_model=SemanticPage)
def semantics(
    request: Request,
    run_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
) -> SemanticPage:
    repository, _service_value, session = _repository(request)
    try:
        return repository.semantics(run_id, limit, offset)
    finally:
        session.close()


@router.get("/runs/{run_id}/transcript", response_model=SemanticPage)
def transcript(
    request: Request,
    run_id: UUID,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
) -> SemanticPage:
    repository, _service_value, session = _repository(request)
    try:
        return repository.transcript(run_id, limit, offset)
    finally:
        session.close()


@router.get(
    "/runs/{run_id}/feature-bundle",
    response_model=FeatureBundleV2,
)
def feature_bundle(request: Request, run_id: UUID) -> FeatureBundleV2:
    repository, _service_value, session = _repository(request)
    try:
        return repository.feature_bundle(run_id)
    finally:
        session.close()


@router.get(
    "/runs/{run_id}/feature-bundle/v1",
    response_model=FeatureBundle,
)
def feature_bundle_v1(request: Request, run_id: UUID) -> FeatureBundle:
    repository, _service_value, session = _repository(request)
    try:
        return repository.feature_bundle_v1(run_id)
    finally:
        session.close()


@router.get(
    "/runs/{run_id}/audio/fingerprints",
    response_model=AudioFingerprintEvidence,
)
def audio_fingerprints(
    request: Request,
    run_id: UUID,
) -> AudioFingerprintEvidence:
    repository, _service_value, session = _repository(request)
    try:
        return repository.audio_fingerprints(run_id)
    finally:
        session.close()


@router.post("/media/{asset_id}/grants/{purpose}/revoke")
def revoke(
    request: Request,
    asset_id: UUID,
    purpose: str,
) -> dict[str, object]:
    service = _service(request)
    allowed = {
        "ORIGINAL_READ",
        "VISUAL_ANALYSIS",
        "AUDIO_FEATURE",
        "SEMANTIC_EMBEDDING",
        "ASR_TRANSCRIPT",
        "SUBJECT_LABEL",
        "EXPORT",
    }
    if purpose not in allowed:
        raise MediaError(
            code="ANALYSIS_PURPOSE_INVALID",
            message="Unknown analysis purpose",
            status_code=422,
        )
    return service.revoke(asset_id, cast(AnalysisPurpose, purpose))
