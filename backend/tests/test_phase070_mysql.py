from __future__ import annotations

# ruff: noqa: RUF001
import asyncio
import json
import os
import shutil
import subprocess
import threading
import time
from uuid import uuid4

import httpx
import pytest

from coframe_backend.autoedit.service import AutoEditService
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import AutoEditRun
from coframe_backend.main import create_app
from coframe_backend.media.manifest import MediaAuthorizationManifest
from coframe_backend.media.service import MediaImportRequest, MediaImportService
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_service import TaskService
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.task import TaskState, TaskSubmission

RAW = PROJECT_ROOT / "datasets/shot_detection/supplemental_validation/raw"
MUSIC = PROJECT_ROOT / ".tools/phase-07/input/music-light.mp4"


def _ffmpeg(settings: object, args: list[str]) -> None:
    subprocess.run(
        [str(settings.ffmpeg_path), "-hide_banner", "-nostdin", "-y", *args],
        check=True,
        capture_output=True,
    )


async def _request(
    app: object,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        return await client.request(method, path, headers=headers)


@pytest.mark.mysql
def test_phase070_real_auto_edit_render_api_timing_and_music_withdrawal() -> None:
    if os.getenv("COFRAME_RUN_MYSQL_TESTS") != "1":
        pytest.skip("requires isolated MySQL configuration")
    source_a = RAW / "commons-tirana-traffic-lights.webm"
    source_c = RAW / "commons-hoian-market.webm"
    if not source_a.is_file() or not source_c.is_file() or not MUSIC.is_file():
        pytest.skip("authorized public engineering sources are unavailable")

    base = get_settings()
    root = PROJECT_ROOT / ".tools/phase-07/mysql-test" / uuid4().hex
    inputs = root / "inputs"
    music_root = root / "music-library"
    inputs.mkdir(parents=True, exist_ok=True)
    music_root.mkdir(parents=True, exist_ok=True)
    video_a = inputs / "event-a.mp4"
    video_b = inputs / "event-b.mp4"
    music_input = inputs / "music-test.mp4"
    music = music_root / "music-test.mp4"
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
        ["-t", "6", "-i", str(source_a), "-map", "0:v:0", "-map", "0:a:0?", *codecs, str(video_a)],
    )
    _ffmpeg(
        base,
        ["-t", "6", "-i", str(source_c), "-map", "0:v:0", "-map", "0:a:0?", *codecs, str(video_b)],
    )
    shutil.copy2(MUSIC, music_input)
    shutil.copy2(MUSIC, music)

    scope = f"phase07-test-{uuid4().hex}"
    media_root = root / "media"
    entries = {
        "event-a": video_a,
        "event-b": video_b,
        "music-test": music_input,
    }
    media_document = {
        "schema_version": "coframe.media-authorization/v1",
        "dataset_id": f"phase07-test-{uuid4().hex}",
        "assets": [
            {
                "id": key,
                "path": path.name,
                "sample_class": "DERIVED" if key != "music-test" else "SYNTHETIC",
                "device_id": "phase07-test-engineering",
                "original_status": "KNOWN_DERIVED",
                "derived_from": f"phase07:{key}",
                "authorization": {
                    "internal_use_authorized": True,
                    "photographer_authorization": "GRANTED",
                    "participant_consent": "GRANTED",
                    "public_display": "UNKNOWN",
                    "public_dataset_distribution": "UNKNOWN",
                    "retention_policy": "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    "evidence_reference": (
                        "Owner-approved public engineering inventory"
                        if key != "music-test"
                        else "Project-generated Phase 07 test tone"
                    ),
                },
            }
            for key, path in entries.items()
        ],
    }
    media_manifest = inputs / "media-authorization.json"
    media_manifest.write_text(
        json.dumps(media_document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    media_digest = sha256_file(media_manifest)

    settings = base.model_copy(
        update={
            "media_scope_code": scope,
            "media_authorization_manifest": media_manifest,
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
            "story_render_enabled": True,
            "story_render_api_enabled": True,
            "auto_edit_enabled": True,
            "auto_edit_api_enabled": True,
            "analysis_model_root": PROJECT_ROOT / ".tools/phase-03-5-cosense/models",
            "story_render_font": PROJECT_ROOT
            / ".tools/phase-07/assets/fonts/NotoSansCJKsc-Regular.otf",
            "story_render_font_license": "OFL-1.1",
            "analysis_max_keyframes": 6,
            "db_pool_size": 8,
        }
    )
    engine = create_database_engine(settings)
    try:
        parsed = MediaAuthorizationManifest.model_validate(media_document)
        imports = {}
        for entry in parsed.assets:
            path = inputs / str(entry.path)
            imports[entry.id] = MediaImportService(settings, engine).import_one(
                MediaImportRequest(
                    source_path=path,
                    sample_class=entry.sample_class,
                    device_id=entry.device_id,
                    original_status=entry.original_status,
                    internal_use_authorized=True,
                    photographer_authorization="GRANTED",
                    participant_consent="GRANTED",
                    derived_from=entry.derived_from,
                    authorization_reference=MediaImportService._authorization_reference(
                        parsed.dataset_id,
                        media_digest,
                        entry,
                    ),
                    retention_policy="INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION",
                    expected_sha256=sha256_file(path),
                )
            )
        analysis_document = {
            "schema_version": "coframe.analysis-authorization/v1",
            "scope": scope,
            "grants": [
                {
                    "asset_id": str(imports[key].asset.id),
                    "source_sha256": str(imports[key].asset.sha256),
                    "reference": f"phase07-{key}",
                    "purposes": [
                        "ORIGINAL_READ",
                        "VISUAL_ANALYSIS",
                        "AUDIO_FEATURE",
                        "SEMANTIC_EMBEDDING",
                    ],
                    "expires_at": None,
                }
                for key in ("event-a", "event-b")
            ],
        }
        analysis_manifest = root / "analysis-authorization.json"
        analysis_manifest.write_text(
            json.dumps(analysis_document, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        music_document = {
            "schema_version": "coframe.storyopt-music-manifest/v2",
            "assets": [
                {
                    "music_id": "music-test",
                    "asset_id": str(imports["music-test"].asset.id),
                    "duration_us": 60_000_000,
                    "mood": ["LIGHT", "TRAVEL"],
                    "tempo_bpm": 120,
                    "beat_positions_us": [],
                    "file_path": "music-library/music-test.mp4",
                    "file_sha256": str(imports["music-test"].asset.sha256),
                    "media_scope": scope,
                    "audio_stream_index": 1,
                    "authorization_ref": "phase07-project-generated:music-test:v1",
                    "authorization_version": 1,
                    "internal_use_authorized": True,
                    "derivative_authorized": True,
                    "export_authorized": True,
                    "withdrawn": False,
                    "license_id": "PROJECT_GENERATED_TEST_TONE_V1",
                    "source_url": None,
                    "attribution": "Generated locally with FFmpeg synthesis",
                }
            ],
        }
        music_manifest = root / "storyopt-music.json"
        music_manifest.write_text(
            json.dumps(music_document, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        settings = settings.model_copy(
            update={
                "analysis_authorization_manifest": analysis_manifest,
                "storyopt_music_manifest": music_manifest,
            }
        )
        service = TaskService(settings, engine)
        auto = AutoEditService(settings, engine)
        submission = TaskSubmission(
            media_scope=scope,
            max_retries=1,
            input=AutoEditTaskInput(
                task_type="AUTO_EDIT",
                asset_ids=[
                    imports["event-a"].asset.id,
                    imports["event-b"].asset.id,
                ],
                prompt="制作约8秒轻快旅行回顾，横屏，暖色，硬切，保留原声并混入背景音乐",
                requested_music_ids=["music-test"],
            ),
        )
        status = auto.submit(submission)
        run_id = auto.ensure_run(status.task_id).id
        terminal = {
            TaskState.SUCCEEDED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        }
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            current = service.queue.get(status.task_id)
            if current.state in terminal:
                break
            restarted_service = TaskService(settings, engine)
            lease = restarted_service.queue.claim(f"phase07-test-{uuid4().hex}")
            if lease is None:
                time.sleep(0.25)
                continue
            restarted_service.execute(lease, threading.Event(), lambda: None)
        parent = service.queue.get(status.task_id)
        result = auto.get(run_id)
        assert parent.state == TaskState.SUCCEEDED, parent.error_code
        assert result["status"] == "SUCCEEDED"
        assert result["timings"]["analysis_ms"] >= 0
        assert result["timings"]["render_ms"] >= 0
        assert result["timings"]["total_ms"] >= result["timings"]["render_ms"]
        assert auto.submit(submission).task_id == status.task_id
        render_id = result["render_run_id"]
        assert render_id is not None
        with service.queue.sessions() as session:
            row = session.get(AutoEditRun, run_id)
            assert row is not None
            assert isinstance(row.timings_json, dict)

        app = create_app(settings, engine)
        app.state.settings = settings
        app.state.engine = engine
        ui = asyncio.run(_request(app, "GET", "/api/v1/auto-edit/ui"))
        detail = asyncio.run(_request(app, "GET", f"/api/v1/auto-edit/runs/{run_id}/detail"))
        content = asyncio.run(
            _request(
                app,
                "GET",
                f"/api/v1/auto-edit/runs/{run_id}/content",
                headers={"Range": "bytes=0-31"},
            )
        )
        assert ui.status_code == 200
        assert detail.status_code == 200
        assert content.status_code == 206
        assert content.headers["content-type"] == "video/mp4"
        plan = detail.json()["run"]
        assert plan["render_run_id"] == render_id

        music_document["assets"][0]["withdrawn"] = True
        music_manifest.write_text(
            json.dumps(music_document, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        withdrawn = asyncio.run(_request(app, "GET", f"/api/v1/auto-edit/runs/{run_id}/content"))
        assert withdrawn.status_code in {403, 404}

        cancel_status = auto.submit(
            TaskSubmission(
                media_scope=scope,
                max_retries=1,
                input=AutoEditTaskInput(
                    task_type="AUTO_EDIT",
                    asset_ids=[
                        imports["event-a"].asset.id,
                        imports["event-b"].asset.id,
                    ],
                    prompt="制作约3秒旅行高光",
                ),
            )
        )
        cancel_run = auto.ensure_run(cancel_status.task_id).id
        cancelled = auto.cancel(cancel_run)
        assert cancelled["status"] == "CANCELLED"
        assert service.queue.get(cancel_status.task_id).state == TaskState.CANCELLED
    finally:
        if "music_document" in locals():
            music_document["assets"][0]["withdrawn"] = False
            music_manifest.write_text(
                json.dumps(music_document, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        engine.dispose()
