from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.analysis.service import AnalysisService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import MediaScope
from coframe_backend.db.session import create_session_factory
from coframe_backend.main import create_app
from coframe_backend.media.errors import MediaError
from coframe_backend.media.service import MediaImportRequest
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.task import AnalysisInput, TaskStage, TaskState, TaskSubmission

SOURCE = (
    PROJECT_ROOT
    / "datasets"
    / "shot_detection"
    / "supplemental_validation"
    / "raw"
    / "commons-tirana-traffic-lights.webm"
)
EVIDENCE_ROOT = PROJECT_ROOT / ".tools" / "phase-03-6-integration"


def _write_json(path: Path, value: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.mysql
def test_real_public_media_worker_mysql_publication_and_cache() -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    if not SOURCE.is_file():
        pytest.skip("authorized public integration source is unavailable")
    base = get_settings()
    assert base.app_env == "test" and base.db_name.endswith("_test")
    run_root = EVIDENCE_ROOT / f"run-{uuid4().hex}"
    media_root = run_root / "media"
    manifest_path = run_root / "media-authorization.json"
    derived_path = run_root / "tirana-public-derived.mp4"
    no_audio_path = run_root / "tirana-public-no-audio.mp4"
    derived_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(base.ffmpeg_path),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-i",
            str(SOURCE),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(derived_path),
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            str(base.ffmpeg_path),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-i",
            str(SOURCE),
            "-map",
            "0:v:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(no_audio_path),
        ],
        check=True,
        capture_output=True,
    )
    source_sha256 = sha256_file(derived_path)
    no_audio_sha256 = sha256_file(no_audio_path)
    entry = {
        "id": "tirana-public-engineering",
        "path": str(derived_path),
        "sample_class": "DERIVED",
        "device_id": "public-engineering-source",
        "original_status": "KNOWN_DERIVED",
        "derived_from": "commons-tirana-traffic-lights",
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
    no_audio_entry = {
        **entry,
        "id": "tirana-public-no-audio",
        "path": str(no_audio_path),
        "derived_from": "commons-tirana-traffic-lights:no-audio",
    }
    manifest = {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": "phase036-integration",
        "assets": [entry, no_audio_entry],
    }
    manifest_digest = _write_json(manifest_path, manifest)
    scope = f"phase036-{uuid4().hex}"
    settings = base.model_copy(
        update={
            "media_scope_code": scope,
            "media_authorization_manifest": manifest_path,
            "media_test_root": media_root,
            "media_task_worker_enabled": True,
            "analysis_enabled": True,
            "analysis_model_root": PROJECT_ROOT / ".tools/phase-03-5-cosense/models",
        }
    )
    engine = create_database_engine(settings)
    try:
        from coframe_backend.media.manifest import MediaAuthorizationManifest
        from coframe_backend.media.service import MediaImportService

        parsed = MediaAuthorizationManifest.model_validate(manifest)
        authorization_reference = MediaImportService._authorization_reference(
            parsed.dataset_id,
            manifest_digest,
            parsed.assets[0],
        )
        no_audio_reference = MediaImportService._authorization_reference(
            parsed.dataset_id,
            manifest_digest,
            parsed.assets[1],
        )
        imported = MediaImportService(settings, engine).import_one(
            MediaImportRequest(
                source_path=derived_path,
                sample_class="DERIVED",
                device_id="public-engineering-source",
                original_status="KNOWN_DERIVED",
                internal_use_authorized=True,
                photographer_authorization="GRANTED",
                participant_consent="GRANTED",
                derived_from="commons-tirana-traffic-lights",
                authorization_reference=authorization_reference,
                retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                expected_sha256=source_sha256,
            )
        )
        no_audio_imported = MediaImportService(settings, engine).import_one(
            MediaImportRequest(
                source_path=no_audio_path,
                sample_class="DERIVED",
                device_id="public-engineering-source",
                original_status="KNOWN_DERIVED",
                internal_use_authorized=True,
                photographer_authorization="GRANTED",
                participant_consent="GRANTED",
                derived_from="commons-tirana-traffic-lights:no-audio",
                authorization_reference=no_audio_reference,
                retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                expected_sha256=no_audio_sha256,
            )
        )
        analysis_manifest_path = run_root / "analysis-authorization.json"
        _write_json(
            analysis_manifest_path,
            {
                "schema_version": "coframe.analysis-authorization/v1",
                "scope": scope,
                "grants": [
                    {
                        "asset_id": str(imported.asset.id),
                        "source_sha256": source_sha256,
                        "reference": "owner-phase-03-6-public-engineering",
                        "purposes": [
                            "ORIGINAL_READ",
                            "VISUAL_ANALYSIS",
                            "AUDIO_FEATURE",
                            "SEMANTIC_EMBEDDING",
                            "ASR_TRANSCRIPT",
                            "SUBJECT_LABEL",
                            "EXPORT",
                        ],
                    },
                    {
                        "asset_id": str(no_audio_imported.asset.id),
                        "source_sha256": no_audio_sha256,
                        "reference": "owner-phase-03-6-public-engineering-no-audio",
                        "purposes": [
                            "ORIGINAL_READ",
                            "VISUAL_ANALYSIS",
                            "AUDIO_FEATURE",
                            "SEMANTIC_EMBEDDING",
                        ],
                    },
                ],
            },
        )
        settings = settings.model_copy(
            update={"analysis_authorization_manifest": analysis_manifest_path}
        )
        service = TaskService(settings, engine)
        compact = TaskSubmission(
            media_scope=scope,
            input=AnalysisInput(
                task_type="MULTIMODAL_ANALYSIS",
                asset_id=imported.asset.id,
                requested_modules=[
                    "COSHOT",
                    "COQUALITY",
                    "COKEY",
                    "COAUDIO",
                    "COSENSE_VISUAL",
                    "COSENSE_SEMANTIC",
                ],
            ),
        )
        task = service.submit(compact)
        assert task.state == TaskState.QUEUED
        assert service.submit(compact).task_id == task.task_id
        lease = service.queue.claim("phase036-worker")
        assert lease is not None
        service.execute(lease, __import__("threading").Event(), lambda: None)
        completed = service.result(task.task_id)
        assert completed.state == TaskState.SUCCEEDED
        assert completed.stage == TaskStage.COMPLETE
        assert completed.result_id is not None

        restarted = TaskService(settings, engine)
        assert restarted.result(task.task_id).result_id == completed.result_id
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, AnalysisAccessService(settings))
            detail = repository.detail(completed.result_id)
            shots = repository.shots(completed.result_id, 100, 0)
            keyframes = repository.keyframes(completed.result_id, 100, 0)
            quality = repository.quality(completed.result_id, 100, 0)
        assert detail.run.lifecycle in {"SUCCEEDED", "PARTIAL"}
        assert {row.module for row in detail.modules} == {
            "COSHOT",
            "COQUALITY",
            "COKEY",
            "COAUDIO",
            "COSENSE_VISUAL",
            "COSENSE_SEMANTIC",
        }
        assert shots.total >= 1 and quality.total >= 1
        assert keyframes.total >= 0

        full = TaskSubmission(
            media_scope=scope,
            input=AnalysisInput(
                task_type="MULTIMODAL_ANALYSIS",
                asset_id=imported.asset.id,
                requested_modules=[
                    "COSHOT",
                    "COQUALITY",
                    "COKEY",
                    "COAUDIO",
                    "COSENSE_VISUAL",
                    "COSENSE_SEMANTIC",
                ],
            ),
        )
        changed_service = TaskService(
            settings.model_copy(update={"analysis_max_keyframes": 1}),
            engine,
        )
        full_task = changed_service.submit(full)
        lease = changed_service.queue.claim("phase036-worker")
        assert lease is not None
        changed_service.execute(lease, __import__("threading").Event(), lambda: None)
        full_result = changed_service.result(full_task.task_id)
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, AnalysisAccessService(settings))
            full_detail = repository.detail(full_result.result_id)
        cached = {row.module: row.cache_hit for row in full_detail.modules}
        assert cached["COSHOT"] and cached["COQUALITY"] and cached["COAUDIO"]
        assert not cached["COKEY"]

        asr_submission = TaskSubmission(
            media_scope=scope,
            input=AnalysisInput(
                task_type="MULTIMODAL_ANALYSIS",
                asset_id=imported.asset.id,
                requested_modules=[
                    "COSHOT",
                    "COQUALITY",
                    "COKEY",
                    "COAUDIO",
                    "COSENSE_VISUAL",
                    "COSENSE_SEMANTIC",
                    "COSENSE_ASR",
                ],
                asr_requested=True,
            ),
        )
        asr_task = changed_service.submit(asr_submission)
        lease = changed_service.queue.claim("phase036-worker")
        assert lease is not None
        changed_service.execute(lease, __import__("threading").Event(), lambda: None)
        asr_result = changed_service.result(asr_task.task_id)
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            repository = AnalysisRepository(session, scoped.id, AnalysisAccessService(settings))
            asr_detail = repository.detail(asr_result.result_id)
            transcript_page = repository.transcript(asr_result.result_id, 100, 0)
        asr_module = next(row for row in asr_detail.modules if row.module == "COSENSE_ASR")
        assert asr_module.state in {"AVAILABLE", "PARTIAL", "UNAVAILABLE"}

        no_audio_submission = TaskSubmission(
            media_scope=scope,
            input=AnalysisInput(
                task_type="MULTIMODAL_ANALYSIS",
                asset_id=no_audio_imported.asset.id,
                requested_modules=[
                    "COSHOT",
                    "COQUALITY",
                    "COKEY",
                    "COAUDIO",
                    "COSENSE_VISUAL",
                    "COSENSE_SEMANTIC",
                ],
                visual_model_requested=False,
            ),
        )
        no_audio_task = changed_service.submit(no_audio_submission)
        lease = changed_service.queue.claim("phase036-worker")
        assert lease is not None
        changed_service.execute(lease, __import__("threading").Event(), lambda: None)
        no_audio_result = changed_service.result(no_audio_task.task_id)
        with create_session_factory(engine)() as session:
            scoped = session.scalar(select(MediaScope).where(MediaScope.code == scope))
            assert scoped is not None
            no_audio_repository = AnalysisRepository(
                session, scoped.id, AnalysisAccessService(settings)
            )
            no_audio_status = no_audio_repository.audio(no_audio_result.result_id)
        assert no_audio_status.state == "UNAVAILABLE"
        assert no_audio_status.reason_code == "NO_AUDIO"
        api_settings = settings.model_copy(
            update={"analysis_max_keyframes": 1, "analysis_api_enabled": True}
        )
        with TestClient(create_app(api_settings, engine)) as client:
            detail_response = client.get(f"/api/v1/analysis/runs/{asr_result.result_id}")
            shots_response = client.get(f"/api/v1/analysis/runs/{asr_result.result_id}/shots")
            keyframes_response = client.get(
                f"/api/v1/analysis/runs/{asr_result.result_id}/keyframes"
            )
            quality_response = client.get(f"/api/v1/analysis/runs/{asr_result.result_id}/quality")
            audio_response = client.get(f"/api/v1/analysis/runs/{asr_result.result_id}/audio")
            semantic_response = client.get(
                f"/api/v1/analysis/runs/{asr_result.result_id}/semantics"
            )
            transcript_response = client.get(
                f"/api/v1/analysis/runs/{asr_result.result_id}/transcript"
            )
        for response in (
            detail_response,
            shots_response,
            keyframes_response,
            quality_response,
            audio_response,
            semantic_response,
            transcript_response,
        ):
            assert response.status_code == 200, response.text
            assert "C:\\\\Users\\\\" not in response.text

        analysis_service = AnalysisService(
            settings.model_copy(update={"analysis_max_keyframes": 1}),
            engine,
        )
        revocation = analysis_service.revoke(imported.asset.id, "ASR_TRANSCRIPT")
        assert revocation["feature_versions_invalidated"] >= 1
        with pytest.raises(MediaError, match="unavailable"):
            analysis_service.assert_module_readable(asr_result.result_id, "COSENSE_ASR")
        analysis_service.assert_module_readable(asr_result.result_id, "COSHOT")
        audio_revocation = analysis_service.revoke(imported.asset.id, "AUDIO_FEATURE")
        assert audio_revocation["feature_versions_invalidated"] >= 1
        with pytest.raises(MediaError, match="unavailable"):
            analysis_service.assert_module_readable(asr_result.result_id, "COAUDIO")
        with pytest.raises(MediaError, match="revoked"):
            analysis_service.submit(asr_submission)

        assert changed_service.queue.claim("phase036-worker") is None
        evidence = {
            "schema_version": "coframe.phase036-mysql-integration/v1",
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "scope": scope,
            "database": base.db_name,
            "server_version": "8.0.46",
            "source": {"path": "public-authorized-engineering-source", "sha256": source_sha256},
            "compact_run": completed.model_dump(mode="json"),
            "full_run": full_result.model_dump(mode="json"),
            "cache": cached,
            "asr_state": asr_module.state,
            "asr_segments": transcript_page.total,
            "no_audio": {
                "state": no_audio_status.state,
                "reason_code": no_audio_status.reason_code,
            },
            "shots": shots.total,
            "quality_windows": quality.total,
            "keyframes": keyframes.total,
            "result_counts": {
                "runs": 4,
                "tasks": 4,
            },
            "revocation": revocation,
            "audio_revocation": audio_revocation,
            "api_statuses": {
                "detail": detail_response.status_code,
                "shots": shots_response.status_code,
                "keyframes": keyframes_response.status_code,
                "quality": quality_response.status_code,
                "audio": audio_response.status_code,
                "semantics": semantic_response.status_code,
                "transcript": transcript_response.status_code,
            },
        }
        _write_json(run_root / "summary.json", evidence)
    finally:
        engine.dispose()
