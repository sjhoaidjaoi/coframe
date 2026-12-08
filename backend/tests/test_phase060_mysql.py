from __future__ import annotations

# ruff: noqa: RUF001
import asyncio
import json
import os
import subprocess
import threading
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from coframe_backend.analysis.service import AnalysisService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import StoryOptDependency, StoryOptRun
from coframe_backend.main import create_app
from coframe_backend.media.manifest import MediaAuthorizationManifest
from coframe_backend.media.renders import RenderService
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.alignment import AlignmentAssetInput, AlignmentInput
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import AnalysisInput, RenderInput, TaskState, TaskSubmission
from storyopt import StoryTimeline
from storyopt.render_preview import to_hard_cut_preview_plan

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


async def _get_json(app: object, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        return await client.get(path)


@pytest.mark.mysql
def test_phase060_real_storyopt_worker_api_and_withdrawal() -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    source_a = RAW / "commons-tirana-traffic-lights.webm"
    source_c = RAW / "commons-hoian-market.webm"
    if not source_a.is_file() or not source_c.is_file():
        pytest.skip("authorized public engineering sources are unavailable")
    base = get_settings()
    root = PROJECT_ROOT / ".tools/phase-06-storyopt" / f"run-{uuid4().hex}"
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
        [
            "-t",
            "10",
            "-i",
            str(source_a),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            *codecs,
            str(a_path),
        ],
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
        [
            "-t",
            "10",
            "-i",
            str(source_c),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            *codecs,
            str(c_path),
        ],
    )
    scope = f"phase06-{uuid4().hex}"
    media_root = root / "media"
    entries = [
        {
            "id": name,
            "path": str(path),
            "sample_class": "DERIVED",
            "device_id": "phase06-public-engineering",
            "original_status": "KNOWN_DERIVED",
            "derived_from": f"phase06:{name}",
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
        "dataset_id": "phase06-storyopt",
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
            "storyopt_enabled": True,
            "storyopt_api_enabled": True,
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
                    device_id="phase06-public-engineering",
                    original_status="KNOWN_DERIVED",
                    internal_use_authorized=True,
                    photographer_authorization="GRANTED",
                    participant_consent="GRANTED",
                    derived_from=f"phase06:{entry.id}",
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
                    "reference": f"phase06-{key}",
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
                f"phase06-analysis-{index}",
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
            "phase06-alignment",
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
            "phase06-eventgraph",
        )
        assert event_task.result_id is not None
        story_task = _run(
            service,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=StoryOptTaskInput(
                    task_type="STORY_OPT",
                    graph_run_id=event_task.result_id,
                    prompt="剪一个20秒旅行高光vlog，轻快，保留现场声，按时间顺序",
                ),
            ),
            "phase06-storyopt",
        )
        assert story_task.result_id is not None
        with service.queue.sessions() as session:
            story_row = session.get(StoryOptRun, story_task.result_id)
            assert story_row is not None
            timeline_value = story_row.result_json["timeline"]
            dependency_types = set(
                session.scalars(
                    select(StoryOptDependency.dependency_type).where(
                        StoryOptDependency.run_id == story_task.result_id
                    )
                )
            )
        assert {
            "EVENT_GRAPH",
            "ALGORITHM_CONFIG",
            "FEATURE_BUNDLE",
            "INTENT",
        } <= dependency_types
        assert isinstance(timeline_value, dict)
        story_timeline = StoryTimeline.model_validate_json(
            json.dumps(timeline_value)
        )
        preview_plan, preview_notes = to_hard_cut_preview_plan(
            story_timeline,
            media_scope=scope,
        )
        render_task = _run(
            service,
            TaskSubmission(
                media_scope=scope,
                max_retries=0,
                input=RenderInput(
                    task_type="EDIT_RENDER",
                    plan=preview_plan,
                ),
            ),
            "phase06-preview-render",
        )
        assert render_task.result_id is not None
        RenderService(settings, engine).content(render_task.result_id)
        app = create_app(settings, engine)
        app.state.settings = settings
        app.state.engine = engine
        detail = asyncio.run(
            _get_json(app, f"/api/v1/storyopt/runs/{story_task.result_id}")
        )
        timeline = asyncio.run(
            _get_json(
                app,
                f"/api/v1/storyopt/runs/{story_task.result_id}/timeline",
            )
        )
        clips = asyncio.run(
            _get_json(
                app,
                f"/api/v1/storyopt/runs/{story_task.result_id}/clips",
            )
        )
        reasons = asyncio.run(
            _get_json(
                app,
                f"/api/v1/storyopt/runs/{story_task.result_id}/reasons",
            )
        )
        unmet = asyncio.run(
            _get_json(
                app,
                f"/api/v1/storyopt/runs/{story_task.result_id}/unmet",
            )
        )
        visualization = asyncio.run(
            _get_json(
                app,
                f"/api/v1/storyopt/runs/{story_task.result_id}/visualization",
            )
        )
        assert all(
            response.status_code == 200
            for response in (
                detail,
                timeline,
                clips,
                reasons,
                unmet,
                visualization,
            )
        )
        result = detail.json()["result"]
        (root / "storyopt.html").write_text(
            visualization.text,
            encoding="utf-8",
        )
        AnalysisService(settings, engine).revoke(
            imports["event-a"].asset.id,
            "VISUAL_ANALYSIS",
        )
        withdrawn = asyncio.run(
            _get_json(app, f"/api/v1/storyopt/runs/{story_task.result_id}")
        )
        assert withdrawn.status_code == 404
        summary = {
            "schema_version": "coframe.phase06-mysql-evidence/v1",
            "alignment_run_id": str(alignment_task.result_id),
            "eventgraph_run_id": str(event_task.result_id),
            "storyopt_run_id": str(story_task.result_id),
            "status": result["status"],
            "clip_count": len(clips.json()["clips"]),
            "timeline_duration_us": (
                timeline.json().get("total_duration_us")
                if timeline.status_code == 200
                else None
            ),
            "preview_render_id": str(render_task.result_id),
            "preview_notes": list(preview_notes),
            "withdrawal_invalidated_storyopt": True,
        }
        (root / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    finally:
        engine.dispose()
