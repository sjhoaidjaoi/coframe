"""Versioned local media task requests and status."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

from coframe_contracts.derivative import DerivativeProfile
from coframe_contracts.edit import EditPlan
from coframe_contracts.media import ContractModel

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


TaskInput = Annotated[
    ImportInput | ThumbnailInput | ProxyInput | RenderInput | ValidationInput,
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
