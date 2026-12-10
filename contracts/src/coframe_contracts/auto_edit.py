"""Versioned end-to-end automatic edit orchestration contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from coframe_contracts.media import ContractModel

AutoEditStage = Literal[
    "ANALYSIS",
    "ALIGNMENT",
    "EVENT_GRAPH",
    "STORY_OPT",
    "RENDER",
    "COMPLETE",
    "FAILED",
]


class AutoEditTaskInput(ContractModel):
    task_type: Literal["AUTO_EDIT"]
    asset_ids: list[UUID] = Field(min_length=1, max_length=10)
    prompt: str = Field(min_length=1, max_length=4_000)
    requested_music_ids: list[str] = Field(default_factory=list, max_length=20)


class AutoEditRunStatus(ContractModel):
    schema_version: Literal["coframe.auto-edit-status/v1"] = "coframe.auto-edit-status/v1"
    run_id: UUID
    scope_id: UUID
    task_id: UUID
    status: Literal[
        "RUNNING",
        "SUCCEEDED",
        "INFEASIBLE",
        "FAILED",
        "CANCELLED",
        "WITHDRAWN",
    ]
    stage: AutoEditStage
    progress: int = Field(ge=0, le=100)
    asset_ids: list[UUID]
    prompt: str
    requested_music_ids: list[str]
    analysis_task_ids: dict[str, UUID]
    analysis_run_ids: dict[str, UUID]
    alignment_task_id: UUID | None
    alignment_run_id: UUID | None
    eventgraph_task_id: UUID | None
    eventgraph_run_id: UUID | None
    storyopt_task_id: UUID | None
    storyopt_run_id: UUID | None
    render_task_id: UUID | None
    render_run_id: UUID | None
    timings: dict[str, int] = Field(default_factory=dict)
    error_code: str | None
    error_summary: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class AutoEditRunDetail(ContractModel):
    schema_version: Literal["coframe.auto-edit-detail/v1"] = "coframe.auto-edit-detail/v1"
    run: AutoEditRunStatus
    child_tasks: dict[str, dict[str, object]]


__all__ = [
    "AutoEditRunDetail",
    "AutoEditRunStatus",
    "AutoEditStage",
    "AutoEditTaskInput",
]
