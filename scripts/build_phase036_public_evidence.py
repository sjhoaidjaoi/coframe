"""Materialize bounded Phase 03.6 review evidence from the existing test database."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from coframe_backend.analysis.objects import AnalysisObjectStore
from coframe_backend.config import PROJECT_ROOT, get_settings
from coframe_backend.db.engine import create_database_engine
from coframe_backend.db.models import (
    AnalysisArtifact,
    AnalysisAudioRun,
    AnalysisFeatureVersion,
    AnalysisGrant,
    AnalysisKeyframe,
    AnalysisQualityWindow,
    AnalysisRun,
    AnalysisRunModule,
    AnalysisSemanticFeature,
    AnalysisShot,
    AnalysisTranscriptSegment,
    AnalysisVisualFeature,
    MediaScope,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.main import create_app


def _json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _api_samples(
    settings: Any,
    engine: Any,
    *,
    asset_id: UUID,
    run_id: UUID,
) -> dict[str, object]:
    app = create_app(
        settings.model_copy(update={"analysis_api_enabled": True}),
        engine,
    )
    requests = (
        ("GET", f"/api/v1/analysis/runs/{run_id}", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/shots?limit=3", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/keyframes?limit=3", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/quality?limit=3", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/audio", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/semantics?limit=3", {}),
        ("GET", f"/api/v1/analysis/runs/{run_id}/transcript?limit=3", {}),
        ("GET", f"/api/v1/analysis/media/{asset_id}/versions?limit=5", {}),
    )
    samples = []
    with TestClient(app) as client:
        for method, path, headers in requests:
            response = client.request(method, path, headers=headers)
            try:
                body: object = response.json()
            except ValueError:
                body = {"non_json_response": True}
            samples.append(
                {
                    "request": {
                        "method": method,
                        "path": path,
                        "host_class": "loopback_testclient",
                        "headers": headers,
                    },
                    "response": {
                        "status_code": response.status_code,
                        "content_type": response.headers.get("content-type"),
                        "cache_control": response.headers.get("cache-control"),
                        "body": body,
                    },
                }
            )
    return {
        "schema_version": "coframe.phase036-api-samples/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "note": (
            "Captured from the persisted Phase 03.6 run after ASR and audio-purpose "
            "withdrawal; revoked modules return errors while independent modules remain readable."
        ),
        "samples": samples,
    }


def _database_evidence(
    settings: Any,
    engine: Any,
    scope: MediaScope,
    run: AnalysisRun,
) -> dict[str, object]:
    sessions = create_session_factory(engine)
    artifact_store = AnalysisObjectStore(settings)
    with sessions() as session:
        revision = session.scalar(text("SELECT version_num FROM alembic_version"))
        server_version = session.scalar(text("SELECT VERSION()"))
        table_names = list(
            session.scalars(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema=DATABASE() AND table_name LIKE 'analysis_%' "
                    "ORDER BY table_name"
                )
            )
        )
        foreign_keys = session.scalar(
            text(
                "SELECT COUNT(*) FROM information_schema.referential_constraints "
                "WHERE constraint_schema=DATABASE() AND table_name LIKE 'analysis_%'"
            )
        )
        indexes = session.scalar(
            text(
                "SELECT COUNT(DISTINCT index_name) FROM information_schema.statistics "
                "WHERE table_schema=DATABASE() AND table_name LIKE 'analysis_%'"
            )
        )
        artifacts = list(
            session.scalars(select(AnalysisArtifact).where(AnalysisArtifact.scope_id == scope.id))
        )
        valid_artifacts = 0
        invalid_artifacts = 0
        for artifact in artifacts:
            try:
                path = artifact_store.resolve(artifact.object_key)
                valid = artifact_store.verify(
                    path,
                    artifact.sha256.hex(),
                    artifact.size_bytes,
                )
            except Exception:
                valid = False
            if valid:
                valid_artifacts += 1
            else:
                invalid_artifacts += 1

        def count(model: Any, *conditions: Any) -> int:
            return int(
                session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
            )

        module_rows = session.execute(
            select(AnalysisRunModule, AnalysisFeatureVersion)
            .join(
                AnalysisFeatureVersion,
                AnalysisFeatureVersion.id == AnalysisRunModule.feature_version_id,
            )
            .where(AnalysisRunModule.run_id == run.id)
            .order_by(AnalysisRunModule.module)
        ).all()
        grants = list(
            session.scalars(
                select(AnalysisGrant)
                .where(AnalysisGrant.scope_id == scope.id)
                .order_by(AnalysisGrant.asset_id, AnalysisGrant.purpose)
            )
        )
        run_rows = list(
            session.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.scope_id == scope.id)
                .order_by(AnalysisRun.created_at)
            )
        )
        counts = {
            "analysis_runs_in_scope": len(run_rows),
            "feature_versions_in_run": len(module_rows),
            "shots": 0,
            "keyframes": 0,
            "quality_windows": 0,
            "audio_runs": 0,
            "visual_features": 0,
            "semantic_features": 0,
            "transcript_segments": 0,
            "artifacts": len(artifacts),
            "artifacts_by_kind": dict(Counter(artifact.kind for artifact in artifacts)),
            "artifact_objects_valid": valid_artifacts,
            "artifact_objects_invalid": invalid_artifacts,
        }
        run_modules = []
        module_version_ids = {module.module: version.id for module, version in module_rows}
        for module, version in module_rows:
            run_modules.append(
                {
                    "module": module.module,
                    "cache_hit": module.cache_hit,
                    "state": version.state,
                    "reason_code": version.reason_code,
                    "algorithm_version": version.algorithm_version,
                    "schema_version": version.schema_version,
                    "config_sha256": version.config_sha256.hex(),
                    "cache_key": version.cache_key.hex(),
                    "dependency_digest": version.dependency_digest.hex(),
                    "model_weight_sha256": (
                        version.model_weight_sha256.hex()
                        if version.model_weight_sha256 is not None
                        else None
                    ),
                    "feature_version_id": str(version.id),
                    "publication_state": version.publication_state,
                    "summary": version.summary_json,
                }
            )
        counts["shots"] = count(
            AnalysisShot, AnalysisShot.feature_version_id == module_version_ids["COSHOT"]
        )
        counts["quality_windows"] = count(
            AnalysisQualityWindow,
            AnalysisQualityWindow.feature_version_id == module_version_ids["COQUALITY"],
        )
        counts["keyframes"] = count(
            AnalysisKeyframe,
            AnalysisKeyframe.feature_version_id == module_version_ids["COKEY"],
        )
        counts["audio_runs"] = count(
            AnalysisAudioRun,
            AnalysisAudioRun.feature_version_id == module_version_ids["COAUDIO"],
        )
        counts["visual_features"] = count(
            AnalysisVisualFeature,
            AnalysisVisualFeature.feature_version_id == module_version_ids["COSENSE_VISUAL"],
        )
        counts["semantic_features"] = count(
            AnalysisSemanticFeature,
            AnalysisSemanticFeature.feature_version_id == module_version_ids["COSENSE_SEMANTIC"],
        )
        semantic_ids = select(AnalysisSemanticFeature.id).where(
            AnalysisSemanticFeature.feature_version_id == module_version_ids["COSENSE_SEMANTIC"]
        )
        counts["transcript_segments"] = count(
            AnalysisTranscriptSegment,
            AnalysisTranscriptSegment.semantic_feature_id.in_(semantic_ids),
        )
        grant_rows = [
            {
                "grant_id": str(grant.id),
                "asset_id": str(grant.asset_id),
                "purpose": grant.purpose,
                "version": grant.version,
                "state": grant.state,
                "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
                "revoked_at": grant.revoked_at.isoformat() if grant.revoked_at else None,
            }
            for grant in grants
        ]
        run_summary = [
            {
                "run_id": str(item.id),
                "asset_id": str(item.asset_id),
                "lifecycle": item.lifecycle,
                "requested_modules": item.requested_modules,
                "partial_reasons": item.partial_reasons,
                "metrics": item.metrics_json,
                "created_at": item.created_at.isoformat(),
                "completed_at": item.completed_at.isoformat() if item.completed_at else None,
            }
            for item in run_rows
        ]
    return {
        "schema_version": "coframe.phase036-database-evidence/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "database": settings.db_name,
        "mysql_server": server_version,
        "alembic_revision": revision,
        "analysis_tables": table_names,
        "analysis_foreign_keys": int(foreign_keys or 0),
        "analysis_index_count": int(indexes or 0),
        "scope_id": str(scope.id),
        "scope_code": scope.code,
        "selected_run_id": str(run.id),
        "selected_run_lifecycle": run.lifecycle,
        "selected_run_partial_reasons": run.partial_reasons,
        "feature_versions": run_modules,
        "persistence_counts": counts,
        "grants": grant_rows,
        "runs": run_summary,
        "consistency": {
            "artifact_checks_matched": valid_artifacts,
            "artifact_checks_failed": invalid_artifacts,
            "all_modules_have_versions": len(module_rows) == len(run.requested_modules),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    scope_code = str(summary["scope"])
    run_id = UUID(str(summary["full_run"]["result_id"]))
    base = get_settings()
    run_root = args.summary.parent
    settings = base.model_copy(
        update={
            "media_scope_code": scope_code,
            "analysis_enabled": True,
            "analysis_api_enabled": True,
            "analysis_authorization_manifest": run_root / "analysis-authorization.json",
            "media_authorization_manifest": run_root / "media-authorization.json",
            "analysis_model_root": PROJECT_ROOT / ".tools/phase-03-5-cosense/models",
            "media_test_root": run_root / "media",
        }
    )
    engine = create_database_engine(settings)
    try:
        sessions = create_session_factory(engine)
        with sessions() as session:
            scope = session.scalar(select(MediaScope).where(MediaScope.code == scope_code))
            run = session.get(AnalysisRun, run_id)
            if scope is None or run is None:
                raise RuntimeError("Phase 03.6 persisted evidence is unavailable")
            asset_id = run.asset_id
        database = _database_evidence(settings, engine, scope, run)
        _json(args.output / "phase-03-6-database-evidence.json", database)
        _json(
            args.output / "phase-03-6-api-samples.json",
            _api_samples(settings, engine, asset_id=asset_id, run_id=run_id),
        )
        _json(
            args.output / "phase-03-6-worker-run-samples.json",
            {
                "schema_version": "coframe.phase036-worker-run-samples/v1",
                "generated_at_utc": datetime.now(UTC).isoformat(),
                "summary": summary,
                "modules": database["feature_versions"],
                "runs": database["runs"],
            },
        )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
