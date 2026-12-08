"""Versioned StoryOpt task and read contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from coframe_contracts.media import ContractModel


class StoryOptTaskInput(ContractModel):
    task_type: Literal["STORY_OPT"]
    graph_run_id: UUID
    prompt: str = Field(min_length=1, max_length=4_000)
    requested_music_ids: list[str] = Field(default_factory=list, max_length=20)


class StoryOptRunStatus(ContractModel):
    schema_version: Literal["coframe.storyopt-run-status/v1"] = (
        "coframe.storyopt-run-status/v1"
    )
    run_id: UUID
    scope_id: UUID
    task_id: UUID | None
    graph_run_id: UUID
    status: Literal[
        "FEASIBLE",
        "INFEASIBLE",
        "UNKNOWN",
        "INVALID",
        "FAILED",
        "WITHDRAWN",
    ]
    algorithm_version: str
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    completed_at: datetime | None


class StoryOptRunDetail(ContractModel):
    schema_version: Literal["coframe.storyopt-run-detail/v1"] = (
        "coframe.storyopt-run-detail/v1"
    )
    run: StoryOptRunStatus
    result: dict[str, object]
    authorization_snapshot: list[dict[str, object]]
    dependencies: list[dict[str, object]]


__all__ = [
    "StoryOptRunDetail",
    "StoryOptRunStatus",
    "StoryOptTaskInput",
]
