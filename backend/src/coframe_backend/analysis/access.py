"""Unified authorization and integrity checks for derived feature objects."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar, cast
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from coframe_backend.analysis.grants import AnalysisAccessService, AnalysisPurpose
from coframe_backend.analysis.objects import AnalysisObjectStore
from coframe_backend.config import Settings
from coframe_backend.db.models import (
    AnalysisArtifact,
    AnalysisArtifactReference,
    AnalysisFeatureVersion,
    AnalysisGrant,
    AnalysisRun,
    AnalysisRunModule,
)
from coframe_backend.media.errors import MediaError

ModelT = TypeVar("ModelT", bound=BaseModel)


class TrustedArtifactAccess:
    """Read only artifacts with current logical ownership and byte verification."""

    def __init__(self, session: Session, settings: Settings, scope_id: UUID) -> None:
        self.session = session
        self.settings = settings
        self.scope_id = scope_id
        self.access = AnalysisAccessService(settings)
        self.objects = AnalysisObjectStore(settings)

    def require_run(
        self,
        run: AnalysisRun,
        *,
        module: str | None = None,
        lock: bool = True,
    ) -> AnalysisFeatureVersion | None:
        if run.scope_id != self.scope_id or run.lifecycle == "WITHDRAWN":
            raise MediaError(
                code="ANALYSIS_RESULT_UNAVAILABLE",
                message="Analysis result is unavailable",
                status_code=404,
            )
        version: AnalysisFeatureVersion | None = None
        snapshot = [
            row
            for row in run.authorization_snapshot
            if isinstance(row, dict) and row.get("purpose") == "ORIGINAL_READ"
        ]
        if module is not None:
            version = self.session.scalar(
                select(AnalysisFeatureVersion)
                .join(
                    AnalysisRunModule,
                    AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
                )
                .where(
                    AnalysisRunModule.run_id == run.id,
                    AnalysisRunModule.module == module,
                )
            )
            if version is None or version.publication_state != "PUBLISHED":
                raise MediaError(
                    code="ANALYSIS_MODULE_UNAVAILABLE",
                    message="Analysis module result is unavailable",
                    status_code=404,
                )
            snapshot = list(version.authorization_snapshot)
        if not snapshot:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REVOKED",
                message="Original media authorization is unavailable",
                status_code=403,
            )
        self._require_snapshot(
            snapshot,
            asset_id=run.asset_id,
            scope_id=run.scope_id,
            lock=lock,
        )
        return version

    def require_version(
        self,
        version: AnalysisFeatureVersion,
        *,
        lock: bool = True,
    ) -> None:
        if version.scope_id != self.scope_id or version.publication_state != "PUBLISHED":
            raise MediaError(
                code="ANALYSIS_MODULE_UNAVAILABLE",
                message="Analysis module result is unavailable",
                status_code=404,
            )
        self._require_snapshot(
            list(version.authorization_snapshot),
            asset_id=version.asset_id,
            scope_id=version.scope_id,
            lock=lock,
        )

    def _require_snapshot(
        self,
        snapshot: list[dict[str, object]],
        *,
        asset_id: UUID,
        scope_id: UUID,
        lock: bool,
    ) -> None:
        grant_ids: list[UUID] = []
        purposes: set[AnalysisPurpose] = set()
        for row in snapshot:
            try:
                grant_ids.append(UUID(str(row["grant_id"])))
                purposes.add(cast(AnalysisPurpose, str(row["purpose"])))
            except (KeyError, TypeError, ValueError):
                raise MediaError(
                    code="ANALYSIS_AUTHORIZATION_SNAPSHOT_INVALID",
                    message="Analysis authorization snapshot is invalid",
                    status_code=403,
                ) from None
        if not grant_ids:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_SNAPSHOT_INVALID",
                message="Analysis authorization snapshot is empty",
                status_code=403,
            )
        self.access.require(
            self.session,
            grant_ids,
            purposes=purposes,
            asset_id=asset_id,
            scope_id=scope_id,
            lock=lock,
        )

    def read_json(
        self,
        version: AnalysisFeatureVersion,
        artifact_id: UUID,
        *,
        kind: str,
        schema_version: str,
        model_type: type[ModelT] | None = None,
    ) -> Any:
        _reference, _artifact, path = self._validated_artifact(
            version,
            artifact_id,
            kind=kind,
            schema_version=schema_version,
        )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_STRUCTURE_INVALID",
                message="Derived feature object is not valid JSON",
                status_code=409,
            ) from exc
        if not isinstance(document, dict) or document.get("schema_version") != schema_version:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_SCHEMA_INCOMPATIBLE",
                message="Derived feature object schema is incompatible",
                status_code=409,
            )
        return (
            model_type.model_validate_json(json.dumps(document, ensure_ascii=False))
            if model_type is not None
            else document
        )

    def read_json_lines(
        self,
        version: AnalysisFeatureVersion,
        artifact_id: UUID,
        *,
        kind: str = "STRUCTURED_FEATURE",
        schema_version: str = "coframe.frame-index/v1",
    ) -> list[dict[str, Any]]:
        _, _artifact, path = self._validated_artifact(
            version,
            artifact_id,
            kind=kind,
            schema_version=schema_version,
        )
        rows: list[dict[str, Any]] = []
        try:
            with path.open("r", encoding="utf-8", newline="") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("non-object JSONL record")
                    rows.append(row)
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_STRUCTURE_INVALID",
                message="Derived feature object is not valid structured JSONL",
                status_code=409,
            ) from exc
        if not rows:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_STRUCTURE_INVALID",
                message="Derived feature object contains no records",
                status_code=409,
            )
        return rows

    def read_bytes(
        self,
        version: AnalysisFeatureVersion,
        artifact_id: UUID,
        *,
        kind: str,
        schema_version: str,
    ) -> bytes:
        _, _, path = self._validated_artifact(
            version,
            artifact_id,
            kind=kind,
            schema_version=schema_version,
        )
        try:
            return path.read_bytes()
        except OSError as exc:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_UNAVAILABLE",
                message="Derived feature object is unavailable",
                status_code=409,
            ) from exc

    def _validated_artifact(
        self,
        version: AnalysisFeatureVersion,
        artifact_id: UUID,
        *,
        kind: str,
        schema_version: str,
    ) -> tuple[AnalysisArtifactReference, AnalysisArtifact, Path]:
        self.require_version(version, lock=True)
        reference = self.session.scalar(
            select(AnalysisArtifactReference)
            .where(
                AnalysisArtifactReference.feature_version_id == version.id,
                AnalysisArtifactReference.artifact_id == artifact_id,
                AnalysisArtifactReference.scope_id == version.scope_id,
                AnalysisArtifactReference.asset_id == version.asset_id,
                AnalysisArtifactReference.state == "COMMITTED",
            )
            .with_for_update()
        )
        if reference is None:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_UNAVAILABLE",
                message="Derived feature logical reference is unavailable",
                status_code=404,
            )
        grant = self.session.scalar(
            select(AnalysisGrant)
            .where(
                AnalysisGrant.id == reference.authorization_grant_id,
                AnalysisGrant.scope_id == version.scope_id,
                AnalysisGrant.asset_id == version.asset_id,
                AnalysisGrant.purpose == reference.authorization_purpose,
                AnalysisGrant.state == "ACTIVE",
            )
            .with_for_update()
        )
        if grant is None:
            raise MediaError(
                code="ANALYSIS_AUTHORIZATION_REVOKED",
                message="Derived feature authorization is unavailable",
                status_code=403,
            )
        artifact = self.session.get(AnalysisArtifact, artifact_id)
        if (
            artifact is None
            or artifact.scope_id != version.scope_id
            or artifact.state != "COMMITTED"
            or artifact.kind != kind
            or artifact.schema_version != schema_version
            or artifact.size_bytes <= 0
            or artifact.size_bytes > self.settings.analysis_max_artifact_bytes
        ):
            raise MediaError(
                code="ANALYSIS_ARTIFACT_UNAVAILABLE",
                message="Derived feature object is unavailable or incompatible",
                status_code=409,
            )
        expected_prefix = (
            "analysis/"
            + hashlib.sha256(str(version.scope_id).encode("ascii")).hexdigest()[:24]
            + "/"
        )
        if not artifact.object_key.startswith(expected_prefix):
            raise MediaError(
                code="ANALYSIS_ARTIFACT_SCOPE_MISMATCH",
                message="Derived feature object is outside its media scope",
                status_code=403,
            )
        path = self.objects.resolve(artifact.object_key)
        if not self.objects.verify(
            path,
            artifact.sha256.hex(),
            artifact.size_bytes,
        ):
            raise MediaError(
                code="ANALYSIS_ARTIFACT_INTEGRITY_FAILED",
                message="Derived feature object failed size or SHA-256 verification",
                status_code=409,
            )
        return reference, artifact, path
