"""Authorized StoryOpt Worker pipeline from EventGraph/v2 to timeline/v1."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import cast
from uuid import UUID

from sqlalchemy import Engine, select
from uuid6 import uuid7

from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    EventGraphRun,
    MediaAsset,
    MediaMetadata,
    StoryOptDependency,
    StoryOptRun,
    StoryOptTimelineClip,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.control import operation
from coframe_backend.media.errors import MediaError
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import sha256_file
from coframe_backend.media.task_queue import Lease
from coframe_backend.storyopt.service import STORYOPT_SCHEMA, StoryOptService
from coframe_contracts.storyopt import StoryOptTaskInput
from coframe_contracts.task import TaskStage
from storyopt import (
    ClipCandidate,
    MusicAsset,
    SourceSubtitle,
    StoryOptInput,
    build_clip_candidates,
    build_story_render_plan,
    enrich_subtitles,
    event_planning_records,
    optimize_story,
    parse_intent,
    validate_timeline,
)


class StoryOptPipeline:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.access = AnalysisAccessService(settings)
        self.service = StoryOptService(settings, engine)

    def run(self, lease: Lease) -> UUID:
        input_value = lease.submission.input
        if not isinstance(input_value, StoryOptTaskInput):
            raise ValueError("StoryOptPipeline requires a STORY_OPT input")
        with self.sessions() as session:
            control = operation.get()
            if control is None:
                raise RuntimeError("StoryOpt publication requires Worker control")
            control.checkpoint()
            control.set_stage(TaskStage.STORY_OPT)
            scope_id = self.service._scope_id(session)
            session.rollback()
            music = self._music(
                session,
                scope_id,
                input_value.requested_music_ids,
                lock=False,
                probe_files=True,
            )
            graph_run, graph = self.service._graph(
                session,
                input_value.graph_run_id,
                scope_id,
            )
            graph_payload = {
                key: value
                for key, value in graph_run.result_json.items()
                if key != "dependency_identity"
            }
            graph_digest = self.service.digest(graph_payload)
            intent = parse_intent(input_value.prompt)
            clip_candidates = build_clip_candidates(
                graph,
                intent,
                self.service.config,
            )
            clip_candidates = self._attach_media_identity(
                session,
                scope_id,
                clip_candidates,
            )
            subtitles = self._subtitles(
                session,
                scope_id,
                graph_run,
            )
            clip_candidates = enrich_subtitles(clip_candidates, subtitles)
            story_input = StoryOptInput(
                graph_run_id=graph_run.id,
                graph_token=graph.graph_token,
                graph_schema_version=graph.schema_version,
                media_scope=self.settings.resolved_media_scope_code,
                intent=intent,
                events=event_planning_records(graph.events),
                candidates=clip_candidates,
                music_assets=music,
                authorization_snapshot=tuple(self._authorization_refs(graph_run)),
                config=self.service.config,
                budget_ms=self.service.config.max_runtime_ms,
            )
            input_digest = self.service.digest(
                {
                    "schema": STORYOPT_SCHEMA,
                    "graph_run_id": str(graph_run.id),
                    "graph_digest": graph_digest.hex(),
                    "prompt": input_value.prompt,
                    "requested_music_ids": input_value.requested_music_ids,
                    "music_identity": [
                        {
                            "music_id": row.music_id,
                            "asset_id": str(row.asset_id),
                            "file_sha256": row.file_sha256,
                            "authorization_ref": row.authorization_ref,
                            "authorization_version": row.authorization_version,
                        }
                        for row in music
                    ],
                    "subtitle_identity": {
                        str(asset_id): [row.model_dump(mode="json") for row in rows]
                        for asset_id, rows in subtitles.items()
                    },
                    "config": self.service.config.sha256,
                    "algorithm": graph.algorithm_version,
                }
            )
            session.rollback()
            result = optimize_story(story_input)
            with self.sessions() as music_check:
                current_music = self._music(
                    music_check,
                    scope_id,
                    input_value.requested_music_ids,
                    lock=False,
                    probe_files=True,
                )
            if current_music != music:
                raise MediaError(
                    code="STORYOPT_MUSIC_CHANGED_DURING_COMPUTE",
                    message="StoryOpt music authorization changed before publication",
                    status_code=409,
                )
            control.set_stage(TaskStage.STORY_OPT_PUBLICATION)
            control.fence(session, publishing=True)

            locked_graph_run = self.service._graph(
                session,
                input_value.graph_run_id,
                scope_id,
            )[0]
            locked_payload = {
                key: value
                for key, value in locked_graph_run.result_json.items()
                if key != "dependency_identity"
            }
            if (
                locked_graph_run.input_digest != graph_run.input_digest
                or self.service.digest(locked_payload) != graph_digest
            ):
                raise MediaError(
                    code="STORYOPT_GRAPH_CHANGED_DURING_COMPUTE",
                    message="StoryOpt EventGraph dependency changed before publication",
                    status_code=409,
                )
            self._revalidate_subtitles(
                session,
                scope_id,
                locked_graph_run,
                subtitles,
            )
            if (
                self._music(
                    session,
                    scope_id,
                    input_value.requested_music_ids,
                    lock=True,
                    probe_files=False,
                )
                != music
            ):
                raise MediaError(
                    code="STORYOPT_MUSIC_CHANGED_DURING_COMPUTE",
                    message="StoryOpt music authorization changed before publication",
                    status_code=409,
                )
            if result.timeline is not None:
                validation = validate_timeline(result.timeline, story_input)
                if validation.status != "VALID":
                    raise MediaError(
                        code="STORYOPT_TIMELINE_INVALID",
                        message="StoryOpt timeline failed independent publication validation",
                        status_code=409,
                    )
            run_id = self._publish(
                session,
                lease,
                scope_id,
                graph_run,
                result,
                story_input,
                input_digest,
            )
            control.complete(session, run_id)
            session.commit()
            return run_id

    def _authorization_refs(
        self,
        graph_run: EventGraphRun,
    ) -> set[str]:
        return {
            f"{row.get('grant_id')}:{row.get('purpose')}:{row.get('version')}"
            for row in graph_run.authorization_snapshot
            if row.get("grant_id") and row.get("purpose")
        }

    def _attach_media_identity(
        self,
        session: object,
        scope_id: UUID,
        candidates: tuple[ClipCandidate, ...],
    ) -> tuple[ClipCandidate, ...]:
        from sqlalchemy.orm import Session

        assert isinstance(session, Session)
        asset_ids = {row.asset_id for row in candidates}
        assets = {
            row.id: row
            for row in session.scalars(
                select(MediaAsset).where(
                    MediaAsset.scope_id == scope_id,
                    MediaAsset.id.in_(asset_ids),
                    MediaAsset.status == "READY",
                )
            )
        }
        metadata = {
            row.asset_id: row
            for row in session.scalars(
                select(MediaMetadata).where(MediaMetadata.asset_id.in_(asset_ids))
            )
        }
        if set(assets) != asset_ids:
            raise MediaError(
                code="STORYOPT_SOURCE_UNAVAILABLE",
                message="StoryOpt candidate source asset is unavailable",
                status_code=409,
            )
        return tuple(
            row.model_copy(
                update={
                    "authorization_refs": tuple(
                        sorted(
                            {
                                *row.authorization_refs,
                                assets[row.asset_id].authorization_reference,
                            }
                        )
                    ),
                    "has_original_audio": bool(
                        metadata.get(row.asset_id) is not None
                        and metadata[row.asset_id].audio_stream_count > 0
                    ),
                    "source_video_stream_index": (
                        self._selected_video_stream_index(metadata[row.asset_id])
                        if metadata.get(row.asset_id) is not None
                        else row.source_video_stream_index
                    ),
                    "audio_stream_index": self._audio_stream_index(metadata.get(row.asset_id)),
                }
            )
            for row in candidates
        )

    @staticmethod
    def _selected_video_stream_index(metadata: MediaMetadata) -> int:
        value = metadata.metadata_json.get("selected_video_stream_index", 0)
        return int(value) if isinstance(value, (int, str)) else 0

    @staticmethod
    def _audio_stream_index(metadata: MediaMetadata | None) -> int | None:
        if metadata is None:
            return None
        audio_rows = metadata.metadata_json.get("audio_streams", [])
        if not isinstance(audio_rows, list) or not audio_rows:
            return None
        first = audio_rows[0]
        if not isinstance(first, dict) or first.get("stream_index") is None:
            return None
        return int(str(first["stream_index"]))

    def _subtitles(
        self,
        session: object,
        scope_id: UUID,
        graph_run: EventGraphRun,
    ) -> dict[UUID, tuple[SourceSubtitle, ...]]:
        from sqlalchemy.orm import Session

        assert isinstance(session, Session)
        repository = AnalysisRepository(session, scope_id, self.access)
        raw_identity = graph_run.result_json.get("dependency_identity", {})
        dependency_identity = raw_identity if isinstance(raw_identity, dict) else {}
        raw_bundles = dependency_identity.get("feature_bundles", [])
        if not isinstance(raw_bundles, list):
            return {}
        bundles = cast(list[object], raw_bundles)
        result: dict[UUID, tuple[SourceSubtitle, ...]] = {}
        for row in bundles:
            if not isinstance(row, dict) or row.get("analysis_run_id") is None:
                continue
            bundle = repository.feature_bundle(UUID(str(row["analysis_run_id"])))
            asr = next(
                (
                    module
                    for module in bundle.module_identities
                    if module.module == "COSENSE_ASR" and module.publication_state == "PUBLISHED"
                ),
                None,
            )
            if asr is None:
                continue
            authorization_ref = next(
                (
                    f"{grant.get('grant_id')}:{grant.get('purpose')}:{grant.get('version')}"
                    for grant in asr.authorization_snapshot
                    if grant.get("grant_id")
                ),
                f"asr:{asr.feature_version_id}",
            )
            result[bundle.run.asset_id] = tuple(
                SourceSubtitle(
                    start_us=int(str(row["start_us"])),
                    end_us=int(str(row["end_us"])),
                    text=str(row["text"]),
                    confidence=None,
                    requires_confirmation=True,
                    authorization_ref=authorization_ref,
                )
                for row in bundle.transcripts
            )
        return result

    def _revalidate_subtitles(
        self,
        session: object,
        scope_id: UUID,
        graph_run: EventGraphRun,
        expected: dict[UUID, tuple[SourceSubtitle, ...]],
    ) -> None:
        current = self._subtitles(session, scope_id, graph_run)
        if current != expected:
            raise MediaError(
                code="STORYOPT_SUBTITLE_DEPENDENCY_CHANGED",
                message="StoryOpt subtitle dependency changed before publication",
                status_code=409,
            )

    def _music(
        self,
        session: object,
        scope_id: UUID,
        requested_ids: list[str],
        *,
        lock: bool,
        probe_files: bool,
    ) -> tuple[MusicAsset, ...]:
        from sqlalchemy.orm import Session

        assert isinstance(session, Session)
        path = self.settings.storyopt_music_manifest
        if path is None or not requested_ids:
            return ()
        manifest_path = Path(path).resolve(strict=True)
        if (
            not manifest_path.is_file()
            or manifest_path.stat().st_size > self.settings.media_max_plan_bytes
        ):
            raise MediaError(
                code="STORYOPT_MUSIC_MANIFEST_INVALID",
                message="StoryOpt music manifest is not a bounded local file",
                status_code=409,
            )
        try:
            document = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MediaError(
                code="STORYOPT_MUSIC_MANIFEST_INVALID",
                message="StoryOpt music manifest is unavailable or malformed",
                status_code=409,
            ) from exc
        if document.get("schema_version") != "coframe.storyopt-music-manifest/v2":
            raise MediaError(
                code="STORYOPT_MUSIC_MANIFEST_INVALID",
                message="StoryOpt music manifest schema is unsupported",
            )
        rows = document.get("assets", [])
        if not isinstance(rows, list):
            raise MediaError(
                code="STORYOPT_MUSIC_MANIFEST_INVALID",
                message="StoryOpt music assets must be a list",
            )
        requested = set(requested_ids)
        requested_rows = [
            row for row in rows if isinstance(row, dict) and str(row.get("music_id")) in requested
        ]
        if {str(row.get("music_id")) for row in requested_rows} != requested:
            raise MediaError(
                code="STORYOPT_MUSIC_NOT_AUTHORIZED",
                message="A requested music asset is not present in the current manifest",
                status_code=403,
            )
        runner = MediaToolRunner(self.settings)
        verified: list[MusicAsset] = []
        for row in requested_rows:
            try:
                relative = Path(str(row["file_path"]))
            except KeyError as exc:
                raise MediaError(
                    code="STORYOPT_MUSIC_MANIFEST_INVALID",
                    message="StoryOpt music asset has no local file reference",
                ) from exc
            if relative.is_absolute() or ".." in relative.parts:
                raise MediaError(
                    code="STORYOPT_MUSIC_PATH_UNSAFE",
                    message="StoryOpt music path is outside the controlled library",
                    status_code=403,
                )
            music_path = (manifest_path.parent / relative).resolve(strict=True)
            if not music_path.is_relative_to(manifest_path.parent):
                raise MediaError(
                    code="STORYOPT_MUSIC_PATH_UNSAFE",
                    message="StoryOpt music path escaped the controlled library",
                    status_code=403,
                )
            for component in (music_path, *music_path.parents):
                if component == manifest_path.parent:
                    break
                if component.exists() or component.is_symlink():
                    attributes = getattr(component.lstat(), "st_file_attributes", 0)
                    if component.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        raise MediaError(
                            code="STORYOPT_MUSIC_PATH_UNSAFE",
                            message="StoryOpt music path contains a link or reparse point",
                            status_code=403,
                        )
            if (
                not music_path.is_file()
                or music_path.stat().st_size <= 0
                or music_path.stat().st_size > self.settings.media_max_file_bytes
            ):
                raise MediaError(
                    code="STORYOPT_MUSIC_INTEGRITY_FAILED",
                    message="StoryOpt music file is unavailable or exceeds limits",
                )
            if probe_files:
                digest = sha256_file(music_path)
                execution = runner.probe_metadata(music_path)
                if (
                    execution.exit_code != 0
                    or execution.timed_out
                    or execution.stdout_truncated
                ):
                    raise MediaError(
                        code="STORYOPT_MUSIC_PROBE_FAILED",
                        message="StoryOpt music file could not be probed",
                    )
                try:
                    probe = json.loads(execution.stdout)
                    streams = probe["streams"]
                    format_info = probe["format"]
                except (KeyError, TypeError, json.JSONDecodeError) as exc:
                    raise MediaError(
                        code="STORYOPT_MUSIC_PROBE_FAILED",
                        message="StoryOpt music probe output is malformed",
                    ) from exc
                audio_streams = [
                    stream
                    for stream in streams
                    if isinstance(stream, dict)
                    and stream.get("codec_type") == "audio"
                ]
                if not audio_streams:
                    raise MediaError(
                        code="STORYOPT_MUSIC_HAS_NO_AUDIO",
                        message="StoryOpt music file has no audio stream",
                    )
                try:
                    duration_us = round(float(format_info["duration"]) * 1_000_000)
                    audio_index = int(audio_streams[0]["index"])
                except (KeyError, TypeError, ValueError, OverflowError) as exc:
                    raise MediaError(
                        code="STORYOPT_MUSIC_PROBE_FAILED",
                        message="StoryOpt music duration or stream identity is invalid",
                    ) from exc
                candidate_row = {
                    **row,
                    "duration_us": duration_us,
                    "audio_stream_index": audio_index,
                }
            else:
                digest = str(row.get("file_sha256"))
                candidate_row = dict(row)
            candidate_row.pop("file_path", None)
            candidate_row["asset_id"] = UUID(str(candidate_row["asset_id"]))
            candidate_row["mood"] = tuple(candidate_row.get("mood", ()))
            candidate_row["beat_positions_us"] = tuple(
                candidate_row.get("beat_positions_us", ())
            )
            if candidate_row.get("media_scope") != self.settings.resolved_media_scope_code:
                raise MediaError(
                    code="STORYOPT_MUSIC_SCOPE_MISMATCH",
                    message="StoryOpt music asset belongs to another media scope",
                    status_code=403,
                )
            try:
                asset = MusicAsset.model_validate(candidate_row)
            except ValueError as exc:
                raise MediaError(
                    code="STORYOPT_MUSIC_MANIFEST_INVALID",
                    message="StoryOpt music authorization fields are invalid",
                ) from exc
            if asset.file_sha256 != digest:
                raise MediaError(
                    code="STORYOPT_MUSIC_INTEGRITY_FAILED",
                    message="StoryOpt music digest does not match the manifest",
                    status_code=409,
                )
            if (
                not asset.internal_use_authorized
                or not asset.derivative_authorized
                or not asset.export_authorized
                or asset.withdrawn
            ):
                raise MediaError(
                    code="STORYOPT_MUSIC_NOT_AUTHORIZED",
                    message="StoryOpt music does not authorize derivative use and export",
                    status_code=403,
                )
            if not self._music_asset_exists(
                session,
                scope_id,
                asset.asset_id,
                asset.file_sha256,
                lock=lock,
            ):
                raise MediaError(
                    code="STORYOPT_MUSIC_MEDIA_ASSET_MISSING",
                    message="StoryOpt music media asset is missing or differs",
                    status_code=403,
                )
            verified.append(asset)
        return tuple(sorted(verified, key=lambda row: row.music_id))

    @staticmethod
    def _music_asset_exists(
        session: object,
        scope_id: UUID,
        asset_id: UUID,
        sha256: str,
        *,
        lock: bool,
    ) -> bool:
        from sqlalchemy.orm import Session

        assert isinstance(session, Session)
        asset = session.get(MediaAsset, asset_id, with_for_update=lock)
        return bool(
            asset is not None
            and asset.scope_id == scope_id
            and asset.status == "READY"
            and asset.validation_status == "FULLY_VALIDATED"
            and asset.sha256.hex() == sha256
        )

    def _publish(
        self,
        session: object,
        lease: Lease,
        scope_id: UUID,
        graph_run: EventGraphRun,
        result: object,
        story_input: StoryOptInput,
        input_digest: bytes,
    ) -> UUID:
        from sqlalchemy.orm import Session

        from storyopt import StoryOptResult

        assert isinstance(session, Session)
        assert isinstance(result, StoryOptResult)
        run_id = uuid7()
        now = utc_now_naive()
        payload = result.model_dump(mode="json")
        if result.timeline is not None:
            try:
                render_plan = build_story_render_plan(
                    result.timeline,
                    story_input,
                    media_scope=self.settings.resolved_media_scope_code,
                )
                payload["render_plan"] = render_plan.model_dump(mode="json")
                payload["render_plan_capability"] = "SUPPORTED"
            except ValueError as exc:
                payload["render_plan"] = None
                payload["render_plan_capability"] = "UNSUPPORTED"
                payload["render_plan_error"] = str(exc)
        payload["dependency_identity"] = {
            "graph_run_id": str(graph_run.id),
            "graph_input_digest": graph_run.input_digest.hex(),
            "graph_algorithm_version": graph_run.algorithm_version,
            "storyopt_algorithm_version": self.service.config.algorithm_version,
            "storyopt_config_sha256": self.service.config.sha256,
        }
        row = StoryOptRun(
            id=run_id,
            scope_id=scope_id,
            task_id=lease.task_id,
            graph_run_id=graph_run.id,
            schema_version=STORYOPT_SCHEMA,
            algorithm_version=self.service.config.algorithm_version,
            config_sha256=bytes.fromhex(self.service.config.sha256),
            input_digest=input_digest,
            status=result.status,
            result_json=payload,
            authorization_snapshot=list(graph_run.authorization_snapshot),
            created_at=now,
            completed_at=now,
        )
        session.add(row)
        session.flush()
        session.add(
            StoryOptDependency(
                run_id=run_id,
                dependency_type="EVENT_GRAPH",
                dependency_id=str(graph_run.id),
                dependency_digest=graph_run.input_digest,
                payload_json={
                    "graph_run_id": str(graph_run.id),
                    "graph_input_digest": graph_run.input_digest.hex(),
                    "graph_algorithm_version": graph_run.algorithm_version,
                },
            )
        )
        session.add(
            StoryOptDependency(
                run_id=run_id,
                dependency_type="ALGORITHM_CONFIG",
                dependency_id=self.service.config.algorithm_version,
                dependency_digest=bytes.fromhex(self.service.config.sha256),
                payload_json={
                    "algorithm_version": self.service.config.algorithm_version,
                    "config_sha256": self.service.config.sha256,
                },
            )
        )
        dependency_identity = graph_run.result_json.get("dependency_identity", {})
        if isinstance(dependency_identity, dict):
            bundles = dependency_identity.get("feature_bundles", [])
            if isinstance(bundles, list):
                for dependency in bundles:
                    if not isinstance(dependency, dict):
                        continue
                    analysis_run_id = dependency.get("analysis_run_id")
                    digest_value = dependency.get("feature_bundle_digest")
                    if analysis_run_id is None or digest_value is None:
                        continue
                    session.add(
                        StoryOptDependency(
                            run_id=run_id,
                            dependency_type="FEATURE_BUNDLE",
                            dependency_id=str(analysis_run_id),
                            dependency_digest=bytes.fromhex(str(digest_value)),
                            payload_json=dict(dependency),
                        )
                    )
        if result.timeline is not None:
            session.add(
                StoryOptDependency(
                    run_id=run_id,
                    dependency_type="INTENT",
                    dependency_id="creation-intent",
                    dependency_digest=bytes.fromhex(result.timeline.intent_digest),
                    payload_json={
                        "intent_digest": result.timeline.intent_digest,
                    },
                )
            )
            music_by_asset = {str(row.asset_id): row for row in story_input.music_assets}
            for music_asset_id in {
                str(row.asset_id)
                for row in result.timeline.audio_tracks
                if row.kind == "MUSIC" and row.asset_id is not None
            }:
                music = music_by_asset[music_asset_id]
                session.add(
                    StoryOptDependency(
                        run_id=run_id,
                        dependency_type="MUSIC",
                        dependency_id=music_asset_id,
                        dependency_digest=bytes.fromhex(music.file_sha256),
                        payload_json={
                            "asset_id": music_asset_id,
                            "music_id": music.music_id,
                            "file_sha256": music.file_sha256,
                            "authorization_ref": music.authorization_ref,
                            "authorization_version": music.authorization_version,
                            "license_id": music.license_id,
                        },
                    )
                )
            for clip in result.timeline.clips:
                session.add(
                    StoryOptTimelineClip(
                        run_id=run_id,
                        clip_id=clip.clip_id,
                        ordinal=clip.ordinal,
                        candidate_id=clip.candidate_id,
                        event_id=clip.event_id,
                        asset_id=clip.asset_id,
                        source_sha256=bytes.fromhex(clip.source_sha256),
                        source_start_us=clip.source_start_us,
                        source_end_us=clip.source_end_us,
                        output_start_us=clip.output_start_us,
                        output_end_us=clip.output_end_us,
                        payload_json=clip.model_dump(mode="json"),
                    )
                )
        return run_id


__all__ = ["StoryOptPipeline"]
