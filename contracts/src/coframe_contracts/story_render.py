"""Executable Phase 07 render plan derived from a validated StoryTimeline."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from itertools import pairwise
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from coframe_contracts.edit import OutputProfile
from coframe_contracts.media import ContractModel


class StoryRenderClip(ContractModel):
    schema_version: Literal["coframe.story-render-clip/v1"] = "coframe.story-render-clip/v1"
    clip_id: str
    candidate_id: str
    asset_id: UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    video_stream_index: int = Field(ge=0, le=31)
    audio_stream_index: int | None = Field(default=None, ge=0, le=31)
    source_start_us: int = Field(ge=0)
    source_end_us: int = Field(gt=0)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    output_start_frame: int = Field(ge=0)
    output_end_frame: int = Field(gt=0)
    preserve_original_audio: bool
    source_volume_millibels: int = Field(ge=-6_000, le=12_000)
    filter_preset: Literal["NATURAL", "WARM", "COOL", "MONO"]
    filter_parameters: dict[str, float]
    motion_effect: Literal["NONE", "PUSH_IN", "PUSH_OUT"] = "NONE"
    fade_in_frames: int = Field(ge=0)
    fade_out_frames: int = Field(ge=0)
    authorization_refs: tuple[str, ...]

    @model_validator(mode="after")
    def validate_mapping(self) -> StoryRenderClip:
        if self.source_end_us <= self.source_start_us:
            raise ValueError("Render clip source range must be nonempty")
        if self.output_end_frame <= self.output_start_frame:
            raise ValueError("Render clip output frame range must be nonempty")
        if self.output_end_us <= self.output_start_us:
            raise ValueError("Render clip output time range must be nonempty")
        if self.source_end_us - self.source_start_us != self.output_end_us - self.output_start_us:
            raise ValueError("Phase 07 render clips use an exact 1:1 time mapping")
        if self.fade_in_frames + self.fade_out_frames > (
            self.output_end_frame - self.output_start_frame
        ):
            raise ValueError("Render clip fades exceed the mapped output")
        if self.audio_stream_index is not None and not self.preserve_original_audio:
            raise ValueError("Disabled original audio cannot expose a stream")
        return self


class StoryRenderTransition(ContractModel):
    schema_version: Literal["coframe.story-render-transition/v1"] = (
        "coframe.story-render-transition/v1"
    )
    transition_id: str
    from_clip_id: str
    to_clip_id: str
    kind: Literal["HARD_CUT", "FADE", "DISSOLVE"]
    overlap_us: int = Field(ge=0, le=2_000_000)
    overlap_frames: int = Field(ge=0)
    filter_name: Literal["cut", "fade", "fadeblack"]
    evidence_refs: tuple[str, ...]

    @model_validator(mode="after")
    def validate_kind(self) -> StoryRenderTransition:
        if self.kind == "HARD_CUT" and (
            self.overlap_us != 0 or self.overlap_frames != 0 or self.filter_name != "cut"
        ):
            raise ValueError("Hard cuts require zero overlap")
        if self.kind == "DISSOLVE" and self.filter_name != "fade":
            raise ValueError("Dissolve transitions require the xfade filter")
        if self.kind == "FADE" and self.filter_name != "fadeblack":
            raise ValueError("Fade transitions require fade-through-black")
        if self.kind != "HARD_CUT" and (self.overlap_us <= 0 or self.overlap_frames <= 0):
            raise ValueError("Non-zero transitions require positive overlap")
        return self


class StoryRenderAudioTrack(ContractModel):
    schema_version: Literal["coframe.story-render-audio/v1"] = "coframe.story-render-audio/v1"
    track_id: str
    kind: Literal["ORIGINAL", "MUSIC"]
    asset_id: UUID | None = None
    source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    stream_index: int | None = Field(default=None, ge=0, le=31)
    source_start_us: int = Field(ge=0)
    source_end_us: int | None = Field(default=None, gt=0)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    output_start_frame: int = Field(ge=0)
    output_end_frame: int = Field(gt=0)
    loop_source: bool = False
    volume_millibels: int = Field(ge=-6_000, le=12_000)
    duck_under_speech: bool = False
    fade_in_us: int = Field(ge=0)
    fade_out_us: int = Field(ge=0)
    authorization_ref: str | None = None


class StoryRenderSubtitle(ContractModel):
    schema_version: Literal["coframe.story-render-subtitle/v1"] = "coframe.story-render-subtitle/v1"
    subtitle_id: str
    text: str = Field(min_length=1, max_length=4_096)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    output_start_frame: int = Field(ge=0)
    output_end_frame: int = Field(gt=0)
    requires_confirmation: bool
    authorization_ref: str
    style: Literal["CLEAN_LOWER_CENTER"] = "CLEAN_LOWER_CENTER"


class StoryRenderTextOverlay(ContractModel):
    schema_version: Literal["coframe.story-render-text/v1"] = "coframe.story-render-text/v1"
    overlay_id: str
    text: str = Field(min_length=1, max_length=240)
    output_start_us: int = Field(ge=0)
    output_end_us: int = Field(gt=0)
    style: Literal["TITLE", "CHAPTER", "CLOSING"]
    narrative_beat: str

    @model_validator(mode="after")
    def validate_interval(self) -> StoryRenderTextOverlay:
        if self.output_end_us <= self.output_start_us:
            raise ValueError("Text overlay intervals must be nonempty")
        return self


class StoryRenderPlan(ContractModel):
    schema_version: Literal["coframe.story-render-plan/v1"] = "coframe.story-render-plan/v1"
    plan_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    timeline_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    timeline_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_scope: str = Field(min_length=1, max_length=64)
    output: OutputProfile
    total_duration_us: int = Field(gt=0)
    total_frames: int = Field(gt=0)
    clips: tuple[StoryRenderClip, ...] = Field(min_length=1)
    transitions: tuple[StoryRenderTransition, ...]
    audio_tracks: tuple[StoryRenderAudioTrack, ...]
    subtitles: tuple[StoryRenderSubtitle, ...]
    text_overlays: tuple[StoryRenderTextOverlay, ...] = ()
    source_authorization_refs: tuple[str, ...]
    supported_effects: tuple[str, ...]
    unsupported_effects: tuple[str, ...] = ()
    quantization_error_us: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_plan(self) -> StoryRenderPlan:
        if len({row.clip_id for row in self.clips}) != len(self.clips):
            raise ValueError("Render clip IDs must be unique")
        if self.clips[0].output_start_frame != 0:
            raise ValueError("The first render clip must start at frame zero")
        if self.clips[-1].output_end_frame != self.total_frames:
            raise ValueError("Render frame total must equal the final clip end")
        expected_pairs = {(left.clip_id, right.clip_id) for left, right in pairwise(self.clips)}
        if {(row.from_clip_id, row.to_clip_id) for row in self.transitions} != expected_pairs:
            raise ValueError("Render transitions must cover every adjacent clip pair")
        expected_us = round(
            self.total_frames * self.output.fps_denominator * 1_000_000 / self.output.fps_numerator
        )
        if abs(expected_us - self.total_duration_us) > self.quantization_error_us:
            raise ValueError("Quantized duration exceeds the declared error")
        return self

    @property
    def sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json", exclude={"plan_id"}),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


class StoryRenderRunStatus(ContractModel):
    schema_version: Literal["coframe.story-render-status/v1"] = "coframe.story-render-status/v1"
    render_id: UUID
    scope_id: UUID
    task_id: UUID | None
    storyopt_run_id: UUID
    plan_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["RUNNING", "SUCCEEDED", "FAILED", "WITHDRAWN"]
    output_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    output_size_bytes: int | None = Field(default=None, gt=0)
    validation: dict[str, object] | None = None
    timings: dict[str, object]
    error_code: str | None = None
    error_summary: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class StoryRenderTaskInput(ContractModel):
    task_type: Literal["STORY_RENDER"]
    storyopt_run_id: UUID


class StoryRenderRunDetail(ContractModel):
    schema_version: Literal["coframe.story-render-detail/v1"] = "coframe.story-render-detail/v1"
    run: StoryRenderRunStatus
    plan: StoryRenderPlan
    source_authorization_refs: tuple[str, ...]


__all__ = [
    "StoryRenderAudioTrack",
    "StoryRenderClip",
    "StoryRenderPlan",
    "StoryRenderRunDetail",
    "StoryRenderRunStatus",
    "StoryRenderSubtitle",
    "StoryRenderTaskInput",
    "StoryRenderTextOverlay",
    "StoryRenderTransition",
]
