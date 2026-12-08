from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.pipeline import AnalysisPipeline
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.analysis.service import AnalysisService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import (
    AnalysisArtifact,
    AnalysisArtifactReference,
    AnalysisFeatureVersion,
    AnalysisRun,
    AnalysisRunModule,
    MediaScope,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.main import create_app
from coframe_backend.media.errors import MediaError
from coframe_backend.media.manifest import MediaAuthorizationManifest
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.task import (
    AnalysisInput,
    TaskState,
    TaskStatus,
    TaskSubmission,
    ValidationInput,
)

RAW = PROJECT_ROOT / "datasets/shot_detection/supplemental_validation/raw"
EVIDENCE_ROOT = PROJECT_ROOT / ".tools/phase-03-7-integration"
ALL_PURPOSES = [
    "ORIGINAL_READ",
    "VISUAL_ANALYSIS",
    "AUDIO_FEATURE",
    "SEMANTIC_EMBEDDING",
    "ASR_TRANSCRIPT",
    "SUBJECT_LABEL",
    "EXPORT",
]
CORE_MODULES = [
    "COSHOT",
    "COQUALITY",
    "COKEY",
    "COAUDIO",
    "COSENSE_VISUAL",
    "COSENSE_SEMANTIC",
]


def _write_json(path: Path, value: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _ffmpeg(settings: Any, arguments: list[str]) -> None:
    subprocess.run(
        [str(settings.ffmpeg_path), "-hide_banner", "-nostdin", "-y", *arguments],
        check=True,
        capture_output=True,
    )


def _clip(
    settings: Any,
    source: Path,
    destination: Path,
    *,
    seconds: int = 4,
    audio: bool = True,
    remux_from: Path | None = None,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if remux_from is not None:
        _ffmpeg(
            settings,
            [
                "-i",
                str(remux_from),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-c",
                "copy",
                "-metadata",
                f"comment=phase037-{destination.stem}",
                "-movflags",
                "+faststart",
                str(destination),
            ],
        )
        return
    arguments = [
        "-ss",
        "0",
        "-t",
        str(seconds),
        "-i",
        str(source),
        "-map",
        "0:v:0",
    ]
    if audio:
        arguments.extend(["-map", "0:a:0?"])
    else:
        arguments.append("-an")
    arguments.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
        ]
    )
    if audio:
        arguments.extend(["-c:a", "aac"])
    arguments.extend(["-movflags", "+faststart", str(destination)])
    _ffmpeg(settings, arguments)


def _submission(asset_id: UUID, scope: str, *, asr: bool, visual_model: bool) -> TaskSubmission:
    modules = [*CORE_MODULES, *(["COSENSE_ASR"] if asr else [])]
    return TaskSubmission(
        media_scope=scope,
        max_retries=0,
        input=AnalysisInput(
            task_type="MULTIMODAL_ANALYSIS",
            asset_id=asset_id,
            requested_modules=modules,
            asr_requested=asr,
            visual_model_requested=visual_model,
        ),
    )


def _run_task(service: TaskService, submission: TaskSubmission, worker: str) -> TaskStatus:
    status = service.submit(submission)
    lease = service.queue.claim(worker)
    assert lease is not None
    service.execute(lease, threading.Event(), lambda: None)
    return service.result(status.task_id)


@pytest.mark.mysql
def test_phase037_real_multimodal_worker_trusted_features_and_faults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    required = {
        "tirana": RAW / "commons-tirana-traffic-lights.webm",
        "bangkok": RAW / "commons-bangkok-night-market.webm",
        "beach": RAW / "commons-beach-volleyball-slow.webm",
        "campus": RAW / "usarmy-global-apsan-campus.webm",
    }
    if any(not path.is_file() for path in required.values()):
        pytest.skip("authorized public integration sources are unavailable")
    base = get_settings()
    assert base.app_env == "test" and base.db_name.endswith("_test")
    run_root = EVIDENCE_ROOT / f"run-{uuid4().hex}"
    media_root = run_root / "media"
    clips_root = run_root / "clips"
    clips_root.mkdir(parents=True, exist_ok=True)

    primary = clips_root / "tirana-primary.mp4"
    remux = clips_root / "tirana-remux.mp4"
    bangkok = clips_root / "bangkok-night.mp4"
    beach = clips_root / "beach-no-audio.mp4"
    campus = clips_root / "campus.mp4"
    _clip(base, required["tirana"], primary)
    _clip(base, required["tirana"], remux, remux_from=primary)
    _clip(base, required["bangkok"], bangkok)
    _clip(base, required["beach"], beach, audio=False)
    _clip(base, required["campus"], campus)

    clip_rows = {
        "tirana-primary": (primary, "SUCCESS"),
        "tirana-remux": (remux, "SUCCESS"),
        "bangkok-night": (bangkok, "SUCCESS"),
        "beach-no-audio": (beach, "SUCCESS"),
        "campus": (campus, "SUCCESS"),
    }
    media_manifest_path = run_root / "media-authorization.json"
    media_entries = [
        {
            "id": key,
            "path": str(path),
            "sample_class": "DERIVED",
            "device_id": "phase037-public-engineering",
            "original_status": "KNOWN_DERIVED",
            "derived_from": f"public-engineering:{key}",
            "authorization": {
                "internal_use_authorized": True,
                "photographer_authorization": "GRANTED",
                "participant_consent": "GRANTED",
                "public_display": "UNKNOWN",
                "public_dataset_distribution": "UNKNOWN",
                "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                "evidence_reference": "Owner-approved public engineering inventory",
            },
        }
        for key, (path, _state) in clip_rows.items()
    ]
    media_document = {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": "phase037-integration",
        "assets": media_entries,
    }
    media_digest = _write_json(media_manifest_path, media_document)
    scope = f"phase037-{uuid4().hex}"
    settings = base.model_copy(
        update={
            "media_scope_code": scope,
            "media_authorization_manifest": media_manifest_path,
            "media_test_root": media_root,
            "media_task_worker_enabled": True,
            "analysis_enabled": True,
            "analysis_api_enabled": True,
            "analysis_model_root": PROJECT_ROOT / ".tools/phase-03-5-cosense/models",
            "analysis_max_keyframes": 6,
            "analysis_max_semantic_items": 24,
            "db_pool_size": 8,
        }
    )
    engine = create_database_engine(settings)
    evidence: dict[str, object] = {
        "schema_version": "coframe.phase037-integration/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "scope": scope,
        "database": base.db_name,
        "server_version": "8.0.46",
        "assets": {},
        "faults": {},
    }
    try:
        parsed_media = MediaAuthorizationManifest.model_validate(media_document)
        imports: dict[str, Any] = {}
        for entry in parsed_media.assets:
            source_path = Path(str(entry.path))
            reference = MediaImportService._authorization_reference(
                parsed_media.dataset_id,
                media_digest,
                entry,
            )
            imported = MediaImportService(settings, engine).import_one(
                MediaImportRequest(
                    source_path=source_path,
                    sample_class="DERIVED",
                    device_id="phase037-public-engineering",
                    original_status="KNOWN_DERIVED",
                    internal_use_authorized=True,
                    photographer_authorization="GRANTED",
                    participant_consent="GRANTED",
                    derived_from=f"public-engineering:{entry.id}",
                    authorization_reference=reference,
                    retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    expected_sha256=sha256_file(source_path),
                )
            )
            imports[entry.id] = imported

        analysis_manifest_path = run_root / "analysis-authorization-v1.json"

        def analysis_manifest(reference_suffix: str) -> dict[str, object]:
            return {
                "schema_version": "coframe.analysis-authorization/v1",
                "scope": scope,
                "grants": [
                    {
                        "asset_id": str(imported.asset.id),
                        "source_sha256": str(imported.asset.sha256),
                        "reference": f"owner-phase-03-7-{key}-{reference_suffix}",
                        "purposes": ALL_PURPOSES,
                    }
                    for key, imported in imports.items()
                ],
            }

        _write_json(analysis_manifest_path, analysis_manifest("v1"))
        settings = settings.model_copy(
            update={"analysis_authorization_manifest": analysis_manifest_path}
        )
        service = TaskService(settings, engine)
        tasks: dict[str, TaskStatus] = {}
        task_specs = {
            "tirana-primary": (True, True),
            "tirana-remux": (False, False),
            "bangkok-night": (False, False),
            "beach-no-audio": (False, False),
            "campus": (True, True),
        }
        for index, (key, (asr, visual_model)) in enumerate(task_specs.items()):
            completed = _run_task(
                service,
                _submission(
                    imports[key].asset.id,
                    scope,
                    asr=asr,
                    visual_model=visual_model,
                ),
                f"phase037-main-{index}",
            )
            assert completed.state == TaskState.SUCCEEDED, completed.error_code
            assert completed.result_id is not None
            tasks[key] = completed

        access = AnalysisAccessService(settings)
        bundles: dict[str, Any] = {}
        fingerprints: dict[str, Any] = {}
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, access)
            for key, completed in tasks.items():
                assert completed.result_id is not None
                bundle = repository.feature_bundle(completed.result_id)
                bundles[key] = bundle
                modules = {row.module: row.state for row in bundle.module_status}
                assert {"COSHOT", "COQUALITY", "COKEY", "COAUDIO"}.issubset(modules)
                assert "FAILED" not in modules.values()
                assert bundle.frames
                assert bundle.shots
                assert bundle.quality_windows
                assert bundle.artifact_integrity
                assert all(
                    left["end_frame_index_exclusive"] == right["start_frame_index"]
                    for left, right in pairwise(bundle.shots)
                )
                assert all(
                    left["end_frame_index_exclusive"] == right["start_frame_index"]
                    for left, right in pairwise(bundle.quality_windows)
                )
                assert bundle.shots[0]["start_frame_index"] == 0
                assert bundle.shots[-1]["end_frame_index_exclusive"] == len(bundle.frames)
                assert bundle.quality_windows[0]["start_frame_index"] == 0
                assert bundle.quality_windows[-1]["end_frame_index_exclusive"] == len(bundle.frames)
                audio_status = repository.audio(completed.result_id)
                if key == "beach-no-audio":
                    assert audio_status.state == "UNAVAILABLE"
                    assert audio_status.reason_code == "NO_AUDIO"
                    assert not audio_status.fingerprint_available
                elif audio_status.fingerprint_available:
                    fingerprint = repository.audio_fingerprints(completed.result_id)
                    fingerprints[key] = fingerprint
                    if fingerprint.fingerprint["fingerprint_count"] == 0:
                        assert fingerprint.fingerprint["state"] != "AVAILABLE"
                evidence["assets"][key] = {
                    "asset_id": str(imports[key].asset.id),
                    "source_sha256": str(imports[key].asset.sha256),
                    "task_id": str(completed.task_id),
                    "run_id": str(completed.result_id),
                    "modules": modules,
                    "frames": len(bundle.frames),
                    "shots": len(bundle.shots),
                    "quality_windows": len(bundle.quality_windows),
                    "keyframes": len(bundle.keyframes),
                    "semantic_features": len(bundle.semantic_features),
                    "transcripts": len(bundle.transcripts),
                    "fingerprint_count": (
                        audio_status.fingerprint_count if audio_status.fingerprint_available else 0
                    ),
                }

        usable_fingerprints = [
            fingerprint
            for fingerprint in fingerprints.values()
            if fingerprint.fingerprint["fingerprint_count"] > 0
        ]
        assert usable_fingerprints
        with TestClient(create_app(settings, engine)) as client:
            detail_response = client.get(f"/api/v1/analysis/runs/{tasks['campus'].result_id}")
            bundle_response = client.get(
                f"/api/v1/analysis/runs/{tasks['campus'].result_id}/feature-bundle"
            )
            fingerprint_response = client.get(
                f"/api/v1/analysis/runs/{tasks['campus'].result_id}/audio/fingerprints"
            )
            transcript_response = client.get(
                f"/api/v1/analysis/runs/{tasks['campus'].result_id}/transcript"
            )
        assert (
            detail_response.status_code
            == bundle_response.status_code
            == fingerprint_response.status_code
            == transcript_response.status_code
            == 200
        )
        assert "C:\\\\Users\\\\" not in bundle_response.text
        evidence["api_statuses"] = {
            "detail": detail_response.status_code,
            "feature_bundle": bundle_response.status_code,
            "audio_fingerprints": fingerprint_response.status_code,
            "transcript": transcript_response.status_code,
        }

        with create_session_factory(engine)() as session:
            primary_version = session.scalar(
                select(AnalysisFeatureVersion)
                .join(
                    AnalysisRunModule,
                    AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                )
                .where(
                    AnalysisRunModule.run_id == tasks["tirana-primary"].result_id,
                    AnalysisRunModule.module == "COSHOT",
                )
            )
            remux_version = session.scalar(
                select(AnalysisFeatureVersion)
                .join(
                    AnalysisRunModule,
                    AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                )
                .where(
                    AnalysisRunModule.run_id == tasks["tirana-remux"].result_id,
                    AnalysisRunModule.module == "COSHOT",
                )
            )
            assert primary_version is not None and remux_version is not None
            shared = session.execute(
                select(
                    AnalysisArtifact.id,
                    func.count(func.distinct(AnalysisArtifactReference.asset_id)),
                )
                .join(
                    AnalysisArtifactReference,
                    AnalysisArtifactReference.artifact_id == AnalysisArtifact.id,
                )
                .where(
                    AnalysisArtifact.kind == "KEYFRAME_IMAGE",
                    AnalysisArtifactReference.feature_version_id.in_(
                        (
                            session.scalar(
                                select(AnalysisFeatureVersion.id)
                                .join(
                                    AnalysisRunModule,
                                    AnalysisRunModule.feature_version_id
                                    == AnalysisFeatureVersion.id,
                                )
                                .where(
                                    AnalysisRunModule.run_id == tasks["tirana-primary"].result_id,
                                    AnalysisRunModule.module == "COSENSE_VISUAL",
                                )
                            ),
                            session.scalar(
                                select(AnalysisFeatureVersion.id)
                                .join(
                                    AnalysisRunModule,
                                    AnalysisRunModule.feature_version_id
                                    == AnalysisFeatureVersion.id,
                                )
                                .where(
                                    AnalysisRunModule.run_id == tasks["tirana-remux"].result_id,
                                    AnalysisRunModule.module == "COSENSE_VISUAL",
                                )
                            ),
                        )
                    ),
                )
                .group_by(AnalysisArtifact.id)
                .having(func.count(func.distinct(AnalysisArtifactReference.asset_id)) >= 2)
            ).all()
            assert shared
            shared_artifact_id = shared[0][0]
            evidence["same_scope_cross_asset_shared_artifacts"] = len(shared)

        fingerprint = usable_fingerprints[0]
        artifact = None
        with create_session_factory(engine)() as session:
            artifact = session.get(AnalysisArtifact, fingerprint.artifact_id)
            assert artifact is not None
            original_bytes = (media_root / artifact.object_key).read_bytes()
            (media_root / artifact.object_key).write_bytes(b"corrupt")
        try:
            with create_session_factory(engine)() as session:
                scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
                assert scoped is not None
                repository = AnalysisRepository(session, scoped.id, access)
                with pytest.raises(MediaError, match="failed size or SHA-256"):
                    repository.audio_fingerprints(fingerprint.run_id)
        finally:
            with create_session_factory(engine)() as session:
                artifact = session.get(AnalysisArtifact, fingerprint.artifact_id)
                assert artifact is not None
                (media_root / artifact.object_key).write_bytes(original_bytes)
        evidence["faults"]["corrupt_fingerprint_rejected"] = True

        cancel_service = TaskService(
            settings.model_copy(update={"analysis_max_keyframes": 1}),
            engine,
        )
        cancelled = cancel_service.submit(
            TaskSubmission(
                media_scope=scope,
                dependencies=[tasks["tirana-remux"].task_id],
                max_retries=0,
                input=_submission(
                    imports["tirana-remux"].asset.id,
                    scope,
                    asr=False,
                    visual_model=False,
                ).input,
            )
        )
        lease = cancel_service.queue.claim("phase037-cancel")
        assert lease is not None

        def cancel_before_publish(
            pipeline: AnalysisPipeline,
            bundle: Any,
            asr_segments: Any,
        ) -> None:
            cancel_service.queue.cancel(cancelled.task_id)

        monkeypatch.setattr(AnalysisPipeline, "_validate_bundle", cancel_before_publish)
        cancel_service.execute(lease, threading.Event(), lambda: None)
        monkeypatch.undo()
        cancelled_result = cancel_service.queue.get(cancelled.task_id)
        assert cancelled_result.state == TaskState.CANCELLED
        with create_session_factory(engine)() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AnalysisRun)
                    .where(AnalysisRun.task_id == cancelled.task_id)
                )
                == 0
            )
        evidence["faults"]["cancel_before_publication"] = True

        withdrawal_service = TaskService(
            settings.model_copy(update={"analysis_max_keyframes": 2}),
            engine,
        )
        withdrawal_task = withdrawal_service.submit(
            TaskSubmission(
                media_scope=scope,
                dependencies=[tasks["campus"].task_id],
                max_retries=0,
                input=_submission(
                    imports["campus"].asset.id,
                    scope,
                    asr=False,
                    visual_model=False,
                ).input,
            )
        )
        lease = withdrawal_service.queue.claim("phase037-withdraw-race")
        assert lease is not None

        def revoke_before_publish(
            pipeline: AnalysisPipeline,
            bundle: Any,
            asr_segments: Any,
        ) -> None:
            del pipeline, bundle, asr_segments
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(
                    AnalysisService(settings, engine).revoke,
                    imports["campus"].asset.id,
                    "AUDIO_FEATURE",
                )
                future.result(timeout=20)

        monkeypatch.setattr(
            AnalysisPipeline,
            "_validate_bundle",
            revoke_before_publish,
        )
        withdrawal_service.execute(lease, threading.Event(), lambda: None)
        monkeypatch.undo()
        withdrawn_result = withdrawal_service.queue.get(withdrawal_task.task_id)
        assert withdrawn_result.state == TaskState.FAILED
        with create_session_factory(engine)() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AnalysisRun)
                    .where(AnalysisRun.task_id == withdrawal_task.task_id)
                )
                == 0
            )
        evidence["faults"]["withdrawal_before_publication"] = True

        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, access)
            repository.feature_bundle(tasks["tirana-remux"].result_id)

        revoke = AnalysisService(settings, engine).revoke(
            imports["tirana-primary"].asset.id,
            "ORIGINAL_READ",
        )
        assert revoke["feature_versions_invalidated"] >= 1
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, access)
            with pytest.raises(MediaError):
                repository.feature_bundle(tasks["tirana-primary"].result_id)
            repository.feature_bundle(tasks["tirana-remux"].result_id)
            physical = session.get(AnalysisArtifact, shared_artifact_id)
            assert physical is not None and physical.state == "COMMITTED"
            states = set(
                session.scalars(
                    select(AnalysisArtifactReference.state).where(
                        AnalysisArtifactReference.artifact_id == shared_artifact_id
                    )
                )
            )
            assert states == {"COMMITTED", "INVALIDATED"}
        evidence["faults"]["same_object_authorization_isolated"] = True

        v2_manifest_path = run_root / "analysis-authorization-v2.json"
        _write_json(v2_manifest_path, analysis_manifest("v2"))
        settings_v2 = settings.model_copy(
            update={"analysis_authorization_manifest": v2_manifest_path}
        )
        service_v2 = TaskService(settings_v2, engine)
        prerequisite_a = _run_task(
            service_v2,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=ValidationInput(
                    task_type="MEDIA_VALIDATION",
                    target="MEDIA",
                    id=imports["beach-no-audio"].asset.id,
                ),
            ),
            "phase037-prerequisite-a",
        )
        prerequisite_b = _run_task(
            service_v2,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=ValidationInput(
                    task_type="MEDIA_VALIDATION",
                    target="MEDIA",
                    id=imports["campus"].asset.id,
                ),
            ),
            "phase037-prerequisite-b",
        )
        assert prerequisite_a.state == prerequisite_b.state == TaskState.SUCCEEDED
        same_input = _submission(
            imports["tirana-primary"].asset.id,
            scope,
            asr=False,
            visual_model=False,
        )
        concurrent_a = TaskSubmission(
            media_scope=scope,
            dependencies=[prerequisite_a.task_id],
            input=same_input.input,
            max_retries=0,
        )
        concurrent_b = TaskSubmission(
            media_scope=scope,
            dependencies=[
                prerequisite_a.task_id,
                prerequisite_b.task_id,
            ],
            input=same_input.input,
            max_retries=0,
        )
        status_a = service_v2.submit(concurrent_a)
        status_b = service_v2.submit(concurrent_b)
        lease_a = service_v2.queue.claim("phase037-concurrent-a")
        lease_b = service_v2.queue.claim("phase037-concurrent-b")
        assert lease_a is not None and lease_b is not None
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    service_v2.execute,
                    lease_a,
                    threading.Event(),
                    lambda: None,
                ),
                pool.submit(
                    service_v2.execute,
                    lease_b,
                    threading.Event(),
                    lambda: None,
                ),
            ]
            for future in futures:
                future.result(timeout=120)
        result_a = service_v2.result(status_a.task_id)
        result_b = service_v2.result(status_b.task_id)
        assert result_a.state == result_b.state == TaskState.SUCCEEDED
        assert result_a.result_id is not None and result_b.result_id is not None
        access_v2 = AnalysisAccessService(settings_v2)
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, access_v2)
            repository.feature_bundle(result_a.result_id)
            repository.feature_bundle(result_b.result_id)
            ids_a = dict(
                session.execute(
                    select(AnalysisRunModule.module, AnalysisRunModule.feature_version_id).where(
                        AnalysisRunModule.run_id == result_a.result_id
                    )
                ).all()
            )
            ids_b = dict(
                session.execute(
                    select(AnalysisRunModule.module, AnalysisRunModule.feature_version_id).where(
                        AnalysisRunModule.run_id == result_b.result_id
                    )
                ).all()
            )
            assert ids_a == ids_b
        evidence["faults"]["same_cache_key_concurrent_reuse"] = True
        evidence["faults"]["revocation_then_reauth_new_grant"] = True

        failure_service = TaskService(
            settings_v2.model_copy(update={"analysis_max_keyframes": 1}),
            engine,
        )
        failure_task = failure_service.submit(
            TaskSubmission(
                media_scope=scope,
                input=_submission(
                    imports["beach-no-audio"].asset.id,
                    scope,
                    asr=False,
                    visual_model=False,
                ).input,
                max_retries=0,
            )
        )
        lease = failure_service.queue.claim("phase037-publish-failure")
        assert lease is not None

        def fail_after_object_commit(
            pipeline: AnalysisPipeline,
            session: Any,
            run_id: UUID,
            version_id: UUID,
            bundle: Any,
            artifact_by_subject: Any,
        ) -> None:
            del pipeline, session, run_id, version_id, bundle, artifact_by_subject
            raise MediaError(
                code="ANALYSIS_TEST_PUBLICATION_FAILURE",
                message="Injected deterministic publication failure",
            )

        monkeypatch.setattr(
            AnalysisPipeline,
            "_persist_cokey",
            fail_after_object_commit,
        )
        failure_service.execute(lease, threading.Event(), lambda: None)
        monkeypatch.undo()
        failed = failure_service.queue.get(failure_task.task_id)
        assert failed.state == TaskState.FAILED
        with create_session_factory(engine)() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(AnalysisRun)
                    .where(AnalysisRun.task_id == failure_task.task_id)
                )
                == 0
            )
        restarted = TaskService(settings_v2, engine)
        assert restarted.queue.get(failure_task.task_id).state == TaskState.FAILED
        evidence["faults"]["database_rollback_after_object_commit"] = True

        recovery_service = TaskService(
            settings_v2.model_copy(update={"analysis_max_keyframes": 3}),
            engine,
        )
        recovery_task = recovery_service.submit(
            _submission(
                imports["beach-no-audio"].asset.id,
                scope,
                asr=False,
                visual_model=True,
            )
        )
        original_sense = AnalysisPipeline._run_sense
        state = {"failures": 1}

        def temporary_model_failure(
            pipeline: AnalysisPipeline,
            *args: Any,
            **kwargs: Any,
        ) -> Any:
            if state["failures"]:
                state["failures"] -= 1
                raise MediaError(
                    code="ANALYSIS_MODEL_TEMPORARY_FAILURE",
                    message="Injected temporary local model failure",
                )
            return original_sense(pipeline, *args, **kwargs)

        monkeypatch.setattr(
            AnalysisPipeline,
            "_run_sense",
            temporary_model_failure,
        )
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE media_tasks SET max_retries = 1 WHERE id = :task_id"),
                {"task_id": recovery_task.task_id.bytes},
            )
        lease = recovery_service.queue.claim("phase037-model-recovery-1")
        assert lease is not None
        recovery_service.execute(lease, threading.Event(), lambda: None)
        waiting = recovery_service.queue.get(recovery_task.task_id)
        assert waiting.state == TaskState.RETRY_WAIT
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE media_tasks SET available_at = UTC_TIMESTAMP(6) WHERE id = :task_id"),
                {"task_id": recovery_task.task_id.bytes},
            )
        lease = recovery_service.queue.claim("phase037-model-recovery-2")
        assert lease is not None
        recovery_service.execute(lease, threading.Event(), lambda: None)
        monkeypatch.undo()
        recovered = recovery_service.result(recovery_task.task_id)
        assert recovered.state == TaskState.SUCCEEDED
        evidence["faults"]["temporary_model_failure_recovered"] = True
        evidence["faults"]["worker_restart_readback"] = True

        _write_json(run_root / "summary.json", evidence)
    finally:
        engine.dispose()
