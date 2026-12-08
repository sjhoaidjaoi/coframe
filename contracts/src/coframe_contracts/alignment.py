"""Versioned Phase 04 CoAlign task and read contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from coframe_contracts.media import ContractModel


class AlignmentAssetInput(ContractModel):
    asset_id: UUID
    analysis_run_id: UUID


class AlignmentInput(ContractModel):
    task_type: Literal["CROSS_DEVICE_ALIGNMENT"]
    assets: list[AlignmentAssetInput] = Field(min_length=2, max_length=10)

    @field_validator("assets")
    @classmethod
    def unique_assets(cls, values: list[AlignmentAssetInput]) -> list[AlignmentAssetInput]:
        ids = [row.asset_id for row in values]
        if len(ids) != len(set(ids)):
            raise ValueError("Alignment input assets must be unique")
        return sorted(values, key=lambda row: row.asset_id)


class AlignmentRunStatus(ContractModel):
    schema_version: Literal["coframe.alignment-run-status/v1"] = "coframe.alignment-run-status/v1"
    run_id: UUID
    scope_id: UUID
    task_id: UUID | None
    status: Literal["SUCCEEDED", "PARTIAL", "FAILED", "WITHDRAWN"]
    algorithm_version: str
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    completed_at: datetime | None


class AlignmentRunDetail(ContractModel):
    schema_version: Literal["coframe.alignment-run-detail/v1"] = "coframe.alignment-run-detail/v1"
    run: AlignmentRunStatus
    result: dict[str, object]
    authorization_snapshot: list[dict[str, object]]
    inputs: list[dict[str, object]]
