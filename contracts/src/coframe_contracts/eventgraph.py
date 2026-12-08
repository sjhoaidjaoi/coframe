"""Versioned Phase 05 EventGraph task and read contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationInfo, field_validator

from coframe_contracts.media import ContractModel


class EventGraphConstraintInput(ContractModel):
    source_shot_id: str = Field(min_length=1, max_length=200)
    target_shot_id: str = Field(min_length=1, max_length=200)
    relation: Literal["SAME_EVENT", "DIFFERENT_EVENT", "BEFORE", "AFTER"]
    source_ref: str = Field(min_length=1, max_length=200)

    @field_validator("target_shot_id")
    @classmethod
    def no_self_constraint(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("source_shot_id") == value:
            raise ValueError("EventGraph constraints cannot be self-referential")
        return value


class EventGraphInput(ContractModel):
    """An alignment-bound event graph request.

    Asset and analysis-run identities are resolved from the persisted alignment
    run; clients cannot smuggle a different feature set into this request.
    """

    task_type: Literal["EVENT_GRAPH"]
    alignment_run_id: UUID
    prior_graph_run_id: UUID | None = None
    constraints: list[EventGraphConstraintInput] = Field(
        default_factory=list,
        max_length=100,
    )


class EventGraphRunStatus(ContractModel):
    schema_version: Literal["coframe.eventgraph-run-status/v1"] = (
        "coframe.eventgraph-run-status/v1"
    )
    run_id: UUID
    scope_id: UUID
    task_id: UUID | None
    alignment_run_id: UUID
    prior_graph_run_id: UUID | None
    status: Literal[
        "OK",
        "PARTIAL",
        "CONSTRAINT_CONFLICT",
        "PAIR_BUDGET_EXCEEDED",
        "FAILED",
        "WITHDRAWN",
    ]
    algorithm_version: str
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    completed_at: datetime | None


class EventGraphRunDetail(ContractModel):
    schema_version: Literal["coframe.eventgraph-run-detail/v1"] = (
        "coframe.eventgraph-run-detail/v1"
    )
    run: EventGraphRunStatus
    result: dict[str, object]
    authorization_snapshot: list[dict[str, object]]
    inputs: list[dict[str, object]]


__all__ = [
    "EventGraphConstraintInput",
    "EventGraphInput",
    "EventGraphRunDetail",
    "EventGraphRunStatus",
]
