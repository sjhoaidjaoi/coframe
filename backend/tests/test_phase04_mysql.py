from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from coframe_backend.analysis.service import AnalysisService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.main import create_app
from coframe_backend.media.manifest import MediaAuthorizationManifest
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.alignment import AlignmentAssetInput, AlignmentInput
from coframe_contracts.task import AnalysisInput, TaskState, TaskSubmission

RAW = PROJECT_ROOT / "datasets/shot_detection/supplemental_validation/raw"
EVIDENCE_ROOT = PROJECT_ROOT / ".tools/phase-04-align"
CORE = [
    "COSHOT",
    "COQUALITY",
    "COKEY",
    "COAUDIO",
    "COSENSE_VISUAL",
    "COSENSE_SEMANTIC",
]


def _json(path: Path, value: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _ffmpeg(settings: object, args: list[str]) -> None:
    subprocess.run(
        [str(settings.ffmpeg_path), "-hide_banner", "-nostdin", "-y", *args],
        check=True,
        capture_output=True,
    )


def _run(service: TaskService, submission: TaskSubmission, worker: str) -> object:
    status = service.submit(submission)
    lease = service.queue.claim(worker)
    assert lease is not None
    service.execute(lease, threading.Event(), lambda: None)
    result = service.result(status.task_id)
    assert result.state == TaskState.SUCCEEDED, result.error_code
    return result


@pytest.mark.mysql
def test_phase04_real_worker_alignment_api_and_withdrawal() -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    source_a = RAW / "commons-tirana-traffic-lights.webm"
    source_c = RAW / "commons-hoian-market.webm"
    if not source_a.is_file() or not source_c.is_file():
        pytest.skip("authorized public sources are unavailable")
    base = get_settings()
    root = EVIDENCE_ROOT / f"run-{uuid4().hex}"
    clips = root / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    a_path = clips / "align-a.mp4"
    b_path = clips / "align-b-offset.mp4"
    c_path = clips / "align-c-unrelated.mp4"
    common = [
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
    ]
    _ffmpeg(
        base,
        ["-t", "10", "-i", str(source_a), "-map", "0:v:0", "-map", "0:a:0?", *common, str(a_path)],
    )
    _ffmpeg(
        base,
        [
            "-ss",
            "2",
            "-t",
            "8",
            "-i",
            str(source_a),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            *common,
            str(b_path),
        ],
    )
    _ffmpeg(
        base,
        ["-t", "10", "-i", str(source_c), "-map", "0:v:0", "-map", "0:a:0?", *common, str(c_path)],
    )
    scope = f"phase04-{uuid4().hex}"
    media_root = root / "media"
    entries = []
    for name, path in (("align-a", a_path), ("align-b", b_path), ("align-c", c_path)):
        entries.append(
            {
                "id": name,
                "path": str(path),
                "sample_class": "DERIVED",
                "device_id": "phase04-public-engineering",
                "original_status": "KNOWN_DERIVED",
                "derived_from": f"phase04:{name}",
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
        )
    media_document = {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": "phase04-align",
        "assets": entries,
    }
    media_manifest_path = root / "media.json"
    media_digest = _json(media_manifest_path, media_document)
    settings = base.model_copy(
        update={
            "media_scope_code": scope,
            "media_authorization_manifest": media_manifest_path,
            "media_test_root": media_root,
            "media_task_worker_enabled": True,
            "analysis_enabled": True,
            "analysis_api_enabled": True,
            "alignment_enabled": True,
            "alignment_api_enabled": True,
            "analysis_model_root": PROJECT_ROOT / ".tools/phase-03-5-cosense/models",
            "analysis_max_keyframes": 8,
            "db_pool_size": 8,
        }
    )
    engine = create_database_engine(settings)
    try:
        parsed = MediaAuthorizationManifest.model_validate(media_document)
        imports = {}
        for entry in parsed.assets:
            path = Path(str(entry.path))
            imported = MediaImportService(settings, engine).import_one(
                MediaImportRequest(
                    source_path=path,
                    sample_class="DERIVED",
                    device_id="phase04-public-engineering",
                    original_status="KNOWN_DERIVED",
                    internal_use_authorized=True,
                    photographer_authorization="GRANTED",
                    participant_consent="GRANTED",
                    derived_from=f"phase04:{entry.id}",
                    authorization_reference=MediaImportService._authorization_reference(
                        parsed.dataset_id, media_digest, entry
                    ),
                    retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    expected_sha256=sha256_file(path),
                )
            )
            imports[entry.id] = imported
        analysis_manifest_path = root / "analysis.json"
        _json(
            analysis_manifest_path,
            {
                "schema_version": "coframe.analysis-authorization/v1",
                "scope": scope,
                "grants": [
                    {
                        "asset_id": str(item.asset.id),
                        "source_sha256": str(item.asset.sha256),
                        "reference": f"phase04-{key}",
                        "purposes": [
                            "ORIGINAL_READ",
                            "VISUAL_ANALYSIS",
                            "AUDIO_FEATURE",
                            "SEMANTIC_EMBEDDING",
                            "ASR_TRANSCRIPT",
                        ],
                    }
                    for key, item in imports.items()
                ],
            },
        )
        settings = settings.model_copy(
            update={"analysis_authorization_manifest": analysis_manifest_path}
        )
        service = TaskService(settings, engine)
        runs = {}
        for index, key in enumerate(("align-a", "align-b", "align-c")):
            asr = key == "align-a"
            analysis = _run(
                service,
                TaskSubmission(
                    media_scope=scope,
                    max_retries=0,
                    input=AnalysisInput(
                        task_type="MULTIMODAL_ANALYSIS",
                        asset_id=imports[key].asset.id,
                        requested_modules=[*CORE, *(["COSENSE_ASR"] if asr else [])],
                        asr_requested=asr,
                        visual_model_requested=False,
                    ),
                ),
                f"phase04-analysis-{index}",
            )
            runs[key] = analysis.result_id
        alignment_submission = TaskSubmission(
            media_scope=scope,
            max_retries=0,
            input=AlignmentInput(
                task_type="CROSS_DEVICE_ALIGNMENT",
                assets=[
                    AlignmentAssetInput(
                        asset_id=imports[key].asset.id,
                        analysis_run_id=runs[key],
                    )
                    for key in ("align-a", "align-b", "align-c")
                ],
            ),
        )
        alignment_task = _run(service, alignment_submission, "phase04-align-worker")
        assert alignment_task.result_id is not None
        app = create_app(settings, engine)
        with TestClient(app) as client:
            detail = client.get(f"/api/v1/alignment/runs/{alignment_task.result_id}")
            bundle_v2 = client.get(f"/api/v1/analysis/runs/{runs['align-a']}/feature-bundle")
            bundle_v1 = client.get(f"/api/v1/analysis/runs/{runs['align-a']}/feature-bundle/v1")
        assert detail.status_code == bundle_v2.status_code == bundle_v1.status_code == 200
        result = detail.json()["result"]
        assert result["components"]
        ab_edge = next(
            edge
            for edge in result["edges"]
            if {edge["asset_a_id"], edge["asset_b_id"]}
            == {str(imports["align-a"].asset.id), str(imports["align-b"].asset.id)}
        )
        assert ab_edge["status"] == "ACCEPTED"
        assert ab_edge["delta_us"] is not None
        assert abs(ab_edge["delta_us"] - 2_000_000) < 350_000
        assert bundle_v2.json()["schema_version"] == "coframe.feature-bundle/v2"
        assert bundle_v1.json()["schema_version"] == "coframe.feature-bundle/v1"
        AnalysisService(settings, engine).revoke(imports["align-a"].asset.id, "ASR_TRANSCRIPT")
        with TestClient(create_app(settings, engine)) as client:
            assert (
                client.get(f"/api/v1/alignment/runs/{alignment_task.result_id}").status_code == 200
            )
        AnalysisService(settings, engine).revoke(imports["align-a"].asset.id, "VISUAL_ANALYSIS")
        with TestClient(create_app(settings, engine)) as client:
            assert (
                client.get(f"/api/v1/alignment/runs/{alignment_task.result_id}").status_code == 404
            )
        _json(
            root / "summary.json",
            {
                "schema_version": "coframe.phase04-alignment/v1",
                "generated_at_utc": datetime.now(UTC).isoformat(),
                "alignment_run_id": str(alignment_task.result_id),
                "component_count": len(result["components"]),
                "ab_offset_us": ab_edge["delta_us"],
                "ab_status": ab_edge["status"],
                "feature_bundle_v2": 200,
                "feature_bundle_v1": 200,
                "asr_withdrawal_preserved_alignment": True,
                "visual_withdrawal_invalidated_alignment": True,
            },
        )
    finally:
        engine.dispose()
