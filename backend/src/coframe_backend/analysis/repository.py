"""Authorization-consistent read models for persisted multimodal results."""

from __future__ import annotations

from datetime import UTC
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coaudio import AudioFingerprintObject
from coframe_backend.analysis.access import TrustedArtifactAccess
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.db.models import (
    AnalysisArtifact,
    AnalysisArtifactReference,
    AnalysisAudioRun,
    AnalysisFeatureDependency,
    AnalysisFeatureVersion,
    AnalysisKeyframe,
    AnalysisQualityWindow,
    AnalysisRun,
    AnalysisRunModule,
    AnalysisSemanticFeature,
    AnalysisShot,
    AnalysisTranscriptSegment,
    AnalysisVisualFeature,
)
from coframe_backend.media.errors import MediaError
from coframe_contracts.analysis import (
    AnalysisAvailability,
    AnalysisRunDetail,
    AnalysisVersionSummary,
    AudioFingerprintEvidence,
    AudioStatus,
    FeatureBundle,
    FeatureBundleV2,
    FeatureModuleIdentity,
    KeyframePage,
    QualityPage,
    SemanticPage,
    ShotPage,
)


class AnalysisRepository:
    """Repository methods lock auth rows and read feature rows in one session."""

    def __init__(
        self,
        session: Session,
        scope_id: UUID,
        access: AnalysisAccessService,
    ) -> None:
        self.session = session
        self.scope_id = scope_id
        self.access = access
        self.trusted = TrustedArtifactAccess(session, access.settings, scope_id)

    def _run(self, run_id: UUID, *, lock: bool = True) -> AnalysisRun:
        run = self.session.scalar(
            select(AnalysisRun).where(
                AnalysisRun.id == run_id,
                AnalysisRun.scope_id == self.scope_id,
                AnalysisRun.lifecycle != "WITHDRAWN",
            )
        )
        if run is None:
            raise MediaError(
                code="ANALYSIS_RESULT_UNAVAILABLE",
                message="Analysis result is unavailable",
                status_code=404,
            )
        self.trusted.require_run(run, lock=lock)
        return run

    def _module(self, run_id: UUID, module: str) -> AnalysisFeatureVersion | None:
        run = self._run(run_id)
        version = self.session.scalar(
            select(AnalysisFeatureVersion)
            .join(
                AnalysisRunModule,
                AnalysisRunModule.feature_version_id == AnalysisFeatureVersion.id,
            )
            .where(
                AnalysisRunModule.run_id == run_id,
                AnalysisRunModule.module == module,
            )
        )
        if version is None:
            return None
        self.trusted.require_run(run, module=module, lock=True)
        return version

    def list_runs(
        self, asset_id: UUID, limit: int, offset: int
    ) -> tuple[list[AnalysisVersionSummary], int]:
        rows = list(
            self.session.scalars(
                select(AnalysisRun)
                .where(
                    AnalysisRun.scope_id == self.scope_id,
                    AnalysisRun.asset_id == asset_id,
                    AnalysisRun.lifecycle != "WITHDRAWN",
                )
                .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
            )
        )
        readable: list[AnalysisRun] = []
        for run in rows:
            try:
                self.trusted.require_run(run, lock=True)
            except MediaError as exc:
                if exc.status_code in {403, 404}:
                    continue
                raise
            readable.append(run)
        return [self._summary(row) for row in readable[offset : offset + limit]], len(readable)

    def detail(self, run_id: UUID) -> AnalysisRunDetail:
        run = self._run(run_id)
        rows = self.session.execute(
            select(AnalysisRunModule, AnalysisFeatureVersion)
            .join(
                AnalysisFeatureVersion,
                AnalysisFeatureVersion.id == AnalysisRunModule.feature_version_id,
            )
            .where(AnalysisRunModule.run_id == run_id)
            .order_by(AnalysisRunModule.module)
        ).all()
        current: list[AnalysisAvailability] = []
        inactive: list[AnalysisAvailability] = []
        for module, version in rows:
            availability = self._availability(module, version)
            if version.publication_state != "PUBLISHED":
                inactive.append(availability)
                continue
            try:
                self.trusted.require_run(run, module=module.module, lock=True)
            except MediaError as exc:
                if exc.status_code in {403, 404}:
                    inactive.append(availability)
                    continue
                raise
            current.append(availability)
        metrics = dict(run.metrics_json)
        return AnalysisRunDetail(
            run=self._summary(run),
            modules=current,
            inactive_modules=inactive,
            metrics=metrics,
            historical_metrics=metrics,
        )

    def shots(self, run_id: UUID, limit: int, offset: int) -> ShotPage:
        version = self._module(run_id, "COSHOT")
        if version is None:
            return ShotPage(items=[], limit=limit, offset=offset, total=0)
        total = self.session.scalar(
            select(func.count())
            .select_from(AnalysisShot)
            .where(AnalysisShot.feature_version_id == version.id)
        )
        rows = self.session.scalars(
            select(AnalysisShot)
            .where(AnalysisShot.feature_version_id == version.id)
            .order_by(AnalysisShot.start_us, AnalysisShot.interval_id)
            .limit(limit)
            .offset(offset)
        )
        return ShotPage(
            items=[
                {
                    "interval_id": row.interval_id,
                    "kind": row.interval_kind,
                    "start_us": row.start_us,
                    "end_us": row.end_us,
                    "start_frame_index": row.start_frame_index,
                    "end_frame_index_exclusive": row.end_frame_index_exclusive,
                    "start_pts": row.start_pts,
                    "end_pts": row.end_pts,
                    "payload": row.payload_json,
                }
                for row in rows
            ],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def keyframes(self, run_id: UUID, limit: int, offset: int) -> KeyframePage:
        version = self._module(run_id, "COKEY")
        if version is None:
            return KeyframePage(items=[], limit=limit, offset=offset, total=0)
        total = self.session.scalar(
            select(func.count())
            .select_from(AnalysisKeyframe)
            .where(AnalysisKeyframe.feature_version_id == version.id)
        )
        rows = self.session.scalars(
            select(AnalysisKeyframe)
            .where(AnalysisKeyframe.feature_version_id == version.id)
            .order_by(AnalysisKeyframe.shot_interval_id, AnalysisKeyframe.rank)
            .limit(limit)
            .offset(offset)
        )
        return KeyframePage(
            items=[
                {
                    "keyframe_id": row.keyframe_id,
                    "shot_interval_id": row.shot_interval_id,
                    "frame_index": row.frame_index,
                    "pts": row.pts,
                    "relative_time_us": row.relative_time_us,
                    "rank": row.rank,
                    "quality_window_id": row.quality_window_id,
                    "payload": row.payload_json,
                }
                for row in rows
            ],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def quality(self, run_id: UUID, limit: int, offset: int) -> QualityPage:
        version = self._module(run_id, "COQUALITY")
        if version is None:
            return QualityPage(items=[], limit=limit, offset=offset, total=0)
        total = self.session.scalar(
            select(func.count())
            .select_from(AnalysisQualityWindow)
            .where(AnalysisQualityWindow.feature_version_id == version.id)
        )
        rows = self.session.scalars(
            select(AnalysisQualityWindow)
            .where(AnalysisQualityWindow.feature_version_id == version.id)
            .order_by(AnalysisQualityWindow.start_us)
            .limit(limit)
            .offset(offset)
        )
        return QualityPage(
            items=[
                {
                    "quality_window_id": row.quality_window_id,
                    "shot_interval_id": row.shot_interval_id,
                    "start_us": row.start_us,
                    "end_us": row.end_us,
                    "start_frame_index": row.payload_json.get("start_frame_index"),
                    "end_frame_index_exclusive": row.payload_json.get("end_frame_index_exclusive"),
                    "state": row.state,
                    "technical_quality_score": row.technical_quality_score,
                    "payload": row.payload_json,
                }
                for row in rows
            ],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def audio(self, run_id: UUID) -> AudioStatus:
        version = self._module(run_id, "COAUDIO")
        if version is None:
            raise MediaError(
                code="ANALYSIS_MODULE_UNAVAILABLE",
                message="Audio analysis was not requested",
                status_code=404,
            )
        row = self.session.scalar(
            select(AnalysisAudioRun).where(AnalysisAudioRun.feature_version_id == version.id)
        )
        if row is None:
            raise MediaError(
                code="ANALYSIS_MODULE_UNAVAILABLE",
                message="Audio analysis result is unavailable",
                status_code=404,
            )
        payload = dict(row.payload_json)
        fingerprint, artifact = self._trusted_fingerprint(version, payload)
        return AudioStatus(
            state=cast(Any, row.state),
            reason_code=row.reason_code,
            audio_stream_index=row.audio_stream_index,
            decoded_sample_count=row.decoded_sample_count,
            fingerprint_artifact_id=artifact.id if artifact is not None else None,
            fingerprint_sha256=artifact.sha256.hex() if artifact is not None else None,
            fingerprint_available=fingerprint is not None,
            fingerprint_schema_version=(
                fingerprint.schema_version if fingerprint is not None else None
            ),
            fingerprint_object_id=(
                fingerprint.fingerprint_object_id if fingerprint is not None else None
            ),
            fingerprint_count=(fingerprint.fingerprint_count if fingerprint is not None else None),
            trusted_ranges=(
                [list(row) for row in fingerprint.trusted_ranges] if fingerprint is not None else []
            ),
            metadata=payload,
        )

    def audio_fingerprints(self, run_id: UUID) -> AudioFingerprintEvidence:
        run = self._run(run_id)
        version = self._module(run_id, "COAUDIO")
        if version is None:
            raise MediaError(
                code="ANALYSIS_MODULE_UNAVAILABLE",
                message="Audio analysis was not requested",
                status_code=404,
            )
        row = self.session.scalar(
            select(AnalysisAudioRun).where(AnalysisAudioRun.feature_version_id == version.id)
        )
        if row is None:
            raise MediaError(
                code="ANALYSIS_MODULE_UNAVAILABLE",
                message="Audio analysis result is unavailable",
                status_code=404,
            )
        fingerprint, artifact = self._trusted_fingerprint(version, dict(row.payload_json))
        if fingerprint is None or artifact is None:
            raise MediaError(
                code="ANALYSIS_AUDIO_FINGERPRINT_UNAVAILABLE",
                message="No trusted audio fingerprint is available",
                status_code=404,
            )
        return AudioFingerprintEvidence(
            run_id=run.id,
            asset_id=run.asset_id,
            feature_version_id=version.id,
            artifact_id=artifact.id,
            artifact_sha256=artifact.sha256.hex(),
            schema_version_for_object=artifact.schema_version,
            fingerprint=fingerprint.model_dump(mode="json"),
        )

    def semantics(self, run_id: UUID, limit: int, offset: int) -> SemanticPage:
        version = self._module(run_id, "COSENSE_SEMANTIC")
        if version is None:
            return SemanticPage(items=[], transcripts=[], limit=limit, offset=offset, total=0)
        total = self.session.scalar(
            select(func.count())
            .select_from(AnalysisSemanticFeature)
            .where(AnalysisSemanticFeature.feature_version_id == version.id)
        )
        rows = self.session.scalars(
            select(AnalysisSemanticFeature)
            .where(AnalysisSemanticFeature.feature_version_id == version.id)
            .order_by(
                AnalysisSemanticFeature.frame_index,
                AnalysisSemanticFeature.variant,
            )
            .limit(limit)
            .offset(offset)
        )
        return SemanticPage(
            items=[
                {
                    "id": str(row.id),
                    "variant": row.variant,
                    "state": row.state,
                    "reason_code": row.reason_code,
                    "keyframe_id": row.keyframe_id,
                    "frame_index": row.frame_index,
                    "payload": row.payload_json,
                }
                for row in rows
            ],
            transcripts=[],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def transcript(self, run_id: UUID, limit: int, offset: int) -> SemanticPage:
        version = self._module(run_id, "COSENSE_ASR")
        if version is None:
            return SemanticPage(items=[], transcripts=[], limit=limit, offset=offset, total=0)
        semantic_ids = select(AnalysisSemanticFeature.id).where(
            AnalysisSemanticFeature.feature_version_id == version.id,
            AnalysisSemanticFeature.variant == "ASR_TRANSCRIPT",
        )
        total = self.session.scalar(
            select(func.count())
            .select_from(AnalysisTranscriptSegment)
            .where(AnalysisTranscriptSegment.semantic_feature_id.in_(semantic_ids))
        )
        rows = self.session.scalars(
            select(AnalysisTranscriptSegment)
            .where(AnalysisTranscriptSegment.semantic_feature_id.in_(semantic_ids))
            .order_by(
                AnalysisTranscriptSegment.start_us,
                AnalysisTranscriptSegment.id,
            )
            .limit(limit)
            .offset(offset)
        )
        return SemanticPage(
            items=[],
            transcripts=[
                {
                    "id": str(row.id),
                    "clock_run_id": row.clock_run_id,
                    "start_us": row.start_us,
                    "end_us": row.end_us,
                    "text": row.text,
                    "timestamp_granularity": row.timestamp_granularity,
                }
                for row in rows
            ],
            limit=limit,
            offset=offset,
            total=int(total or 0),
        )

    def feature_bundle(self, run_id: UUID) -> FeatureBundleV2:
        run = self._run(run_id)
        detail = self.detail(run_id)
        integrity: list[dict[str, object]] = []
        frames = self._optional_module(lambda: self._frame_rows(run, integrity), [])
        shots = self._optional_module(
            lambda: self.shots(run_id, 100_000, 0).items,
            [],
        )
        keyframes = self._optional_module(
            lambda: self.keyframes(run_id, 100_000, 0).items,
            [],
        )
        if keyframes:
            self._optional_module(
                lambda: self._verify_keyframe_images(run_id, keyframes, integrity),
                None,
            )
        quality = self._optional_module(
            lambda: self.quality(run_id, 100_000, 0).items,
            [],
        )
        audio_result = self._optional_module(
            lambda: self._audio_bundle(run_id, integrity),
            ([], []),
        )
        assert audio_result is not None
        audio_runs, fingerprints = audio_result
        semantic_result = self._optional_module(
            lambda: self._semantic_bundle(run_id, integrity),
            ([], [], []),
        )
        assert semantic_result is not None
        visual, semantic, transcripts = semantic_result
        quality_version = self._optional_module(
            lambda: self._module(run_id, "COQUALITY"),
            None,
        )
        keyframe_version = self._optional_module(
            lambda: self._module(run_id, "COKEY"),
            None,
        )
        quality_summary = dict(quality_version.summary_json) if quality_version is not None else {}
        keyframe_summary = (
            dict(keyframe_version.summary_json) if keyframe_version is not None else {}
        )
        uncertainty = sorted(
            {
                *run.partial_reasons,
                *(
                    str(flag)
                    for row in visual
                    for flag in cast(list[object], row.get("uncertainty", []))
                ),
                *(
                    str(flag)
                    for row in quality
                    for flag in cast(
                        list[object],
                        cast(dict[str, object], row.get("payload", {})).get(
                            "uncertainty_flags", []
                        ),
                    )
                ),
            }
        )
        time_contract = {
            "version": "coframe.time/source-pts-half-open/v1",
            "source_time_base_num": run.source_time_base_num,
            "source_time_base_den": run.source_time_base_den,
            "relative_origin": "first_video_frame_pts",
            "interval_semantics": "left_closed_right_open",
            "relative_time_unit": "microseconds_int64",
            "frame_count": len(frames),
            "first_relative_time_us": frames[0]["relative_time_us"] if frames else None,
            "last_relative_time_us": shots[-1]["end_us"] if shots else None,
        }
        counts = {
            "frames": len(frames),
            "shots": len(shots),
            "keyframes": len(keyframes),
            "quality_windows": len(quality),
            "audio_runs": len(audio_runs),
            "audio_fingerprints": len(fingerprints),
            "visual_features": len(visual),
            "semantic_features": len(semantic),
            "transcripts": len(transcripts),
        }
        limit = self.access.settings.analysis_bundle_max_records
        if any(value > limit for value in counts.values()):
            raise MediaError(
                code="ANALYSIS_FEATURE_BUNDLE_BUDGET",
                message="FeatureBundle exceeds the configured record budget",
                status_code=413,
            )
        module_identities = self._module_identities(run_id)
        precise_audio = any(
            row.get("state") == "AVAILABLE"
            and any(
                fingerprint.get("state") in {"AVAILABLE", "PARTIAL"}
                and cast(int, fingerprint.get("fingerprint_count", 0)) > 0
                and fingerprint.get("trusted_ranges")
                for fingerprint in fingerprints
            )
            for row in audio_runs
        )
        return FeatureBundleV2(
            run=self._summary(run),
            source_identity={
                "asset_id": str(run.asset_id),
                "source_sha256": run.source_sha256.hex(),
                "source_stream_index": run.source_stream_index,
            },
            time_contract=time_contract,
            frames=frames,
            shots=shots,
            keyframes=keyframes,
            quality_windows=quality,
            quality_risk_intervals=list(
                cast(list[dict[str, object]], quality_summary.get("invalid_intervals", []))
            ),
            uncertainty_intervals=list(
                cast(
                    list[dict[str, object]],
                    quality_summary.get("uncertainty_intervals", []),
                )
            ),
            no_keyframe_shots=list(
                cast(list[dict[str, object]], keyframe_summary.get("uncovered_shots", []))
            ),
            audio_runs=audio_runs,
            audio_fingerprints=fingerprints,
            visual_features=visual,
            semantic_features=semantic,
            transcripts=transcripts,
            module_status=detail.modules,
            inactive_modules=detail.inactive_modules,
            module_identities=module_identities,
            uncertainties=uncertainty,
            authorization_snapshot=list(run.authorization_snapshot),
            artifact_integrity=integrity,
            downstream_uses={
                "precise_time_matching": (["COSHOT", "COAUDIO"] if precise_audio else ["COSHOT"]),
                "local_visual_matching": ["COKEY", "COSENSE_VISUAL"],
                "coarse_scene_retrieval": ["COSENSE_SEMANTIC"],
                "quality_aware_evidence": ["COQUALITY", "COKEY"],
                "semantic_event_clues_only": ["COSENSE_SEMANTIC", "COSENSE_ASR"],
            },
            record_counts=counts,
            resource_limits={"max_records_per_collection": limit},
        )

    def feature_bundle_v1(self, run_id: UUID) -> FeatureBundle:
        current = self.feature_bundle(run_id)
        return FeatureBundle(
            run=current.run,
            source_identity=current.source_identity,
            time_contract=current.time_contract,
            frames=current.frames,
            shots=current.shots,
            keyframes=current.keyframes,
            quality_windows=current.quality_windows,
            audio_runs=current.audio_runs,
            audio_fingerprints=current.audio_fingerprints,
            visual_features=current.visual_features,
            semantic_features=current.semantic_features,
            transcripts=current.transcripts,
            module_status=current.module_status,
            inactive_modules=current.inactive_modules,
            uncertainties=current.uncertainties,
            authorization_snapshot=current.authorization_snapshot,
            artifact_integrity=current.artifact_integrity,
            downstream_uses=current.downstream_uses,
        )

    def _frame_rows(
        self,
        run: AnalysisRun,
        integrity: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        version = self._module(run.id, "COSHOT")
        if version is None:
            return []
        artifact = self._artifact_for_schema(
            version,
            kind="STRUCTURED_FEATURE",
            schema_version="coframe.frame-index/v1",
        )
        if artifact is None:
            raise MediaError(
                code="ANALYSIS_FRAME_INDEX_UNAVAILABLE",
                message="Trusted source frame index is unavailable",
                status_code=409,
            )
        raw_rows = self.trusted.read_json_lines(
            version,
            artifact.id,
            kind="STRUCTURED_FEATURE",
            schema_version="coframe.frame-index/v1",
        )
        previous_pts: int | None = None
        for expected_index, row in enumerate(raw_rows):
            if (
                str(row.get("asset_id")) != str(run.asset_id)
                or str(row.get("source_sha256")) != run.source_sha256.hex()
                or int(row.get("stream_index", -1)) != run.source_stream_index
                or int(row.get("frame_index", -1)) != expected_index
                or (previous_pts is not None and int(row.get("pts", 0)) <= previous_pts)
            ):
                raise MediaError(
                    code="ANALYSIS_FRAME_INDEX_IDENTITY_INVALID",
                    message="Persisted source frame index does not match its analysis run",
                    status_code=409,
                )
            previous_pts = int(row["pts"])
        integrity.append(self._integrity_row("frame-index", artifact, len(raw_rows)))
        return cast(list[dict[str, object]], raw_rows)

    def _audio_bundle(
        self,
        run_id: UUID,
        integrity: list[dict[str, object]],
    ) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
        version = self._module(run_id, "COAUDIO")
        if version is None:
            return [], []
        row = self.session.scalar(
            select(AnalysisAudioRun).where(AnalysisAudioRun.feature_version_id == version.id)
        )
        if row is None:
            return [], []
        payload = dict(row.payload_json)
        fingerprint, artifact = self._trusted_fingerprint(version, payload)
        audio_rows = [
            {
                "state": row.state,
                "reason_code": row.reason_code,
                "audio_stream_index": row.audio_stream_index,
                "decoded_sample_count": row.decoded_sample_count,
                "metadata": payload,
            }
        ]
        fingerprints: list[dict[str, object]] = []
        if fingerprint is not None and artifact is not None:
            integrity.append(
                self._integrity_row(
                    "audio-fingerprint",
                    artifact,
                    fingerprint.fingerprint_count,
                )
            )
            fingerprints.append(cast(dict[str, object], fingerprint.model_dump(mode="json")))
        return cast(list[dict[str, object]], audio_rows), fingerprints

    def _verify_keyframe_images(
        self,
        run_id: UUID,
        keyframes: list[dict[str, object]],
        integrity: list[dict[str, object]],
    ) -> None:
        version = self._module(run_id, "COSENSE_VISUAL")
        if version is None:
            return
        for item in keyframes:
            payload = cast(dict[str, object], item.get("payload", {}))
            artifact_value = payload.get("preview_artifact_id")
            if artifact_value is None:
                continue
            artifact_id = UUID(str(artifact_value))
            content = self.trusted.read_bytes(
                version,
                artifact_id,
                kind="KEYFRAME_IMAGE",
                schema_version="coframe.keyframe-preview/v1",
            )
            if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                raise MediaError(
                    code="ANALYSIS_KEYFRAME_IMAGE_INVALID",
                    message="Trusted keyframe image is not a valid PNG",
                    status_code=409,
                )
            artifact = self.session.get(AnalysisArtifact, artifact_id)
            assert artifact is not None
            integrity.append(self._integrity_row("keyframe-image", artifact, 1))

    def _semantic_bundle(
        self,
        run_id: UUID,
        integrity: list[dict[str, object]],
    ) -> tuple[
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        visual: list[dict[str, object]] = []
        visual_version = self._optional_module(
            lambda: self._module(run_id, "COSENSE_VISUAL"),
            None,
        )
        if visual_version is not None:
            visuals = list(
                self.session.scalars(
                    select(AnalysisVisualFeature)
                    .where(AnalysisVisualFeature.feature_version_id == visual_version.id)
                    .order_by(AnalysisVisualFeature.frame_index)
                )
            )
            orb_documents: dict[UUID, dict[str, object]] = {}
            for orb_artifact_id in {
                row.orb_artifact_id for row in visuals if row.orb_artifact_id is not None
            }:
                if orb_artifact_id is None:
                    continue
                document = self.trusted.read_json(
                    visual_version,
                    orb_artifact_id,
                    kind="ORB_DESCRIPTOR",
                    schema_version="coframe.cosense-orb/v1",
                )
                orb_documents[orb_artifact_id] = document
                artifact = self.session.get(AnalysisArtifact, orb_artifact_id)
                assert artifact is not None
                integrity.append(
                    self._integrity_row(
                        "orb-descriptor",
                        artifact,
                        len(cast(list[object], document.get("items", []))),
                    )
                )
            orb_items = {
                str(item["keyframe_id"]): item
                for document in orb_documents.values()
                for item in cast(list[dict[str, object]], document.get("items", []))
            }
            visual = [
                {
                    **dict(row.payload_json),
                    "keyframe_id": row.keyframe_id,
                    "frame_index": row.frame_index,
                    "state": row.state,
                    "uncertainty": list(row.uncertainty_json),
                    "orb_points": orb_items.get(row.keyframe_id, {}).get("points", []),
                    "orb_descriptors": orb_items.get(row.keyframe_id, {}).get("descriptors", []),
                }
                for row in visuals
            ]

        semantic: list[dict[str, object]] = []
        semantic_version = self._optional_module(
            lambda: self._module(run_id, "COSENSE_SEMANTIC"),
            None,
        )
        if semantic_version is not None:
            semantic_rows = list(
                self.session.scalars(
                    select(AnalysisSemanticFeature)
                    .where(
                        AnalysisSemanticFeature.feature_version_id == semantic_version.id,
                        AnalysisSemanticFeature.variant.in_(("IMAGE_EMBEDDING", "SCENE_LABELS")),
                    )
                    .order_by(
                        AnalysisSemanticFeature.frame_index,
                        AnalysisSemanticFeature.variant,
                    )
                )
            )
            embeddings: dict[str, list[float]] = {}
            for embedding_text in {
                str(row.payload_json["embedding_artifact_id"])
                for row in semantic_rows
                if row.payload_json.get("embedding_artifact_id")
            }:
                embedding_id = UUID(embedding_text)
                document = self.trusted.read_json(
                    semantic_version,
                    embedding_id,
                    kind="VISUAL_EMBEDDING",
                    schema_version="coframe.image-embedding/v1",
                )
                embeddings[embedding_text] = list(cast(list[float], document["values"]))
                artifact = self.session.get(AnalysisArtifact, embedding_id)
                assert artifact is not None
                integrity.append(
                    self._integrity_row(
                        "visual-embedding",
                        artifact,
                        len(embeddings[embedding_text]),
                    )
                )
            semantic = [
                {
                    **{
                        key: value
                        for key, value in row.payload_json.items()
                        if key != "embedding_artifact_id"
                    },
                    "state": row.state,
                    "reason_code": row.reason_code,
                    "keyframe_id": row.keyframe_id,
                    "frame_index": row.frame_index,
                    "embedding": embeddings.get(
                        str(row.payload_json.get("embedding_artifact_id")),
                        [],
                    ),
                }
                for row in semantic_rows
            ]
            if any(
                row["variant"] == "IMAGE_EMBEDDING"
                and row["state"] == "AVAILABLE"
                and not row["embedding"]
                for row in semantic
            ):
                raise MediaError(
                    code="ANALYSIS_EMBEDDING_UNAVAILABLE",
                    message="An available semantic embedding has no trusted object",
                    status_code=409,
                )

        transcripts: list[dict[str, object]] = []
        asr_version = self._optional_module(
            lambda: self._module(run_id, "COSENSE_ASR"),
            None,
        )
        if asr_version is not None:
            transcript_rows = list(
                self.session.scalars(
                    select(AnalysisTranscriptSegment)
                    .join(
                        AnalysisSemanticFeature,
                        AnalysisSemanticFeature.id == AnalysisTranscriptSegment.semantic_feature_id,
                    )
                    .where(AnalysisSemanticFeature.feature_version_id == asr_version.id)
                    .order_by(
                        AnalysisTranscriptSegment.start_us,
                        AnalysisTranscriptSegment.id,
                    )
                )
            )
            transcripts = [
                {
                    "clock_run_id": row.clock_run_id,
                    "start_us": row.start_us,
                    "end_us": row.end_us,
                    "text": row.text,
                    "timestamp_granularity": row.timestamp_granularity,
                }
                for row in transcript_rows
            ]
        return visual, semantic, transcripts

    def _trusted_fingerprint(
        self,
        version: AnalysisFeatureVersion,
        payload: dict[str, object],
    ) -> tuple[AudioFingerprintObject | None, AnalysisArtifact | None]:
        artifact_value = payload.get("fingerprint_artifact_id")
        if artifact_value is None:
            if int(cast(int | str, payload.get("fingerprint_count", 0))) > 0:
                raise MediaError(
                    code="ANALYSIS_AUDIO_FINGERPRINT_UNAVAILABLE",
                    message="Audio fingerprint metadata has no trusted object",
                    status_code=409,
                )
            return None, None
        artifact_id = UUID(str(artifact_value))
        schema = str(payload.get("fingerprint_schema_version") or "coframe.audio-fingerprint/v2")
        fingerprint = self.trusted.read_json(
            version,
            artifact_id,
            kind="AUDIO_FINGERPRINT",
            schema_version=schema,
            model_type=AudioFingerprintObject,
        )
        artifact = self.session.get(AnalysisArtifact, artifact_id)
        if artifact is None:
            raise MediaError(
                code="ANALYSIS_AUDIO_FINGERPRINT_UNAVAILABLE",
                message="Audio fingerprint artifact record is unavailable",
                status_code=409,
            )
        return fingerprint, artifact

    def _artifact_for_schema(
        self,
        version: AnalysisFeatureVersion,
        *,
        kind: str,
        schema_version: str,
    ) -> AnalysisArtifact | None:
        return self.session.scalar(
            select(AnalysisArtifact)
            .join(
                AnalysisArtifactReference,
                AnalysisArtifactReference.artifact_id == AnalysisArtifact.id,
            )
            .where(
                AnalysisArtifactReference.feature_version_id == version.id,
                AnalysisArtifactReference.state == "COMMITTED",
                AnalysisArtifact.kind == kind,
                AnalysisArtifact.schema_version == schema_version,
            )
            .order_by(AnalysisArtifact.created_at)
            .limit(1)
        )

    def _module_identities(self, run_id: UUID) -> list[FeatureModuleIdentity]:
        rows = self.session.execute(
            select(AnalysisRunModule, AnalysisFeatureVersion)
            .join(
                AnalysisFeatureVersion,
                AnalysisFeatureVersion.id == AnalysisRunModule.feature_version_id,
            )
            .where(AnalysisRunModule.run_id == run_id)
            .order_by(AnalysisRunModule.module)
        ).all()
        dependencies = {
            version.id: list(
                self.session.scalars(
                    select(AnalysisFeatureDependency.dependency_version_id)
                    .where(AnalysisFeatureDependency.feature_version_id == version.id)
                    .order_by(AnalysisFeatureDependency.dependency_version_id)
                )
            )
            for _module, version in rows
        }
        return [
            FeatureModuleIdentity(
                module=module.module,
                feature_version_id=version.id,
                state=cast(Any, version.state),
                reason_code=version.reason_code,
                publication_state=version.publication_state,
                algorithm_version=version.algorithm_version,
                schema_version=version.schema_version,
                dependency_feature_version_ids=dependencies[version.id],
                authorization_snapshot=list(version.authorization_snapshot),
            )
            for module, version in rows
        ]

    def _optional_module(self, callback: Any, default: Any) -> Any:
        try:
            return callback()
        except MediaError as exc:
            if exc.status_code in {403, 404}:
                return default
            raise

    @staticmethod
    def _integrity_row(
        role: str,
        artifact: AnalysisArtifact,
        records: int,
    ) -> dict[str, object]:
        return {
            "role": role,
            "artifact_id": str(artifact.id),
            "kind": artifact.kind,
            "schema_version": artifact.schema_version,
            "sha256": artifact.sha256.hex(),
            "size_bytes": artifact.size_bytes,
            "records": records,
            "state": "VERIFIED",
        }

    @staticmethod
    def _availability(
        module: AnalysisRunModule,
        version: AnalysisFeatureVersion,
    ) -> AnalysisAvailability:
        return AnalysisAvailability(
            module=module.module,
            state=cast(Any, version.state),
            reason_code=version.reason_code,
            algorithm_version=version.algorithm_version,
            cache_hit=module.cache_hit,
            feature_version_id=version.id,
        )

    @staticmethod
    def _summary(run: AnalysisRun) -> AnalysisVersionSummary:
        return AnalysisVersionSummary(
            run_id=run.id,
            asset_id=run.asset_id,
            source_sha256=run.source_sha256.hex(),
            source_stream_index=run.source_stream_index,
            lifecycle=cast(Any, run.lifecycle),
            requested_modules=list(run.requested_modules),
            recipe_digest=run.recipe_digest.hex(),
            partial_reasons=list(run.partial_reasons),
            created_at=run.created_at.replace(tzinfo=UTC),
            completed_at=(
                run.completed_at.replace(tzinfo=UTC) if run.completed_at is not None else None
            ),
        )
