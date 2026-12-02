"""Pre-render edit-plan authorization, stream, time, and resource validation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from coframe_backend.config import Settings
from coframe_backend.db.models import MediaAsset, MediaMetadata
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.derivative_engine import frame_times
from coframe_backend.media.errors import MediaError
from coframe_backend.media.runner import MediaToolRunner
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.timeline import SourceFrameTimeline, output_frame_at_us
from coframe_contracts.edit import (
    EditPlan,
    EditPlanValidation,
    ValidationIssue,
)
from coframe_contracts.media import MediaProbeResult, VideoStreamProbe


def canonical_plan_hash(plan: EditPlan) -> str:
    payload = json.dumps(
        plan.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class ValidatedEditPlan:
    plan: EditPlan
    plan_hash: str
    sources: dict[str, tuple[MediaAsset, Path, MediaProbeResult, SourceFrameTimeline]]
    validation: EditPlanValidation


class EditPlanValidator:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        *,
        runner: MediaToolRunner | None = None,
        storage: MediaStorage | None = None,
    ):
        self.settings = settings
        self.sessions = create_session_factory(engine)
        self.storage = storage or MediaStorage(settings)
        self.runner = runner or MediaToolRunner(settings)
        self.resolver = MediaSourceResolver(settings, self.storage)

    def validate(
        self,
        plan: EditPlan,
        *,
        lock: bool = False,
        session: Session | None = None,
    ) -> ValidatedEditPlan:
        if session is not None:
            return self._validate(plan, session, lock=lock)
        with self.sessions() as owned:
            return self._validate(plan, owned, lock=lock)

    def _validate(self, plan: EditPlan, session: Session, *, lock: bool) -> ValidatedEditPlan:
        issues: list[ValidationIssue] = []
        plan_hash = canonical_plan_hash(plan)
        if plan.media_scope != self.settings.resolved_media_scope_code:
            issues.append(
                ValidationIssue(
                    code="CROSS_SCOPE_PLAN",
                    message="Edit plan scope does not match the configured media scope",
                )
            )
        if len(plan.clips) > self.settings.media_max_edit_clips:
            issues.append(
                ValidationIssue(
                    code="TOO_MANY_CLIPS",
                    message="Edit plan exceeds the configured clip limit",
                )
            )
        if plan.total_duration_us > self.settings.media_max_render_duration_us:
            issues.append(
                ValidationIssue(
                    code="TIMELINE_TOO_LONG",
                    message="Edit plan exceeds the configured render duration limit",
                )
            )
        expected_frames = output_frame_at_us(
            plan.total_duration_us,
            plan.output.fps_numerator,
            plan.output.fps_denominator,
        )
        if expected_frames > self.settings.media_max_render_frames:
            issues.append(
                ValidationIssue(
                    code="TIMELINE_FRAME_LIMIT",
                    message="Edit plan exceeds the configured output frame limit",
                )
            )

        asset_ids = list(dict.fromkeys(clip.asset_id for clip in plan.clips))
        resolved: dict[str, tuple[MediaAsset, Path, MediaProbeResult, SourceFrameTimeline]] = {}
        for asset_id in asset_ids:
            try:
                asset, path = self.resolver.resolve(session, asset_id, lock=lock)
                metadata_row = session.get(MediaMetadata, asset_id)
                if metadata_row is None:
                    raise MediaError(
                        code="MEDIA_METADATA_MISSING",
                        message="Media metadata is missing",
                        status_code=500,
                    )
                metadata = MediaProbeResult.model_validate(metadata_row.metadata_json)
                clip = next(item for item in plan.clips if item.asset_id == asset_id)
                video = next(
                    (
                        item
                        for item in metadata.video_streams
                        if item.stream_index == clip.video_stream_index
                    ),
                    None,
                )
                if video is None or video.attached_picture:
                    raise MediaError(
                        code="VIDEO_STREAM_NOT_FOUND",
                        message="Requested video stream is not editable",
                    )
                pts, relative = frame_times(self.runner, path, video)
                if not relative:
                    raise MediaError(
                        code="SOURCE_HAS_NO_DISPLAY_FRAMES",
                        message="Source has no displayed video frames",
                    )
                resolved[str(asset_id)] = (
                    asset,
                    path,
                    metadata,
                    SourceFrameTimeline(video, tuple(pts), tuple(relative)),
                )
            except MediaError as exc:
                issues.append(
                    ValidationIssue(
                        code=exc.code,
                        message=exc.message,
                        asset_id=asset_id,
                        severity="ERROR",
                    )
                )

        declared_refs = set(plan.source_authorization_refs)
        for clip in plan.clips:
            source_item = resolved.get(str(clip.asset_id))
            if source_item is None:
                continue
            asset, _path, metadata, timeline = source_item
            if asset.authorization_reference not in declared_refs:
                issues.append(
                    ValidationIssue(
                        code="PLAN_AUTHORIZATION_REFERENCE_MISMATCH",
                        message="Plan does not include the source authorization reference",
                        clip_id=clip.clip_id,
                        asset_id=clip.asset_id,
                    )
                )
            video = timeline.probe
            self._validate_video(video, clip.clip_id, clip.asset_id, issues)
            duration = video.duration_us or metadata.file.duration_us
            if duration is None or clip.source_range.end_us > duration:
                issues.append(
                    ValidationIssue(
                        code="SOURCE_RANGE_OUT_OF_BOUNDS",
                        message="Requested source range exceeds the selected video stream",
                        clip_id=clip.clip_id,
                        asset_id=clip.asset_id,
                    )
                )
            if clip.source_range.start_us >= timeline.relative_us[-1]:
                issues.append(
                    ValidationIssue(
                        code="SOURCE_RANGE_NO_FRAMES",
                        message="Requested source range has no displayed video frames",
                        clip_id=clip.clip_id,
                        asset_id=clip.asset_id,
                    )
                )
            if clip.audio_stream_index is not None:
                audio = next(
                    (
                        item
                        for item in metadata.audio_streams
                        if item.stream_index == clip.audio_stream_index
                    ),
                    None,
                )
                if audio is None:
                    issues.append(
                        ValidationIssue(
                            code="AUDIO_STREAM_NOT_FOUND",
                            message="Requested audio stream does not exist",
                            clip_id=clip.clip_id,
                            asset_id=clip.asset_id,
                        )
                    )
                elif audio.channels not in (1, 2):
                    issues.append(
                        ValidationIssue(
                            code="AUDIO_LAYOUT_UNSUPPORTED",
                            message="Only mono and stereo source audio are supported",
                            clip_id=clip.clip_id,
                            asset_id=clip.asset_id,
                        )
                    )
            for warning in metadata.warnings:
                if warning in {"CADENCE_UNKNOWN", "LEADING_FRAME_TIMESTAMP_ANOMALY"}:
                    issues.append(
                        ValidationIssue(
                            code=warning,
                            message="Source timing requires explicit frame mapping",
                            clip_id=clip.clip_id,
                            asset_id=clip.asset_id,
                            severity="WARNING",
                        )
                    )

        duration_seconds = plan.total_duration_us / 1_000_000
        fps = plan.output.fps_numerator / plan.output.fps_denominator
        estimated = math.ceil(
            duration_seconds * (plan.output.width * plan.output.height * fps * 0.12 + 192_000) / 8
        )
        try:
            self.storage.check_capacity(estimated)
        except MediaError as exc:
            issues.append(ValidationIssue(code=exc.code, message=exc.message))

        has_errors = any(item.severity == "ERROR" for item in issues)
        validation = EditPlanValidation(
            status="INVALID" if has_errors else "VALID",
            issues=issues,
            plan_hash=plan_hash,
            source_count=len(resolved),
            clip_count=len(plan.clips),
            total_duration_us=plan.total_duration_us,
            estimated_output_bytes=estimated,
        )
        if has_errors:
            raise MediaError(
                code="EDIT_PLAN_VALIDATION_FAILED",
                message="Edit plan validation failed",
                details={"validation": validation.model_dump(mode="json")},
            )
        return ValidatedEditPlan(plan, plan_hash, resolved, validation)

    @staticmethod
    def _validate_video(
        video: VideoStreamProbe,
        clip_id: str,
        asset_id: UUID,
        issues: list[ValidationIssue],
    ) -> None:
        if video.hdr_status == "HDR" or video.color_transfer in {"smpte2084", "arib-std-b67"}:
            issues.append(
                ValidationIssue(
                    code="HDR_INPUT_UNSUPPORTED",
                    message="HDR input is not supported by the Phase 02.3 SDR renderer",
                    clip_id=clip_id,
                    asset_id=asset_id,
                )
            )
        if video.color_primaries == "bt2020" or (video.bit_depth or 8) > 8:
            issues.append(
                ValidationIssue(
                    code="WIDE_GAMUT_INPUT_UNSUPPORTED",
                    message="Wide-gamut or greater-than-8-bit input is unsupported",
                    clip_id=clip_id,
                    asset_id=asset_id,
                )
            )
        if video.rotation_degrees not in (0, 90, -90, 180):
            issues.append(
                ValidationIssue(
                    code="UNSUPPORTED_DISPLAY_TRANSFORM",
                    message="Rotation is outside the supported display transform set",
                    clip_id=clip_id,
                    asset_id=asset_id,
                )
            )
        for matrix in video.display_matrix:
            rows = re.findall(
                r"[0-9a-fA-F]{8}:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)",
                str(matrix.get("displaymatrix", "")),
            )
            if len(rows) != 3:
                issues.append(
                    ValidationIssue(
                        code="UNSUPPORTED_DISPLAY_TRANSFORM",
                        message="Display Matrix cannot be interpreted safely",
                        clip_id=clip_id,
                        asset_id=asset_id,
                    )
                )
                return
            a, b, u, c, d, w, _, _, z = (int(number) for row in rows for number in row)
            canonical = {
                0: (65536, 0, 0, 65536),
                90: (0, -65536, 65536, 0),
                -90: (0, 65536, -65536, 0),
                180: (-65536, 0, 0, -65536),
            }
            if (a, b, c, d) != canonical[video.rotation_degrees] or (u, w, z) != (
                0,
                0,
                1 << 30,
            ):
                issues.append(
                    ValidationIssue(
                        code="UNSUPPORTED_DISPLAY_TRANSFORM",
                        message="Complex or inconsistent Display Matrix is unsupported",
                        clip_id=clip_id,
                        asset_id=asset_id,
                    )
                )
                return
