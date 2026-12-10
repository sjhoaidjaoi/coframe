"""Authorization-consistent read model for persisted CoAlign results."""

from __future__ import annotations

from datetime import UTC
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from coframe_backend.analysis.grants import AnalysisAccessService, AnalysisPurpose
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.db.models import (
    AlignmentInput,
    AlignmentInputDependency,
    AlignmentRun,
    AnalysisFeatureVersion,
)
from coframe_backend.media.errors import MediaError
from coframe_contracts.alignment import AlignmentRunDetail, AlignmentRunStatus


class AlignmentRepository:
    def __init__(
        self,
        session: Session,
        scope_id: UUID,
        access: AnalysisAccessService,
    ) -> None:
        self.session = session
        self.scope_id = scope_id
        self.access = access

    def _run(self, run_id: UUID, *, lock: bool = True) -> AlignmentRun:
        run = self.session.scalar(
            select(AlignmentRun).where(
                AlignmentRun.id == run_id,
                AlignmentRun.scope_id == self.scope_id,
                AlignmentRun.status != "WITHDRAWN",
            )
        )
        if run is None:
            raise MediaError(
                code="ALIGNMENT_RESULT_UNAVAILABLE",
                message="Alignment result is unavailable",
                status_code=404,
            )
        inputs = list(
            self.session.scalars(select(AlignmentInput).where(AlignmentInput.run_id == run.id))
        )
        if len(inputs) < 2:
            raise MediaError(
                code="ALIGNMENT_RESULT_UNAVAILABLE",
                message="Alignment input set is unavailable",
                status_code=404,
            )
        analysis = AnalysisRepository(self.session, self.scope_id, self.access)
        for input_row in inputs:
            analysis._run(input_row.analysis_run_id, lock=lock)
        dependency_query = select(AlignmentInputDependency).where(
            AlignmentInputDependency.run_id == run.id
        )
        if lock:
            dependency_query = dependency_query.with_for_update()
        list(self.session.scalars(dependency_query))
        by_asset: dict[UUID, list[UUID]] = {}
        purposes_by_asset: dict[UUID, set[AnalysisPurpose]] = {}
        for input_row in inputs:
            by_asset[input_row.asset_id] = []
            purposes_by_asset[input_row.asset_id] = set()
            for grant in input_row.authorization_snapshot:
                by_asset[input_row.asset_id].append(UUID(str(grant["grant_id"])))
                purposes_by_asset[input_row.asset_id].add(
                    cast(AnalysisPurpose, str(grant["purpose"]))
                )
        for input_row in inputs:
            self.access.require(
                self.session,
                by_asset[input_row.asset_id],
                purposes=purposes_by_asset[input_row.asset_id],
                asset_id=input_row.asset_id,
                scope_id=self.scope_id,
                lock=lock,
            )
            versions = list(
                self.session.scalars(
                    select(AnalysisFeatureVersion.publication_state).where(
                        AnalysisFeatureVersion.id.in_(
                            UUID(value) for value in input_row.feature_version_ids
                        )
                    )
                )
            )
            if len(versions) != len(input_row.feature_version_ids) or any(
                state != "PUBLISHED" for state in versions
            ):
                raise MediaError(
                    code="ALIGNMENT_DEPENDENCY_INVALID",
                    message="Alignment feature dependency is unavailable",
                    status_code=403,
                )
        return run

    def detail(self, run_id: UUID) -> AlignmentRunDetail:
        run = self._run(run_id)
        inputs = list(
            self.session.scalars(
                select(AlignmentInput)
                .where(AlignmentInput.run_id == run.id)
                .order_by(AlignmentInput.asset_id)
            )
        )
        return AlignmentRunDetail(
            run=AlignmentRunStatus(
                run_id=run.id,
                scope_id=run.scope_id,
                task_id=run.task_id,
                status=cast(Any, run.status),
                algorithm_version=run.algorithm_version,
                config_sha256=run.config_sha256.hex(),
                input_digest=run.input_digest.hex(),
                created_at=run.created_at.replace(tzinfo=UTC),
                completed_at=(
                    run.completed_at.replace(tzinfo=UTC) if run.completed_at is not None else None
                ),
            ),
            result=dict(run.result_json),
            authorization_snapshot=list(run.authorization_snapshot),
            inputs=[
                {
                    "asset_id": str(row.asset_id),
                    "analysis_run_id": str(row.analysis_run_id),
                    "feature_bundle_digest": row.feature_bundle_digest.hex(),
                    "feature_version_ids": list(row.feature_version_ids),
                    "authorization_snapshot": list(row.authorization_snapshot),
                }
                for row in inputs
            ],
        )
