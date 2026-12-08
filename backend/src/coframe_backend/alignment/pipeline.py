"""Authorized CoAlign Worker pipeline over trusted FeatureBundle inputs."""

from __future__ import annotations

import json
from typing import cast
from uuid import UUID

from sqlalchemy import Engine
from uuid6 import uuid7

from coalign import VERSION as COALIGN_VERSION
from coalign import CoAlign, CoAlignAsset, CoAlignConfig
from coaudio import VERSION as COAUDIO_VERSION
from coaudio import AudioFeatureConfig, AudioFingerprintObject
from coframe_backend.alignment.service import (
    ALIGNMENT_SCHEMA,
    ALIGNMENT_VERSION,
    AlignmentService,
)
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    AlignmentInput,
    AlignmentInputDependency,
    AlignmentRun,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.control import operation
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import Lease
from coframe_contracts.alignment import AlignmentInput as AlignmentInputContract
from coframe_contracts.analysis import FeatureBundleV2, FeatureModuleIdentity
from coframe_contracts.task import TaskStage
from cosense import VERSION as COSENSE_VERSION
from cosense.contracts import SemanticFeature, VisualFeature
from cosense.visual import VisualConfig


class AlignmentPipeline:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.access = AnalysisAccessService(settings)
        self.service = AlignmentService(settings, engine)

    def run(self, lease: Lease) -> UUID:
        input_value = lease.submission.input
        if not isinstance(input_value, AlignmentInputContract):
            raise ValueError("AlignmentPipeline requires AlignmentInput")
        with self.sessions() as session:
            control = operation.get()
            if control is None:
                raise RuntimeError("Alignment publication requires Worker control")
            control.checkpoint()
            control.set_stage(TaskStage.ALIGNMENT)
            scope_id = self.service._scope_id(session)
            repository = AnalysisRepository(session, scope_id, self.access)
            bundles = []
            bundle_digests: list[bytes] = []
            for selection in input_value.assets:
                bundle = repository.feature_bundle(selection.analysis_run_id)
                if bundle.run.asset_id != selection.asset_id:
                    raise MediaError(
                        code="ALIGNMENT_SOURCE_IDENTITY_MISMATCH",
                        message="Alignment asset and analysis run do not match",
                    )
                bundles.append(bundle)
                bundle_digests.append(
                    self.service.bundle_digest(bundle.model_dump(mode="json"))
                )
            assets = tuple(self._asset(bundle) for bundle in bundles)
            audio = {
                str(bundle.run.asset_id): (
                    AudioFingerprintObject.model_validate_json(
                        json.dumps(bundle.audio_fingerprints[0])
                    )
                    if bundle.audio_fingerprints
                    else None
                )
                for bundle in bundles
            }
            visuals = {
                str(bundle.run.asset_id): tuple(
                    VisualFeature.model_validate_json(
                        json.dumps(
                            {
                                key: value
                                for key, value in row.items()
                                if key in VisualFeature.model_fields
                            }
                        )
                    )
                    for row in bundle.visual_features
                )
                for bundle in bundles
            }
            semantics = {
                str(bundle.run.asset_id): tuple(
                    SemanticFeature.model_validate_json(
                        json.dumps(
                            {
                                key: value
                                for key, value in row.items()
                                if key in SemanticFeature.model_fields
                            }
                        )
                    )
                    for row in bundle.semantic_features
                    if row.get("variant") in {"IMAGE_EMBEDDING", "SCENE_LABELS"}
                )
                for bundle in bundles
            }
            # Release authorization/read locks before CPU work. Publication opens a
            # new transaction and revalidates all inputs through control.fence.
            session.rollback()
            coalign_config = CoAlignConfig()
            audio_config = AudioFeatureConfig()
            visual_config = VisualConfig.model_validate(
                json.loads(
                    (PROJECT_ROOT / "evaluation/configs/cosense/frozen.json").read_text(
                        encoding="utf-8"
                    )
                )["visual"]
            )
            result = CoAlign(
                coalign_config,
                visual_config=visual_config,
            ).align(
                assets,
                audio_fingerprints=audio,
                visual_features=visuals,
                semantic_features=semantics,
                check_cancel=control.checkpoint,
            )
            control.set_stage(TaskStage.ALIGNMENT_PUBLICATION)
            control.fence(session, publishing=True)
            # Re-read the exact bundles in the publication transaction. This
            # catches object, feature-version, grant, source and manifest changes
            # that happened after the CPU computation released its read locks.
            publication_repository = AnalysisRepository(session, scope_id, self.access)
            revalidated_bundles: list[FeatureBundleV2] = []
            for selection, original_digest in zip(
                input_value.assets, bundle_digests, strict=True
            ):
                current = publication_repository.feature_bundle(selection.analysis_run_id)
                if current.run.asset_id != selection.asset_id:
                    raise MediaError(
                        code="ALIGNMENT_PUBLICATION_IDENTITY_CHANGED",
                        message="Alignment source identity changed before publication",
                    )
                current_digest = self.service.bundle_digest(
                    current.model_dump(mode="json")
                )
                if current_digest != original_digest:
                    raise MediaError(
                        code="ALIGNMENT_INPUT_CHANGED_DURING_COMPUTE",
                        message="Alignment feature bundle changed before publication",
                    )
                revalidated_bundles.append(current)
            bundles = revalidated_bundles
            now = utc_now_naive()
            run_id = uuid7()
            result_json = result.model_dump(mode="json")
            dependency_identity = {
                "coalign": {
                    "algorithm_version": COALIGN_VERSION,
                    "config_sha256": coalign_config.sha256,
                },
                "coaudio": {
                    "algorithm_version": COAUDIO_VERSION,
                    "match_config_sha256": audio_config.sha256,
                },
                "cosense": {
                    "algorithm_version": COSENSE_VERSION,
                    "visual_config_sha256": visual_config.sha256,
                },
                "feature_bundles": [
                    {
                        "asset_id": str(bundle.run.asset_id),
                        "analysis_run_id": str(bundle.run.run_id),
                        "feature_bundle_digest": digest.hex(),
                        "source_sha256": bundle.run.source_sha256,
                        "feature_version_ids": sorted(
                            str(row.feature_version_id)
                            for row in self._consumed_modules(bundle)
                        ),
                    }
                    for bundle, digest in zip(bundles, bundle_digests, strict=True)
                ],
            }
            result_json["dependency_identity"] = dependency_identity
            input_digest = self.service.bundle_digest(
                [
                    {
                        "asset_id": str(row.run.asset_id),
                        "analysis_run_id": str(row.run.run_id),
                        "bundle": row.model_dump(mode="json"),
                    }
                    for row in bundles
                ]
                + [dependency_identity]
            )
            consumed_by_bundle = {
                bundle.run.asset_id: self._consumed_modules(bundle) for bundle in bundles
            }
            combined_snapshot = list(
                {
                    (
                        str(bundle.run.asset_id),
                        str(grant["grant_id"]),
                        str(grant["purpose"]),
                    ): {"asset_id": str(bundle.run.asset_id), **grant}
                    for bundle in bundles
                    for module in consumed_by_bundle[bundle.run.asset_id]
                    for grant in module.authorization_snapshot
                }.values()
            )
            status = "PARTIAL" if result.rejected_pairs or result.warnings else "SUCCEEDED"
            alignment_run = AlignmentRun(
                id=run_id,
                scope_id=scope_id,
                task_id=lease.task_id,
                schema_version=ALIGNMENT_SCHEMA,
                algorithm_version=ALIGNMENT_VERSION,
                config_sha256=bytes.fromhex(result.config_sha256),
                input_digest=input_digest,
                status=status,
                result_json=result_json,
                authorization_snapshot=combined_snapshot,
                created_at=now,
                completed_at=now,
            )
            session.add(alignment_run)
            session.flush()
            for bundle, digest in zip(
                bundles,
                [self.service.bundle_digest(row.model_dump(mode="json")) for row in bundles],
                strict=True,
            ):
                consumed = consumed_by_bundle[bundle.run.asset_id]
                module_ids = [str(row.feature_version_id) for row in consumed]
                session.add(
                    AlignmentInput(
                        run_id=run_id,
                        asset_id=bundle.run.asset_id,
                        analysis_run_id=bundle.run.run_id,
                        feature_bundle_digest=digest,
                        authorization_snapshot=[
                            grant for module in consumed for grant in module.authorization_snapshot
                        ],
                        feature_version_ids=module_ids,
                    )
                )
                for module in consumed:
                    for grant in module.authorization_snapshot:
                        session.add(
                            AlignmentInputDependency(
                                run_id=run_id,
                                feature_version_id=module.feature_version_id,
                                authorization_grant_id=UUID(str(grant["grant_id"])),
                            )
                        )
            control.complete(session, run_id)
            session.commit()
            return run_id

    @staticmethod
    def _consumed_modules(bundle: FeatureBundleV2) -> list[FeatureModuleIdentity]:
        return [
            row
            for row in bundle.module_identities
            if row.module
            in {
                "COSHOT",
                "COAUDIO",
                "COSENSE_VISUAL",
                "COSENSE_SEMANTIC",
            }
            and row.publication_state == "PUBLISHED"
        ]

    @staticmethod
    def _asset(bundle: FeatureBundleV2) -> CoAlignAsset:
        frames = bundle.frames
        shots = bundle.shots
        module_states = {row.module: row.state for row in bundle.module_status}
        run = bundle.run
        if not frames or not shots:
            raise MediaError(
                code="ALIGNMENT_SOURCE_FEATURES_UNAVAILABLE",
                message="Alignment input has no trusted source time range",
            )
        return CoAlignAsset(
            asset_id=str(run.asset_id),
            analysis_run_id=str(run.run_id),
            feature_bundle_digest=None,
            source_sha256=run.source_sha256,
            source_stream_index=run.source_stream_index,
            duration_us=max(
                1,
                int(cast(int | str, shots[-1]["end_us"]))
                - int(cast(int | str, frames[0]["relative_time_us"])),
            ),
            time_base_num=int(cast(int | str, frames[0]["time_base_num"])),
            time_base_den=int(cast(int | str, frames[0]["time_base_den"])),
            first_pts=int(cast(int | str, frames[0]["pts"])),
            first_relative_time_us=int(cast(int | str, frames[0]["relative_time_us"])),
            last_relative_time_us=int(cast(int | str, shots[-1]["end_us"])),
            audio_state=module_states.get("COAUDIO", "UNAVAILABLE"),
            visual_state=module_states.get("COSENSE_VISUAL", "UNAVAILABLE"),
            authorization_identity=sorted(
                str(row.get("grant_id")) for row in bundle.authorization_snapshot
            ),
        )
