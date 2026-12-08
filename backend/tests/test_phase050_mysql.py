from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from coframe_backend.analysis.service import AnalysisService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import EventGraphRun
from coframe_backend.main import create_app
from coframe_backend.media.manifest import MediaAuthorizationManifest
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.alignment import AlignmentAssetInput, AlignmentInput
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.task import AnalysisInput, TaskState, TaskSubmission

RAW = PROJECT_ROOT / "datasets/shot_detection/supplemental_validation/raw"
CORE = [
    "COSHOT",
    "COQUALITY",
    "COKEY",
    "COAUDIO",
    "COSENSE_VISUAL",
    "COSENSE_SEMANTIC",
]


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
def test_phase050_real_worker_eventgraph_api_and_withdrawal() -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    source_a = RAW / "commons-tirana-traffic-lights.webm"
    source_c = RAW / "commons-hoian-market.webm"
    if not source_a.is_file() or not source_c.is_file():
        pytest.skip("authorized public engineering sources are unavailable")
    base = get_settings()
    root = PROJECT_ROOT / ".tools/phase-05-eventgraph" / f"run-{uuid4().hex}"
    clips = root / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    a_path = clips / "event-a.mp4"
    b_path = clips / "event-b-offset.mp4"
    c_path = clips / "event-c-unrelated.mp4"
    codecs = [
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
        ["-t", "10", "-i", str(source_a), "-map", "0:v:0", "-map", "0:a:0?", *codecs, str(a_path)],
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
            *codecs,
            str(b_path),
        ],
    )
    _ffmpeg(
        base,
        ["-t", "10", "-i", str(source_c), "-map", "0:v:0", "-map", "0:a:0?", *codecs, str(c_path)],
    )
    scope = f"phase05-{uuid4().hex}"
    media_root = root / "media"
    entries = [
        {
            "id": name,
            "path": str(path),
            "sample_class": "DERIVED",
            "device_id": "phase05-public-engineering",
            "original_status": "KNOWN_DERIVED",
            "derived_from": f"phase05:{name}",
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
        for name, path in (
            ("event-a", a_path),
            ("event-b", b_path),
            ("event-c", c_path),
        )
    ]
    media_document = {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": "phase05-eventgraph",
        "assets": entries,
    }
    media_manifest_path = root / "media.json"
    media_manifest_path.write_text(
        json.dumps(media_document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    media_digest = sha256_file(media_manifest_path)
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
            "eventgraph_enabled": True,
            "eventgraph_api_enabled": True,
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
                    device_id="phase05-public-engineering",
                    original_status="KNOWN_DERIVED",
                    internal_use_authorized=True,
                    photographer_authorization="GRANTED",
                    participant_consent="GRANTED",
                    derived_from=f"phase05:{entry.id}",
                    authorization_reference=MediaImportService._authorization_reference(
                        parsed.dataset_id,
                        media_digest,
                        entry,
                    ),
                    retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    expected_sha256=sha256_file(path),
                )
            )
            imports[entry.id] = imported
        analysis_manifest = {
            "schema_version": "coframe.analysis-authorization/v1",
            "scope": scope,
            "grants": [
                {
                    "asset_id": str(item.asset.id),
                    "source_sha256": str(item.asset.sha256),
                    "reference": f"phase05-{key}",
                    "purposes": [
                        "ORIGINAL_READ",
                        "VISUAL_ANALYSIS",
                        "AUDIO_FEATURE",
                        "SEMANTIC_EMBEDDING",
                    ],
                }
                for key, item in imports.items()
            ],
        }
        analysis_manifest_path = root / "analysis.json"
        analysis_manifest_path.write_text(
            json.dumps(analysis_manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        settings = settings.model_copy(
            update={"analysis_authorization_manifest": analysis_manifest_path}
        )
        service = TaskService(settings, engine)
        analysis_runs = {}
        for index, key in enumerate(("event-a", "event-b", "event-c")):
            result = _run(
                service,
                TaskSubmission(
                    media_scope=scope,
                    max_retries=0,
                    input=AnalysisInput(
                        task_type="MULTIMODAL_ANALYSIS",
                        asset_id=imports[key].asset.id,
                        requested_modules=CORE,
                        visual_model_requested=True,
                    ),
                ),
                f"phase05-analysis-{index}",
            )
            analysis_runs[key] = result.result_id
        alignment_task = _run(
            service,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=AlignmentInput(
                    task_type="CROSS_DEVICE_ALIGNMENT",
                    assets=[
                        AlignmentAssetInput(
                            asset_id=imports[key].asset.id,
                            analysis_run_id=analysis_runs[key],
                        )
                        for key in ("event-a", "event-b", "event-c")
                    ],
                ),
            ),
            "phase05-alignment",
        )
        assert alignment_task.result_id is not None
        event_task = _run(
            service,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=EventGraphInput(
                    task_type="EVENT_GRAPH",
                    alignment_run_id=alignment_task.result_id,
                ),
            ),
            "phase05-eventgraph",
        )
        assert event_task.result_id is not None
        app = create_app(settings, engine)
        with TestClient(app) as client:
            submitted = client.post(
                "/api/v1/eventgraph/tasks",
                json=TaskSubmission(
                    media_scope=scope,
                    max_retries=0,
                    input=EventGraphInput(
                        task_type="EVENT_GRAPH",
                        alignment_run_id=alignment_task.result_id,
                    ),
                ).model_dump(mode="json"),
            )
            detail = client.get(f"/api/v1/eventgraph/runs/{event_task.result_id}")
            events = client.get(f"/api/v1/eventgraph/runs/{event_task.result_id}/events")
            graph = client.get(f"/api/v1/eventgraph/runs/{event_task.result_id}/graph")
            assets = client.get(f"/api/v1/eventgraph/runs/{event_task.result_id}/assets")
            visualization = client.get(
                f"/api/v1/eventgraph/runs/{event_task.result_id}/visualization"
            )
        assert submitted.status_code == 202
        assert (
            detail.status_code
            == events.status_code
            == graph.status_code
            == assets.status_code
            == visualization.status_code
            == 200
        )
        (root / "eventgraph.html").write_text(
            visualization.text,
            encoding="utf-8",
        )
        result = detail.json()["result"]
        assert result["algorithm_version"] == "coframe.eventgraph/v0.1.1"
        assert result["schema_version"] == "coframe.eventgraph-result/v2"
        assert result["candidates"]
        assert result["events"]
        assert result["nodes"]
        assert result["edges"]
        assert graph.json()["nodes"] and graph.json()["edges"]
        assert {row["asset_id"] for row in assets.json()["assets"]} == {
            str(item.asset.id) for item in imports.values()
        }
        with service.queue.sessions() as session:
            stored = session.get(EventGraphRun, event_task.result_id)
            assert stored is not None
            assert stored.alignment_run_id == alignment_task.result_id

        AnalysisService(settings, engine).revoke(imports["event-a"].asset.id, "VISUAL_ANALYSIS")
        with TestClient(create_app(settings, engine)) as client:
            assert (
                client.get(f"/api/v1/eventgraph/runs/{event_task.result_id}").status_code
                == 404
            )
            assert (
                client.get(f"/api/v1/alignment/runs/{alignment_task.result_id}").status_code
                == 404
            )
        summary = {
            "schema_version": "coframe.phase05-mysql-evidence/v1",
            "alignment_run_id": str(alignment_task.result_id),
            "eventgraph_run_id": str(event_task.result_id),
            "event_count": len(result["events"]),
            "node_count": len(result["nodes"]),
            "edge_count": len(result["edges"]),
            "assessment_count": len(result["assessments"]),
            "unknown_assessments": result["metrics"]["unknown_assessments"],
            "visual_withdrawal_invalidated_eventgraph": True,
            "visual_withdrawal_invalidated_alignment": True,
        }
        (root / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    finally:
        engine.dispose()
