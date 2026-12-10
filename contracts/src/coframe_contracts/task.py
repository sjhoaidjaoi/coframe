"""Versioned local media task requests and status."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from coframe_contracts.alignment import AlignmentInput
from coframe_contracts.auto_edit import AutoEditTaskInput
from coframe_contracts.derivative import DerivativeProfile
from coframe_contracts.edit import EditPlan
from coframe_contracts.eventgraph import EventGraphInput
from coframe_contracts.media import ContractModel
from coframe_contracts.story_render import StoryRenderTaskInput
from coframe_contracts.storyopt import StoryOptTaskInput

TASK_SCHEMA: Literal["coframe.media-task/v1"] = "coframe.media-task/v1"


class TaskState(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    VALIDATING = "VALIDATING"
    RETRY_WAIT = "RETRY_WAIT"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class TaskStage(StrEnum):
    WAITING = "WAITING"
    SOURCE_VALIDATION = "SOURCE_VALIDATION"
    FFMPEG = "FFMPEG"
    SHOT_ANALYSIS = "SHOT_ANALYSIS"
    QUALITY_ANALYSIS = "QUALITY_ANALYSIS"
    KEYFRAME_ANALYSIS = "KEYFRAME_ANALYSIS"
    AUDIO_ANALYSIS = "AUDIO_ANALYSIS"
    SENSE_ANALYSIS = "SENSE_ANALYSIS"
    ALIGNMENT = "ALIGNMENT"
    ALIGNMENT_PUBLICATION = "ALIGNMENT_PUBLICATION"
    EVENT_GRAPH = "EVENT_GRAPH"
    EVENT_GRAPH_PUBLICATION = "EVENT_GRAPH_PUBLICATION"
    STORY_OPT = "STORY_OPT"
    STORY_OPT_PUBLICATION = "STORY_OPT_PUBLICATION"
    STORY_RENDER = "STORY_RENDER"
    AUTO_EDIT = "AUTO_EDIT"
    FEATURE_VALIDATION = "FEATURE_VALIDATION"
    ANALYSIS_PUBLICATION = "ANALYSIS_PUBLICATION"
    OUTPUT_VALIDATION = "OUTPUT_VALIDATION"
    FILE_PUBLICATION = "FILE_PUBLICATION"
    DATABASE_PERSISTENCE = "DATABASE_PERSISTENCE"
    COMPLETE = "COMPLETE"


class ImportInput(ContractModel):
    task_type: Literal["MEDIA_IMPORT"]
    manifest_entry: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ThumbnailInput(ContractModel):
    task_type: Literal["THUMBNAIL_GENERATION"]
    asset_id: UUID
    profile: DerivativeProfile

    @field_validator("profile")
    @classmethod
    def check_thumbnail(cls, profile: DerivativeProfile) -> DerivativeProfile:
        if profile.kind != "thumbnail":
            raise ValueError("A thumbnail profile is required")
        return profile


class ProxyInput(ContractModel):
    task_type: Literal["PROXY_GENERATION"]
    asset_id: UUID
    profile: DerivativeProfile

    @field_validator("profile")
    @classmethod
    def check_proxy(cls, profile: DerivativeProfile) -> DerivativeProfile:
        if profile.kind != "proxy":
            raise ValueError("A proxy profile is required")
        return profile


class RenderInput(ContractModel):
    task_type: Literal["EDIT_RENDER"]
    plan: EditPlan


class ValidationInput(ContractModel):
    task_type: Literal["MEDIA_VALIDATION"]
    target: Literal["MEDIA", "RENDER"]
    id: UUID


AnalysisModule = Literal[
    "COSHOT",
    "COKEY",
    "COQUALITY",
    "COAUDIO",
    "COSENSE_VISUAL",
    "COSENSE_SEMANTIC",
    "COSENSE_ASR",
]
DEFAULT_ANALYSIS_MODULES: tuple[AnalysisModule, ...] = (
    "COSHOT",
    "COKEY",
    "COQUALITY",
    "COAUDIO",
    "COSENSE_VISUAL",
    "COSENSE_SEMANTIC",
)
CORE_ANALYSIS_MODULES = frozenset(DEFAULT_ANALYSIS_MODULES)


class AnalysisInput(ContractModel):
    """A server-authorized request; authorization references are never accepted here."""

    task_type: Literal["MULTIMODAL_ANALYSIS"]
    asset_id: UUID
    requested_modules: list[AnalysisModule] = Field(
        default_factory=lambda: list(DEFAULT_ANALYSIS_MODULES),
        min_length=1,
        max_length=7,
    )
    asr_requested: bool = False
    visual_model_requested: bool = True

    @field_validator("requested_modules")
    @classmethod
    def canonical_modules(cls, values: list[AnalysisModule]) -> list[AnalysisModule]:
        if len(values) != len(set(values)):
            raise ValueError("Requested analysis modules must be unique")
        return sorted(values)

    @model_validator(mode="after")
    def validate_asr_request(self) -> "AnalysisInput":
        requested = set(self.requested_modules)
        if not CORE_ANALYSIS_MODULES.issubset(requested):
            missing = sorted(CORE_ANALYSIS_MODULES - requested)
            raise ValueError(
                "Phase 03.6 unified analysis requires the core modules: " + ",".join(missing)
            )
        if self.asr_requested and "COSENSE_ASR" not in self.requested_modules:
            raise ValueError("ASR cannot be requested without the COSENSE_ASR module")
        return self


TaskInput = Annotated[
    ImportInput
    | ThumbnailInput
    | ProxyInput
    | RenderInput
    | ValidationInput
    | AnalysisInput
    | AlignmentInput
    | EventGraphInput
    | StoryOptTaskInput
    | StoryRenderTaskInput
    | AutoEditTaskInput,
    Field(discriminator="task_type"),
]


class TaskSubmission(ContractModel):
    schema_version: Literal["coframe.media-task/v1"] = TASK_SCHEMA
    media_scope: str = Field(min_length=1, max_length=64)
    input: TaskInput
    dependencies: list[UUID] = Field(default_factory=list, max_length=16)
    priority: int = Field(default=0, ge=0, le=9)
    max_retries: int = Field(default=2, ge=0, le=4)


class TaskStatus(ContractModel):
    schema_version: Literal["coframe.media-task/v1"] = TASK_SCHEMA
    task_id: UUID
    task_type: str
    media_scope: str
    state: TaskState
    stage: TaskStage
    progress: int | None
    attempt: int
    max_retries: int
    worker_id: str | None
    lease_expires_at: datetime | None
    cancel_requested: bool
    result_id: UUID | None
    error_code: str | None
    error_message: str | None
    available_at: datetime
    created_at: datetime
    started_at: datetime | None
    updated_at: datetime
    completed_at: datetime | None


class TaskEvent(ContractModel):
    schema_version: Literal["coframe.media-task/v1"] = TASK_SCHEMA
    sequence: int
    attempt: int
    worker_id: str | None
    state: TaskState
    stage: TaskStage
    progress: int | None
    error_code: str | None
    created_at: datetime
