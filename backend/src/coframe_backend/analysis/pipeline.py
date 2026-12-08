"""Authorized multimodal Worker pipeline with module-level cache and atomic publication."""

from __future__ import annotations

import json
import platform
from collections import defaultdict
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import cv2
import numpy as np
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from uuid6 import uuid7

from coaudio import AudioAnalysisResult, AudioFeatureConfig, AudioFingerprintObject, CoAudio
from coframe_backend.analysis.access import TrustedArtifactAccess
from coframe_backend.analysis.cache import (
    AnalysisCacheIdentity,
    cache_reuse_class,
    canonical_digest,
    is_cache_reusable,
)
from coframe_backend.analysis.decoder import (
    AnalysisDecoder,
    VideoInput,
)
from coframe_backend.analysis.grants import (
    AnalysisAccessService,
    AnalysisGrantService,
    AnalysisPurpose,
    required_purposes,
)
from coframe_backend.analysis.objects import AnalysisObjectStore, StagedFeatureObject
from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    AnalysisArtifact,
    AnalysisArtifactReference,
    AnalysisAudioRun,
    AnalysisFeatureArtifact,
    AnalysisFeatureDependency,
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
    MediaAsset,
    MediaMetadata,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.media.access import MediaSourceResolver
from coframe_backend.media.control import operation
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage
from coframe_backend.media.task_queue import Lease
from coframe_contracts.task import AnalysisInput, TaskStage
from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.cosense.models import (
    LABEL_DIGEST,
    VISION,
    WHISPER,
    LocalVision,
    LocalWhisper,
)
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from cokey import CoKey, CokeyConfig, CokeyResult, CokeyShot, Keyframe
from cokey.contracts import UncertaintyFlag
from coquality import (
    CoQuality,
    CoQualityConfig,
    CoQualityResult,
    QualityWindow,
    select_with_formal_quality,
)
from cosense import VERSION as COSENSE_VERSION
from cosense.contracts import SemanticFeature, VisualFeature
from cosense.speech import SpeechGrant
from cosense.visual import VisualConfig, extract_visual
from coshot import Config as CoShotConfig
from coshot_explain_v023.fusion import EvidenceFusion, FusionConfig
from coshot_explain_v023.intervals import build_shot_intervals
from shot_baselines.contracts import FrameSample

ANALYSIS_SCHEMA = "coframe.analysis-run/v1"
CACHE_TIME_CONTRACT = "coframe.time/source-pts-half-open/v1"
COSHOT_FREEZE = PROJECT_ROOT / "evaluation/configs/coshot/phase03124-final.json"
COQUALITY_FREEZE = PROJECT_ROOT / "evaluation/configs/coquality/frozen-v0.1.1.json"
COSENSE_FREEZE = PROJECT_ROOT / "evaluation/configs/cosense/frozen.json"
RUNTIME_IDENTITY = (
    f"python={platform.python_version()};opencv={cv2.__version__};arch={platform.machine()}"
)


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    asset_id: UUID
    scope_id: UUID
    asset_id_text: str
    source_sha256: str
    source_class: str
    path: Path
    metadata: MediaMetadata
    grants: dict[AnalysisPurpose, AnalysisGrant]

    @property
    def scope_id_text(self) -> str:
        return self.scope_id.hex


@dataclass(frozen=True, slots=True)
class CoShotData:
    shots: tuple[CokeyShot, ...]
    decisions: tuple[dict[str, object], ...]
    frames_processed: int


@dataclass(frozen=True, slots=True)
class SenseData:
    visuals: tuple[VisualFeature, ...]
    semantics: tuple[SemanticFeature, ...]
    process_json: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class ArtifactDraft:
    ref: str
    module: str
    kind: str
    content_type: str
    format_name: str
    schema_version: str
    grant_purpose: AnalysisPurpose
    staged: StagedFeatureObject
    dtype: str | None = None
    shape: list[int] | None = None
    subject: str | None = None


@dataclass(slots=True)
class ModuleResult:
    module: str
    state: str
    reason_code: str | None
    algorithm_version: str
    schema_version: str
    config_sha256: str
    model_weight_sha256: str | None
    dependency_digest: str
    identity: AnalysisCacheIdentity
    authorization_snapshot: list[dict[str, object]]
    summary: dict[str, object]
    payload: Any
    cache_hit: bool
    feature_version_id: UUID | None = None
    dependencies: tuple[str, ...] = ()


@dataclass(slots=True)
class AnalysisBundle:
    context: AnalysisContext
    submission: AnalysisInput
    video: VideoInput
    recipe_digest: str
    modules: dict[str, ModuleResult]
    co_shot: CoShotData
    quality: CoQualityResult
    cokey: CokeyResult
    audio: AudioAnalysisResult
    visuals: tuple[VisualFeature, ...]
    semantics: tuple[SemanticFeature, ...]
    artifacts: list[ArtifactDraft] = field(default_factory=list)

    @property
    def partial_reasons(self) -> list[str]:
        return sorted(
            {
                f"{name}:{result.reason_code}"
                for name, result in self.modules.items()
                if result.state != "AVAILABLE" and result.reason_code
            }
        )

    @property
    def lifecycle(self) -> str:
        return "PARTIAL" if self.partial_reasons else "SUCCEEDED"


def _byte_digest(value: str) -> bytes:
    return bytes.fromhex(value)


def _counter_state(values: Iterable[str]) -> str:
    rows = tuple(values)
    if rows and all(row == "AVAILABLE" for row in rows):
        return "AVAILABLE"
    if any(row in {"AVAILABLE", "PARTIAL", "UNKNOWN"} for row in rows):
        return "PARTIAL"
    return "UNAVAILABLE"


def _from_json(model: type[Any], value: Any) -> Any:
    return model.model_validate_json(json.dumps(value, ensure_ascii=False))


class AnalysisPipeline:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.grants = AnalysisGrantService(settings)
        self.access = AnalysisAccessService(settings)
        self.objects = AnalysisObjectStore(settings)
        self.decoder = AnalysisDecoder(settings)

    def run(self, lease: Lease) -> UUID:
        if not self.settings.analysis_enabled:
            raise MediaError(code="ANALYSIS_DISABLED", message="Analysis is disabled")
        submission = lease.submission.input
        if not isinstance(submission, AnalysisInput):
            raise ValueError("AnalysisPipeline requires an AnalysisInput task")
        context = self._context(submission)
        work_directory = (
            self.settings.environment_media_root
            / "temp"
            / (f"analysis-{lease.task_id.hex}-{lease.attempt}")
        )
        work_directory.mkdir(parents=True, exist_ok=False)
        try:
            return self._run(context, submission, work_directory, lease)
        finally:
            for path in sorted(work_directory.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink(missing_ok=True)
                elif path.is_dir():
                    path.rmdir()
            work_directory.rmdir()

    def _context(self, submission: AnalysisInput) -> AnalysisContext:
        storage = MediaStorage(self.settings)
        resolver = MediaSourceResolver(self.settings, storage)
        with self.sessions() as session:
            asset, path = resolver.resolve(session, submission.asset_id)
            metadata = session.get(MediaMetadata, asset.id)
            if metadata is None:
                raise MediaError(
                    code="ANALYSIS_METADATA_MISSING",
                    message="Analysis source metadata is unavailable",
                )
            purposes = required_purposes(
                set(submission.requested_modules),
                asr_requested=submission.asr_requested,
                visual_model_requested=submission.visual_model_requested,
            )
            grants = self._current_grants(session, asset, purposes)
            return AnalysisContext(
                asset_id=asset.id,
                scope_id=asset.scope_id,
                asset_id_text=str(asset.id),
                source_sha256=asset.sha256.hex(),
                source_class=asset.source_class,
                path=path,
                metadata=metadata,
                grants=grants,
            )

    def _current_grants(
        self, session: Session, asset: MediaAsset, purposes: set[AnalysisPurpose]
    ) -> dict[AnalysisPurpose, AnalysisGrant]:
        result: dict[AnalysisPurpose, AnalysisGrant] = {}
        now = utc_now_naive()
        for purpose in sorted(purposes):
            grant = session.scalar(
                select(AnalysisGrant)
                .where(
                    AnalysisGrant.scope_id == asset.scope_id,
                    AnalysisGrant.asset_id == asset.id,
                    AnalysisGrant.purpose == purpose,
                    AnalysisGrant.state == "ACTIVE",
                )
                .order_by(AnalysisGrant.version.desc())
                .limit(1)
            )
            if grant is None or (grant.expires_at is not None and grant.expires_at <= now):
                raise MediaError(
                    code="ANALYSIS_AUTHORIZATION_REVOKED",
                    message=f"Analysis authorization is unavailable for {purpose}",
                    status_code=403,
                )
            result[purpose] = grant
        return result

    def _run(
        self,
        context: AnalysisContext,
        submission: AnalysisInput,
        work_directory: Path,
        lease: Lease,
    ) -> UUID:
        video = self.decoder.index_video(
            path=context.path,
            asset_id=context.asset_id_text,
            source_sha256=context.source_sha256,
            source_class=context.source_class,
            work_directory=work_directory,
        )
        recipe_digest = self._recipe_digest(submission)
        modules: dict[str, ModuleResult] = {}
        artifacts: list[ArtifactDraft] = []

        co_shot_identity = self._identity(
            context,
            video,
            module="COSHOT",
            algorithm_version="coframe.coshot/v0.2.3",
            schema_version="coframe.coshot-evidence/v1",
            config_sha256=sha256_file(COSHOT_FREEZE),
            dependency_digest=video.index.summary.index_sha256,
            purposes=("ORIGINAL_READ", "VISUAL_ANALYSIS"),
            preprocessing="shot-bgr/v1",
            model_weight=None,
        )
        cached_shot = self._cache_coshot(co_shot_identity)
        if cached_shot is None:
            self._stage(TaskStage.SHOT_ANALYSIS)
            shot_data = self._run_coshot(video)
            decision_bytes = json.dumps(
                {
                    "schema_version": "coframe.coshot-decisions/v1",
                    "decisions": list(shot_data.decisions),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            artifacts.append(
                self._artifact(
                    "coshot-decisions",
                    "COSHOT",
                    "STRUCTURED_FEATURE",
                    "application/json",
                    "json",
                    "coframe.coshot-decisions/v1",
                    "VISUAL_ANALYSIS",
                    decision_bytes,
                )
            )
            modules["COSHOT"] = self._module(
                context,
                video,
                co_shot_identity,
                "COSHOT",
                state="AVAILABLE",
                reason=None,
                algorithm_version="coframe.coshot/v0.2.3",
                schema_version="coframe.coshot-evidence/v1",
                config_sha256=sha256_file(COSHOT_FREEZE),
                model_weight=None,
                dependency_digest=video.index.summary.index_sha256,
                summary={
                    "shots": len(shot_data.shots),
                    "frames_processed": shot_data.frames_processed,
                },
                payload=shot_data,
                cache_hit=False,
            )
        else:
            cached_result, cached_shot_data = cached_shot
            modules["COSHOT"] = cached_result
            shot_data = cached_shot_data
        assert isinstance(shot_data, CoShotData)

        quality_identity = self._identity(
            context,
            video,
            module="COQUALITY",
            algorithm_version="coframe.coquality/v0.1.1",
            schema_version="coframe.coquality-result/v1",
            config_sha256=sha256_file(COQUALITY_FREEZE),
            dependency_digest=canonical_digest([row.interval_id for row in shot_data.shots]),
            purposes=("ORIGINAL_READ", "VISUAL_ANALYSIS"),
            preprocessing="shot-bgr/v1",
            model_weight=None,
        )
        cached_quality_result = self._cache_quality(quality_identity)
        if cached_quality_result is None:
            self._stage(TaskStage.QUALITY_ANALYSIS)
            quality_config = self._coquality_config()
            with closing(self.decoder.frames(video)) as samples:
                quality = CoQuality().run(
                    samples,
                    list(shot_data.shots),
                    quality_config,
                    cancel=self._cancelled,
                )
            if quality.frames_processed != len(video.frames):
                raise MediaError(
                    code="ANALYSIS_QUALITY_FRAME_MISMATCH",
                    message="CoQuality did not cover every decoded source frame",
                )
            modules["COQUALITY"] = self._module(
                context,
                video,
                quality_identity,
                "COQUALITY",
                state=quality.state,
                reason=quality.reason,
                algorithm_version=quality.algorithm_version,
                schema_version=quality.schema_version,
                config_sha256=quality.config_sha256,
                model_weight=None,
                dependency_digest=quality_identity.dependency_digest,
                summary={
                    "windows": len(quality.windows),
                    "invalid_intervals": len(quality.invalid_intervals),
                    "uncertainty_intervals": len(quality.uncertainty_intervals),
                    "frames_processed": quality.frames_processed,
                },
                payload=quality,
                cache_hit=False,
            )
        else:
            cached_result, quality = cached_quality_result
            modules["COQUALITY"] = cached_result
        assert isinstance(quality, CoQualityResult)

        cokey_identity = self._identity(
            context,
            video,
            module="COKEY",
            algorithm_version="coframe.cokey/v0.1.1",
            schema_version="coframe.cokey-result/v1",
            config_sha256=self._cokey_cache_config(),
            dependency_digest=canonical_digest(
                [shot_data.shots[0].interval_id if shot_data.shots else "", quality.config_sha256]
            ),
            purposes=("ORIGINAL_READ", "VISUAL_ANALYSIS"),
            preprocessing="shot-bgr/v1",
            model_weight=None,
        )
        cached_key_result = self._cache_cokey(cokey_identity)
        if cached_key_result is None:
            self._stage(TaskStage.KEYFRAME_ANALYSIS)
            key_config = self._cokey_config()
            manager = CoKey()
            with closing(self.decoder.frames(video)) as samples:
                collection = manager.collect(
                    samples,
                    list(shot_data.shots),
                    key_config,
                    cancel=self._cancelled,
                )
            keyframes = select_with_formal_quality(
                collection,
                quality,
                self.settings.analysis_max_keyframes,
                key_config,
            )
            modules["COKEY"] = self._module(
                context,
                video,
                cokey_identity,
                "COKEY",
                state=keyframes.state,
                reason=keyframes.reason,
                algorithm_version=keyframes.algorithm_version,
                schema_version=keyframes.schema_version,
                config_sha256=keyframes.config_sha256,
                model_weight=None,
                dependency_digest=cokey_identity.dependency_digest,
                summary={
                    "keyframes": len(keyframes.keyframes),
                    "uncovered_shots": len(keyframes.uncovered_shots),
                    "candidate_frames": keyframes.candidate_frames,
                },
                payload=keyframes,
                cache_hit=False,
            )
        else:
            cached_result, keyframes = cached_key_result
            modules["COKEY"] = cached_result
        assert isinstance(keyframes, CokeyResult)

        audio_identity = self._identity(
            context,
            video,
            module="COAUDIO",
            algorithm_version="coframe.coaudio/v0.1.1",
            schema_version="coframe.audio-feature/v2",
            config_sha256=AudioFeatureConfig().sha256,
            dependency_digest=video.index.summary.index_sha256,
            purposes=("ORIGINAL_READ", "AUDIO_FEATURE"),
            preprocessing="ffmpeg-swr-aresample/v1",
            model_weight=None,
        )
        cached_audio_result = self._cache_audio(audio_identity)
        if cached_audio_result is None:
            self._stage(TaskStage.AUDIO_ANALYSIS)
            audio = self._run_audio(context, video)
            if audio.fingerprint is not None:
                fingerprint_bytes = audio.fingerprint.model_dump_json().encode("utf-8")
                artifacts.append(
                    self._artifact(
                        "audio-fingerprint",
                        "COAUDIO",
                        "AUDIO_FINGERPRINT",
                        "application/json",
                        "json",
                        audio.fingerprint.schema_version,
                        "AUDIO_FEATURE",
                        fingerprint_bytes,
                        subject=audio.fingerprint.fingerprint_object_id,
                    )
                )
            modules["COAUDIO"] = self._module(
                context,
                video,
                audio_identity,
                "COAUDIO",
                state=audio.state,
                reason=audio.reason_code,
                algorithm_version=audio.algorithm_version,
                schema_version=audio.schema_version,
                config_sha256=audio.config_sha256,
                model_weight=None,
                dependency_digest=audio_identity.dependency_digest,
                summary={
                    "clock_runs": len(audio.clock_runs),
                    "fingerprint_count": (
                        audio.fingerprint.fingerprint_count if audio.fingerprint else 0
                    ),
                    "decoded_sample_count": audio.decoded_sample_count,
                },
                payload=audio,
                cache_hit=False,
            )
        else:
            cached_result, audio = cached_audio_result
            modules["COAUDIO"] = cached_result
        assert isinstance(audio, AudioAnalysisResult)

        visual_config = self._visual_config()
        visual_identity = self._identity(
            context,
            video,
            module="COSENSE_VISUAL",
            algorithm_version=COSENSE_VERSION,
            schema_version="coframe.visual-feature/v1",
            config_sha256=visual_config.sha256,
            dependency_digest=canonical_digest([key.keyframe_id for key in keyframes.keyframes]),
            purposes=("ORIGINAL_READ", "VISUAL_ANALYSIS"),
            preprocessing="normalized-display/v1",
            model_weight=None,
        )
        cached_visual = self._cache_visual(visual_identity)
        model_requested = bool(
            submission.visual_model_requested and "COSENSE_SEMANTIC" in submission.requested_modules
        )
        if cached_visual is None:
            self._stage(TaskStage.SENSE_ANALYSIS)
            sense = self._run_sense(
                video,
                keyframes,
                visual_config,
                collect_visual=True,
                run_model=model_requested,
            )
            visuals = sense.visuals
            for keyframe in keyframes.keyframes:
                preview = next(
                    (
                        item
                        for item in self._last_keyframe_pixels
                        if item[0] == keyframe.keyframe_id
                    ),
                    None,
                )
                if preview is None:
                    continue
                artifacts.append(
                    self._artifact(
                        f"keyframe-image:{keyframe.keyframe_id}",
                        "COSENSE_VISUAL",
                        "KEYFRAME_IMAGE",
                        "image/png",
                        "png",
                        "coframe.keyframe-preview/v1",
                        "VISUAL_ANALYSIS",
                        preview[1],
                        subject=keyframe.keyframe_id,
                    )
                )
            if visuals:
                orb_payload = {
                    "schema_version": "coframe.cosense-orb/v1",
                    "items": [
                        {
                            "keyframe_id": row.keyframe_id,
                            "frame_index": row.frame.frame_index,
                            "points": row.orb_points,
                            "descriptors": row.orb_descriptors,
                        }
                        for row in visuals
                    ],
                }
                artifacts.append(
                    self._artifact(
                        "cosense-orb",
                        "COSENSE_VISUAL",
                        "ORB_DESCRIPTOR",
                        "application/json",
                        "json",
                        "coframe.cosense-orb/v1",
                        "VISUAL_ANALYSIS",
                        json.dumps(orb_payload, separators=(",", ":")).encode("utf-8"),
                        subject="cosense-orb",
                    )
                )
            modules["COSENSE_VISUAL"] = self._module(
                context,
                video,
                visual_identity,
                "COSENSE_VISUAL",
                state=_counter_state(row.state for row in visuals),
                reason=None if visuals else "NO_VISUAL_KEYFRAMES",
                algorithm_version=COSENSE_VERSION,
                schema_version="coframe.visual-feature/v1",
                config_sha256=visual_config.sha256,
                model_weight=None,
                dependency_digest=visual_identity.dependency_digest,
                summary={
                    "features": len(visuals),
                    "partial": sum(row.state == "PARTIAL" for row in visuals),
                },
                payload=visuals,
                cache_hit=False,
            )
        else:
            result, visuals = cached_visual
            modules["COSENSE_VISUAL"] = result
            sense = None
        assert isinstance(visuals, tuple)

        visual_digest = canonical_digest(
            [
                {
                    "keyframe_id": row.keyframe_id,
                    "state": row.state,
                    "pixel_sha256": row.pixel_sha256,
                    "uncertainty": row.uncertainty,
                }
                for row in visuals
            ]
        )
        semantic_config = canonical_digest(
            {
                "model": VISION.model_dump(mode="json"),
                "labels": LABEL_DIGEST,
                "preprocessing": VISION.preprocessing_version,
            }
        )
        semantic_identity = self._identity(
            context,
            video,
            module="COSENSE_SEMANTIC",
            algorithm_version=COSENSE_VERSION,
            schema_version="coframe.semantic-feature/v1",
            config_sha256=semantic_config,
            dependency_digest=visual_digest,
            purposes=(
                ("ORIGINAL_READ", "SEMANTIC_EMBEDDING", "VISUAL_ANALYSIS")
                if model_requested
                else ("ORIGINAL_READ", "VISUAL_ANALYSIS")
            ),
            preprocessing=VISION.preprocessing_version,
            model_weight=VISION.weight_sha256,
        )
        cached_semantic = self._cache_semantic(semantic_identity)
        if cached_semantic is not None:
            result, semantics = cached_semantic
            modules["COSENSE_SEMANTIC"] = result
        elif not model_requested:
            semantics = ()
            modules["COSENSE_SEMANTIC"] = self._module(
                context,
                video,
                semantic_identity,
                "COSENSE_SEMANTIC",
                state="UNAVAILABLE",
                reason="USER_DISABLED",
                algorithm_version=COSENSE_VERSION,
                schema_version="coframe.semantic-feature/v1",
                config_sha256=semantic_config,
                model_weight=VISION.weight_sha256,
                dependency_digest=visual_digest,
                summary={"features": 0},
                payload=(),
                cache_hit=False,
            )
        else:
            if sense is None:
                self._stage(TaskStage.SENSE_ANALYSIS)
                sense = self._run_sense(
                    video,
                    keyframes,
                    visual_config,
                    collect_visual=False,
                    run_model=True,
                )
            semantics = sense.semantics
            for index, feature in enumerate(semantics):
                if not feature.embedding:
                    continue
                embedding_payload = {
                    "schema_version": "coframe.image-embedding/v1",
                    "dimension": feature.dimension,
                    "normalization": feature.normalization,
                    "values": list(feature.embedding),
                }
                artifacts.append(
                    self._artifact(
                        f"semantic-embedding:{index}",
                        "COSENSE_SEMANTIC",
                        "VISUAL_EMBEDDING",
                        "application/json",
                        "json",
                        "coframe.image-embedding/v1",
                        "SEMANTIC_EMBEDDING",
                        json.dumps(embedding_payload, separators=(",", ":")).encode("utf-8"),
                        subject=f"semantic:{index}",
                    )
                )
            available = [
                row.state for row in semantics if row.variant in {"IMAGE_EMBEDDING", "SCENE_LABELS"}
            ]
            modules["COSENSE_SEMANTIC"] = self._module(
                context,
                video,
                semantic_identity,
                "COSENSE_SEMANTIC",
                state=_counter_state(available),
                reason=(
                    None if any(row == "AVAILABLE" for row in available) else "MODEL_UNAVAILABLE"
                ),
                algorithm_version=COSENSE_VERSION,
                schema_version="coframe.semantic-feature/v1",
                config_sha256=semantic_config,
                model_weight=VISION.weight_sha256,
                dependency_digest=visual_digest,
                summary={
                    "features": len(semantics),
                    "available": sum(row.state == "AVAILABLE" for row in semantics),
                },
                payload=semantics,
                cache_hit=False,
            )
        assert isinstance(semantics, tuple)

        asr: SemanticFeature | None = None
        asr_segments: tuple[dict[str, object], ...] = ()
        if "COSENSE_ASR" in submission.requested_modules:
            asr_purposes: tuple[AnalysisPurpose, ...] = (
                ("ORIGINAL_READ", "AUDIO_FEATURE", "ASR_TRANSCRIPT")
                if submission.asr_requested
                else ("ORIGINAL_READ", "AUDIO_FEATURE")
            )
            asr_identity = self._identity(
                context,
                video,
                module="COSENSE_ASR",
                algorithm_version=COSENSE_VERSION,
                schema_version="coframe.semantic-feature/v1",
                config_sha256=canonical_digest(WHISPER.model_dump(mode="json")),
                dependency_digest=canonical_digest(
                    {
                        "audio": audio.time_mapping_id,
                        "state": audio.state,
                        "reason": audio.reason_code,
                    }
                ),
                purposes=asr_purposes,
                preprocessing=WHISPER.preprocessing_version,
                model_weight=WHISPER.weight_sha256,
            )
            cached_asr = self._cache_asr(asr_identity)
            if cached_asr is not None:
                result, asr, asr_segments = cached_asr
                modules["COSENSE_ASR"] = result
            elif not submission.asr_requested:
                asr = self._asr_unavailable(context, reason="ASR_NOT_REQUESTED")
                modules["COSENSE_ASR"] = self._module(
                    context,
                    video,
                    asr_identity,
                    "COSENSE_ASR",
                    state="UNAVAILABLE",
                    reason="ASR_NOT_REQUESTED",
                    algorithm_version=COSENSE_VERSION,
                    schema_version="coframe.semantic-feature/v1",
                    config_sha256=asr_identity.config_sha256,
                    model_weight=WHISPER.weight_sha256,
                    dependency_digest=asr_identity.dependency_digest,
                    summary={"segments": 0},
                    payload=asr,
                    cache_hit=False,
                )
            else:
                asr, asr_segments = self._run_asr(context, video, audio)
                modules["COSENSE_ASR"] = self._module(
                    context,
                    video,
                    asr_identity,
                    "COSENSE_ASR",
                    state=asr.state,
                    reason=asr.reason,
                    algorithm_version=COSENSE_VERSION,
                    schema_version="coframe.semantic-feature/v1",
                    config_sha256=asr_identity.config_sha256,
                    model_weight=WHISPER.weight_sha256,
                    dependency_digest=asr_identity.dependency_digest,
                    summary={"segments": len(asr_segments)},
                    payload=asr,
                    cache_hit=False,
                )

        frame_index_artifact = self._artifact(
            "frame-index",
            "COSHOT",
            "STRUCTURED_FEATURE",
            "application/x-ndjson",
            "jsonl",
            "coframe.frame-index/v1",
            "ORIGINAL_READ",
            video.index_bytes,
        )
        artifacts.append(frame_index_artifact)
        dependency_map = {
            "COQUALITY": ("COSHOT",),
            "COKEY": ("COSHOT", "COQUALITY"),
            "COSENSE_VISUAL": ("COKEY", "COQUALITY"),
            "COSENSE_SEMANTIC": ("COSENSE_VISUAL",),
            "COSENSE_ASR": ("COAUDIO",),
        }
        for module_name, dependencies in dependency_map.items():
            if module_name in modules:
                modules[module_name].dependencies = dependencies
        bundle = AnalysisBundle(
            context=context,
            submission=submission,
            video=video,
            recipe_digest=recipe_digest,
            modules=modules,
            co_shot=shot_data,
            quality=quality,
            cokey=keyframes,
            audio=audio,
            visuals=visuals,
            semantics=semantics,
            artifacts=artifacts,
        )
        self._stage(TaskStage.FEATURE_VALIDATION)
        self._validate_bundle(bundle, asr_segments)
        self._stage(TaskStage.ANALYSIS_PUBLICATION)
        return self._publish(bundle, asr, asr_segments, lease)

    def _run_coshot(self, video: VideoInput) -> CoShotData:
        frozen = json.loads(COSHOT_FREEZE.read_text(encoding="utf-8"))
        base = CoShotConfig.model_validate(frozen["base_config"])
        fusion = FusionConfig.model_validate(frozen["fusion_config"])
        processor = EvidenceFusion(base, fusion)
        decisions: list[dict[str, object]] = []
        with closing(self.decoder.frames(video)) as samples:
            processor.scan(
                samples,
                lambda decision: decisions.append(decision.model_dump(mode="json")),
            )
        if processor.frames_processed != len(video.frames):
            raise MediaError(
                code="ANALYSIS_COSHOT_FRAME_MISMATCH",
                message="CoShot did not process every indexed source frame",
            )
        intervals = build_shot_intervals(
            list(video.frames),
            decisions,
            detector_version="coframe.coshot/v0.2.3",
            config_sha256=sha256_file(COSHOT_FREEZE),
        )
        first = video.frames[0]
        uncertain = [
            int(cast(dict[str, Any], anchor)["relative_time_us"])
            for row in decisions
            if row.get("category") == "UNCERTAIN"
            and isinstance((anchor := row.get("anchor")), dict)
        ]
        shots: list[CokeyShot] = []
        for interval in intervals:
            if interval.end_pts is None:
                raise MediaError(
                    code="ANALYSIS_UNKNOWN_TAIL_DURATION",
                    message="The final source frame has no verified display duration",
                )
            start_us = ticks_to_us(
                interval.start_pts,
                TimeBase(interval.time_base_num, interval.time_base_den),
            ) - ticks_to_us(first.pts, TimeBase(first.time_base_num, first.time_base_den))
            end_us = ticks_to_us(
                interval.end_pts,
                TimeBase(interval.time_base_num, interval.time_base_den),
            ) - ticks_to_us(first.pts, TimeBase(first.time_base_num, first.time_base_den))
            flags: list[UncertaintyFlag] = []
            if interval.segment_type == "TRANSITION":
                flags.append("TRANSITION_INTERVAL")
            if end_us - start_us < 100_000:
                flags.append("SHORT_INTERVAL")
            guard = 100_000
            if any(start_us - guard <= value <= end_us + guard for value in uncertain):
                flags.append("UPSTREAM_UNCERTAIN_NEAR_BOUNDARY")
            shots.append(
                CokeyShot(
                    interval_id=interval.interval_id,
                    asset_id=interval.asset_id,
                    source_sha256=interval.source_sha256,
                    source_stream_index=interval.source_stream_index,
                    detector_version=interval.detector_version,
                    detector_config_sha256=interval.config_sha256,
                    interval_kind=interval.segment_type,
                    transition_type=interval.transition_type,
                    start_frame_index=interval.start_frame_index,
                    end_frame_index_exclusive=interval.end_frame_index_exclusive,
                    start_pts=interval.start_pts,
                    end_pts=interval.end_pts,
                    time_base_num=interval.time_base_num,
                    time_base_den=interval.time_base_den,
                    start_relative_time_us=start_us,
                    end_relative_time_us=end_us,
                    uncertainty_flags=tuple(dict.fromkeys(flags)),
                )
            )
        return CoShotData(tuple(shots), tuple(decisions), processor.frames_processed)

    def _run_audio(self, context: AnalysisContext, video: VideoInput) -> AudioAnalysisResult:
        grant = context.grants["AUDIO_FEATURE"]
        audio_input = self.decoder.audio(video, authorization_reference=grant.reference)
        if audio_input.probe.metadata is None:
            return CoAudio.no_audio(
                asset_id=context.asset_id_text,
                source_sha256=context.source_sha256,
                config=AudioFeatureConfig(),
            )
        with closing(self.decoder.pcm(audio_input)) as chunks:
            return (
                CoAudio()
                .run(
                    chunks,
                    audio_input.probe.metadata,
                    AudioFeatureConfig(),
                    cancel=self._cancelled,
                )
                .result
            )

    def _run_sense(
        self,
        video: VideoInput,
        keyframes: CokeyResult,
        visual_config: VisualConfig,
        *,
        collect_visual: bool,
        run_model: bool,
    ) -> SenseData:
        by_frame = defaultdict(list)
        for keyframe in keyframes.keyframes:
            by_frame[keyframe.frame.frame_index].append(keyframe)
        visuals: list[VisualFeature] = []
        samples: list[FrameSample] = []
        pixels: list[tuple[str, bytes]] = []
        with closing(self.decoder.frames(video)) as source:
            for sample in source:
                for keyframe in by_frame.get(sample.metadata.identity.frame_index, ()):
                    if collect_visual:
                        feature = extract_visual(keyframe, sample, visual_config)
                        visuals.append(feature)
                    if run_model and len(samples) < self.settings.analysis_max_semantic_items:
                        samples.append(sample)
                    if collect_visual:
                        encoded, raw = cv2.imencode(
                            ".png",
                            np.frombuffer(sample.pixels, dtype=np.uint8).reshape(
                                sample.metadata.image.height,
                                sample.metadata.image.width,
                                3,
                            ),
                        )
                        if not encoded:
                            raise MediaError(
                                code="ANALYSIS_KEYFRAME_ENCODE_FAILED",
                                message="Verified keyframe image could not be encoded",
                            )
                        pixels.append((keyframe.keyframe_id, raw.tobytes()))
        self._last_keyframe_pixels = pixels
        semantics: list[SemanticFeature] = []
        process_json: list[dict[str, object]] = []
        if run_model and samples:
            model = LocalVision(
                self.settings.analysis_model_root,
                approved_licenses=frozenset({"Apache-2.0"}),
            )
            selected = {key.frame.frame_index: key for key in keyframes.keyframes}
            for offset in range(0, len(samples), 4):
                batch = tuple(samples[offset : offset + 4])
                quality = tuple(
                    selected[sample.metadata.identity.frame_index].formal_quality
                    for sample in batch
                )
                rows, metrics = model.interpret(
                    batch,
                    quality=quality,
                    timeout_seconds=min(self.settings.media_task_timeout_seconds, 120),
                    check_cancel=self._check_cancel,
                )
                semantics.extend(rows)
                if metrics is not None:
                    process_json.append(
                        {
                            "seconds": metrics.seconds,
                            "sampled_peak_working_set_bytes": (
                                metrics.sampled_peak_working_set_bytes
                            ),
                        }
                    )
        return SenseData(tuple(visuals), tuple(semantics), tuple(process_json))

    @property
    def _last_keyframe_pixels(self) -> list[tuple[str, bytes]]:
        return getattr(self, "_pixels", [])

    @_last_keyframe_pixels.setter
    def _last_keyframe_pixels(self, value: list[tuple[str, bytes]]) -> None:
        self._pixels = value

    def _run_asr(
        self,
        context: AnalysisContext,
        video: VideoInput,
        audio: AudioAnalysisResult,
    ) -> tuple[SemanticFeature, tuple[dict[str, object], ...]]:
        if audio.state == "UNAVAILABLE":
            return (
                self._asr_unavailable(context, reason=audio.reason_code or "NO_TIMED_SPEECH_INPUT"),
                (),
            )
        frozen = json.loads(COSENSE_FREEZE.read_text(encoding="utf-8"))
        whisper = LocalWhisper(
            self.settings.analysis_model_root,
            frozen["models"]["whisper_windows_files"],
            approved_licenses=frozenset({"MIT"}),
        )
        audio_input = self.decoder.audio(
            video,
            authorization_reference=context.grants["AUDIO_FEATURE"].reference,
        )
        grant = SpeechGrant(
            asset_id=context.asset_id_text,
            source_sha256=context.source_sha256,
            reference=context.grants["ASR_TRANSCRIPT"].reference,
            purpose="LOCAL_ASR",
            active=context.grants["ASR_TRANSCRIPT"].state == "ACTIVE",
        )
        with closing(self.decoder.pcm(audio_input)) as chunks:
            feature, _metrics = whisper.transcribe(
                audio,
                chunks,
                grant,
                timeout_seconds=min(self.settings.media_task_timeout_seconds, 120),
                check_cancel=self._check_cancel,
            )
        rows = tuple(
            {
                "clock_run_id": segment.clock_run_id,
                "start_us": segment.start_us,
                "end_us": segment.end_us,
                "text": segment.text,
                "timestamp_granularity": segment.timestamp_granularity,
            }
            for segment in feature.segments
        )
        return feature, rows

    def _asr_unavailable(self, context: AnalysisContext, *, reason: str) -> SemanticFeature:
        grant = context.grants.get("ASR_TRANSCRIPT")
        return SemanticFeature(
            variant="ASR_TRANSCRIPT",
            state="UNAVAILABLE",
            reason=reason,
            asset_id=context.asset_id_text,
            source_sha256=context.source_sha256,
            model=WHISPER,
            language="zh",
            authorization_ref=grant.reference if grant is not None else None,
        )

    def _identity(
        self,
        context: AnalysisContext,
        video: VideoInput,
        *,
        module: str,
        algorithm_version: str,
        schema_version: str,
        config_sha256: str,
        dependency_digest: str,
        purposes: tuple[AnalysisPurpose, ...],
        preprocessing: str,
        model_weight: str | None,
    ) -> AnalysisCacheIdentity:
        ordered = tuple(sorted(purposes))
        versions = tuple((purpose, context.grants[purpose].version) for purpose in ordered)
        return AnalysisCacheIdentity(
            scope_id=context.scope_id_text,
            asset_id=context.asset_id_text,
            source_sha256=context.source_sha256,
            source_stream_index=video.stream_index,
            source_time_map_version=video.index.summary.index_sha256,
            time_contract_version=CACHE_TIME_CONTRACT,
            module=module,
            algorithm_version=algorithm_version,
            schema_version=schema_version,
            config_sha256=config_sha256,
            dependency_digest=dependency_digest,
            model_weight_sha256=model_weight,
            preprocessing_version=preprocessing,
            runtime_identity=RUNTIME_IDENTITY,
            label_mapping_sha256=LABEL_DIGEST if model_weight == VISION.weight_sha256 else None,
            authorization_purposes=ordered,
            authorization_versions=versions,
        )

    def _module(
        self,
        context: AnalysisContext,
        video: VideoInput,
        identity: AnalysisCacheIdentity,
        module: str,
        *,
        state: str,
        reason: str | None,
        algorithm_version: str,
        schema_version: str,
        config_sha256: str,
        model_weight: str | None,
        dependency_digest: str,
        summary: dict[str, object],
        payload: Any,
        cache_hit: bool,
        dependencies: tuple[str, ...] = (),
    ) -> ModuleResult:
        summary = {
            **summary,
            "cache_reuse_class": cache_reuse_class(state, reason, module=module),
        }
        snapshot = [
            {
                "grant_id": str(context.grants[purpose].id),
                "purpose": purpose,
                "version": context.grants[purpose].version,
                "reference": context.grants[purpose].reference,
            }
            for purpose in cast(tuple[AnalysisPurpose, ...], identity.authorization_purposes)
        ]
        return ModuleResult(
            module=module,
            state=state,
            reason_code=reason,
            algorithm_version=algorithm_version,
            schema_version=schema_version,
            config_sha256=config_sha256,
            model_weight_sha256=model_weight,
            dependency_digest=dependency_digest,
            identity=identity,
            authorization_snapshot=snapshot,
            summary=summary,
            payload=payload,
            cache_hit=cache_hit,
            dependencies=dependencies,
        )

    def _cache_feature(
        self, identity: AnalysisCacheIdentity, module: str
    ) -> AnalysisFeatureVersion | None:
        with self.sessions.begin() as session:
            grant_ids: list[UUID] = []
            purposes: set[AnalysisPurpose] = set()
            for purpose, expected_version in identity.authorization_versions:
                grant = session.scalar(
                    select(AnalysisGrant)
                    .where(
                        AnalysisGrant.scope_id == UUID(hex=identity.scope_id),
                        AnalysisGrant.asset_id == UUID(identity.asset_id),
                        AnalysisGrant.purpose == purpose,
                        AnalysisGrant.version == expected_version,
                        AnalysisGrant.state == "ACTIVE",
                    )
                    .limit(1)
                )
                if grant is None:
                    return None
                grant_ids.append(grant.id)
                purposes.add(cast(AnalysisPurpose, purpose))
            candidate = session.scalar(
                select(AnalysisFeatureVersion)
                .where(
                    AnalysisFeatureVersion.scope_id == UUID(hex=identity.scope_id),
                    AnalysisFeatureVersion.asset_id == UUID(identity.asset_id),
                    AnalysisFeatureVersion.module == module,
                    AnalysisFeatureVersion.cache_key == _byte_digest(identity.sha256),
                    AnalysisFeatureVersion.publication_state == "PUBLISHED",
                )
                .order_by(AnalysisFeatureVersion.created_at.desc())
                .limit(1)
            )
            if candidate is None or not is_cache_reusable(
                candidate.state,
                candidate.reason_code,
                module=module,
            ):
                return None
            self.access.require(
                session,
                grant_ids,
                purposes=purposes,
                asset_id=UUID(identity.asset_id),
                scope_id=UUID(hex=identity.scope_id),
                lock=True,
            )
            try:
                self._validate_cached_version_objects(session, candidate)
            except MediaError as exc:
                candidate.publication_state = "INVALIDATED"
                candidate.summary_json = {
                    **dict(candidate.summary_json),
                    "cache_rejection": exc.code,
                }
                return None
            return candidate

    def _validate_cached_version_objects(
        self,
        session: Session,
        version: AnalysisFeatureVersion,
    ) -> None:
        trusted = TrustedArtifactAccess(session, self.settings, version.scope_id)
        trusted.require_version(version)
        if version.module == "COSHOT":
            artifact = session.scalar(
                select(AnalysisArtifact)
                .join(
                    AnalysisArtifactReference,
                    AnalysisArtifactReference.artifact_id == AnalysisArtifact.id,
                )
                .where(
                    AnalysisArtifactReference.feature_version_id == version.id,
                    AnalysisArtifactReference.state == "COMMITTED",
                    AnalysisArtifact.schema_version == "coframe.frame-index/v1",
                )
            )
            if artifact is None:
                raise MediaError(
                    code="ANALYSIS_FRAME_INDEX_UNAVAILABLE",
                    message="Cached CoShot frame index is unavailable",
                )
            trusted.read_json_lines(
                version,
                artifact.id,
                schema_version="coframe.frame-index/v1",
            )
        elif version.module == "COAUDIO":
            audio_row = session.scalar(
                select(AnalysisAudioRun).where(AnalysisAudioRun.feature_version_id == version.id)
            )
            if audio_row is not None and audio_row.payload_json.get("fingerprint_artifact_id"):
                trusted.read_json(
                    version,
                    UUID(str(audio_row.payload_json["fingerprint_artifact_id"])),
                    kind="AUDIO_FINGERPRINT",
                    schema_version=str(
                        audio_row.payload_json.get(
                            "fingerprint_schema_version",
                            "coframe.audio-fingerprint/v2",
                        )
                    ),
                    model_type=AudioFingerprintObject,
                )
        elif version.module == "COKEY":
            for keyframe_row in session.scalars(
                select(AnalysisKeyframe).where(AnalysisKeyframe.feature_version_id == version.id)
            ):
                artifact_value = keyframe_row.payload_json.get("preview_artifact_id")
                if artifact_value is None:
                    continue
                artifact_id = UUID(str(artifact_value))
                reference = session.scalar(
                    select(AnalysisArtifactReference)
                    .where(
                        AnalysisArtifactReference.artifact_id == artifact_id,
                        AnalysisArtifactReference.scope_id == version.scope_id,
                        AnalysisArtifactReference.asset_id == version.asset_id,
                        AnalysisArtifactReference.state == "COMMITTED",
                    )
                    .limit(1)
                )
                if reference is None:
                    raise MediaError(
                        code="ANALYSIS_KEYFRAME_IMAGE_UNAVAILABLE",
                        message="Cached keyframe image reference is unavailable",
                    )
                owner = session.get(
                    AnalysisFeatureVersion,
                    reference.feature_version_id,
                )
                if owner is None:
                    raise MediaError(
                        code="ANALYSIS_KEYFRAME_IMAGE_UNAVAILABLE",
                        message="Cached keyframe image owner is unavailable",
                    )
                content = trusted.read_bytes(
                    owner,
                    artifact_id,
                    kind="KEYFRAME_IMAGE",
                    schema_version="coframe.keyframe-preview/v1",
                )
                if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise MediaError(
                        code="ANALYSIS_KEYFRAME_IMAGE_INVALID",
                        message="Cached keyframe image is not a PNG",
                    )
        elif version.module == "COSENSE_VISUAL":
            for orb_artifact_id in set(
                session.scalars(
                    select(AnalysisVisualFeature.orb_artifact_id).where(
                        AnalysisVisualFeature.feature_version_id == version.id,
                        AnalysisVisualFeature.orb_artifact_id.is_not(None),
                    )
                )
            ):
                if orb_artifact_id is None:
                    continue
                trusted.read_json(
                    version,
                    orb_artifact_id,
                    kind="ORB_DESCRIPTOR",
                    schema_version="coframe.cosense-orb/v1",
                )
        elif version.module == "COSENSE_SEMANTIC":
            for semantic_row in session.scalars(
                select(AnalysisSemanticFeature).where(
                    AnalysisSemanticFeature.feature_version_id == version.id
                )
            ):
                artifact_value = semantic_row.payload_json.get("embedding_artifact_id")
                if artifact_value is None:
                    continue
                document = trusted.read_json(
                    version,
                    UUID(str(artifact_value)),
                    kind="VISUAL_EMBEDDING",
                    schema_version="coframe.image-embedding/v1",
                )
                if not document.get("values"):
                    raise MediaError(
                        code="ANALYSIS_EMBEDDING_INVALID",
                        message="Cached visual embedding has no values",
                    )

    def _cached_result(
        self, identity: AnalysisCacheIdentity, module: str
    ) -> AnalysisFeatureVersion | None:
        version = self._cache_feature(identity, module)
        if version is None:
            return None
        return version

    def _cache_coshot(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, CoShotData] | None:
        version = self._cached_result(identity, "COSHOT")
        if version is None:
            return None
        with self.sessions() as session:
            rows = list(
                session.scalars(
                    select(AnalysisShot)
                    .where(AnalysisShot.feature_version_id == version.id)
                    .order_by(AnalysisShot.start_us)
                )
            )
        shots = tuple(_from_json(CokeyShot, row.payload_json) for row in rows)
        result = self._cached_module(version)
        return result, CoShotData(
            shots,
            (),
            int(cast(int, result.summary.get("frames_processed", 0))),
        )

    def _cache_quality(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, CoQualityResult] | None:
        version = self._cached_result(identity, "COQUALITY")
        if version is None:
            return None
        with self.sessions() as session:
            rows = list(
                session.scalars(
                    select(AnalysisQualityWindow)
                    .where(AnalysisQualityWindow.feature_version_id == version.id)
                    .order_by(AnalysisQualityWindow.start_us)
                )
            )
        summary: dict[str, Any] = dict(version.summary_json)
        result = _from_json(
            CoQualityResult,
            {
                "state": cast(Any, version.state),
                "asset_id": str(UUID(identity.asset_id)),
                "source_sha256": identity.source_sha256,
                "source_stream_index": identity.source_stream_index,
                "config_sha256": identity.config_sha256,
                "windows": [
                    _from_json(QualityWindow, row.payload_json).model_dump(mode="json")
                    for row in rows
                ],
                "invalid_intervals": summary.pop("invalid_intervals", []),
                "uncertainty_intervals": summary.pop("uncertainty_intervals", []),
                "frames_processed": int(summary.pop("frames_processed", 0)),
                "unknown_window_count": int(summary.pop("unknown_window_count", 0)),
                "reason": str(summary.pop("reason", "")) or None,
            },
        )
        return self._cached_module(version), result

    def _cache_cokey(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, CokeyResult] | None:
        version = self._cached_result(identity, "COKEY")
        if version is None:
            return None
        with self.sessions() as session:
            rows = list(
                session.scalars(
                    select(AnalysisKeyframe)
                    .where(AnalysisKeyframe.feature_version_id == version.id)
                    .order_by(AnalysisKeyframe.shot_interval_id, AnalysisKeyframe.rank)
                )
            )
        summary: dict[str, Any] = dict(version.summary_json)
        result = _from_json(
            CokeyResult,
            {
                "state": cast(Any, version.state),
                "selection_method": "cokey",
                "config_sha256": identity.config_sha256,
                "asset_id": str(UUID(identity.asset_id)),
                "source_sha256": identity.source_sha256,
                "source_stream_index": identity.source_stream_index,
                "global_budget": int(summary.pop("global_budget", 0)),
                "keyframes": [
                    _from_json(
                        Keyframe,
                        {
                            key: value
                            for key, value in row.payload_json.items()
                            if key != "preview_artifact_id"
                        },
                    ).model_dump(mode="json")
                    for row in rows
                ],
                "uncovered_shots": summary.pop("uncovered_shots", []),
                "candidate_frames": int(summary.pop("candidate_frames", 0)),
                "frames_processed": int(summary.pop("frames_processed", 0)),
                "peak_candidates_current_shot": int(summary.pop("peak_candidates_current_shot", 0)),
                "feature_cache_bytes_estimate": int(summary.pop("feature_cache_bytes_estimate", 0)),
                "reason": str(summary.pop("reason", "")) or None,
            },
        )
        return self._cached_module(version), result

    def _cache_audio(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, AudioAnalysisResult] | None:
        version = self._cached_result(identity, "COAUDIO")
        if version is None:
            return None
        with self.sessions() as session:
            row = session.scalar(
                select(AnalysisAudioRun).where(AnalysisAudioRun.feature_version_id == version.id)
            )
            if row is None:
                return None
            payload = dict(row.payload_json)
            artifact_id_value = payload.pop("fingerprint_artifact_id", None)
            fingerprint_count = int(cast(int | str, payload.pop("fingerprint_count", 0)))
            fingerprint_schema = str(
                payload.pop("fingerprint_schema_version", "coframe.audio-fingerprint/v2")
            )
            if artifact_id_value is not None:
                trusted = TrustedArtifactAccess(session, self.settings, version.scope_id)
                fingerprint = trusted.read_json(
                    version,
                    UUID(str(artifact_id_value)),
                    kind="AUDIO_FINGERPRINT",
                    schema_version=fingerprint_schema,
                    model_type=AudioFingerprintObject,
                )
                payload["fingerprint"] = fingerprint.model_dump(mode="json")
            elif fingerprint_count > 0:
                raise MediaError(
                    code="ANALYSIS_AUDIO_FINGERPRINT_UNAVAILABLE",
                    message="Cached audio fingerprint metadata has no trusted object",
                    status_code=409,
                )
            return self._cached_module(version), _from_json(AudioAnalysisResult, payload)

    def _cache_visual(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, tuple[VisualFeature, ...]] | None:
        version = self._cached_result(identity, "COSENSE_VISUAL")
        if version is None:
            return None
        with self.sessions() as session:
            rows = list(
                session.scalars(
                    select(AnalysisVisualFeature)
                    .where(AnalysisVisualFeature.feature_version_id == version.id)
                    .order_by(AnalysisVisualFeature.frame_index)
                )
            )
            orb_by_keyframe: dict[str, dict[str, object]] = {}
            artifact_ids = {row.orb_artifact_id for row in rows if row.orb_artifact_id is not None}
            for artifact_id in artifact_ids:
                trusted = TrustedArtifactAccess(session, self.settings, version.scope_id)
                document = trusted.read_json(
                    version,
                    artifact_id,
                    kind="ORB_DESCRIPTOR",
                    schema_version="coframe.cosense-orb/v1",
                )
                for item in document.get("items", []):
                    orb_by_keyframe[str(item["keyframe_id"])] = item
        return self._cached_module(version), tuple(
            _from_json(
                VisualFeature,
                {
                    **row.payload_json,
                    "orb_points": orb_by_keyframe.get(row.keyframe_id, {}).get("points", []),
                    "orb_descriptors": orb_by_keyframe.get(row.keyframe_id, {}).get(
                        "descriptors", []
                    ),
                },
            )
            for row in rows
        )

    def _cache_semantic(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, tuple[SemanticFeature, ...]] | None:
        version = self._cached_result(identity, "COSENSE_SEMANTIC")
        if version is None:
            return None
        with self.sessions() as session:
            rows = list(
                session.scalars(
                    select(AnalysisSemanticFeature)
                    .where(
                        AnalysisSemanticFeature.feature_version_id == version.id,
                        AnalysisSemanticFeature.variant.in_(("IMAGE_EMBEDDING", "SCENE_LABELS")),
                    )
                    .order_by(AnalysisSemanticFeature.frame_index, AnalysisSemanticFeature.variant)
                )
            )
            embeddings: dict[str, list[float]] = {}
            artifact_ids = {
                str(row.payload_json["embedding_artifact_id"])
                for row in rows
                if row.payload_json.get("embedding_artifact_id")
            }
            for artifact_id in artifact_ids:
                trusted = TrustedArtifactAccess(session, self.settings, version.scope_id)
                document = trusted.read_json(
                    version,
                    UUID(artifact_id),
                    kind="VISUAL_EMBEDDING",
                    schema_version="coframe.image-embedding/v1",
                )
                embeddings[artifact_id] = list(document["values"])
        return self._cached_module(version), tuple(
            _from_json(
                SemanticFeature,
                {
                    **{
                        key: value
                        for key, value in row.payload_json.items()
                        if key != "embedding_artifact_id"
                    },
                    "embedding": embeddings.get(
                        str(row.payload_json.get("embedding_artifact_id")),
                        [],
                    ),
                },
            )
            for row in rows
        )

    def _cache_asr(
        self, identity: AnalysisCacheIdentity
    ) -> tuple[ModuleResult, SemanticFeature, tuple[dict[str, object], ...]] | None:
        version = self._cached_result(identity, "COSENSE_ASR")
        if version is None:
            return None
        with self.sessions() as session:
            row = session.scalar(
                select(AnalysisSemanticFeature).where(
                    AnalysisSemanticFeature.feature_version_id == version.id,
                    AnalysisSemanticFeature.variant == "ASR_TRANSCRIPT",
                )
            )
            if row is None:
                return None
            segments = list(
                session.scalars(
                    select(AnalysisTranscriptSegment)
                    .where(AnalysisTranscriptSegment.semantic_feature_id == row.id)
                    .order_by(AnalysisTranscriptSegment.start_us)
                )
            )
            payload = dict(row.payload_json)
            payload["segments"] = [
                {
                    "clock_run_id": item.clock_run_id,
                    "start_us": item.start_us,
                    "end_us": item.end_us,
                    "text": item.text,
                    "timestamp_granularity": item.timestamp_granularity,
                }
                for item in segments
            ]
        feature = _from_json(SemanticFeature, payload)
        rows = tuple(
            {
                "clock_run_id": item.clock_run_id,
                "start_us": item.start_us,
                "end_us": item.end_us,
                "text": item.text,
                "timestamp_granularity": item.timestamp_granularity,
            }
            for item in segments
        )
        return self._cached_module(version), feature, rows

    def _cached_module(self, version: AnalysisFeatureVersion) -> ModuleResult:
        dependencies = tuple(sorted(item.module for item in self._find_dependencies(version.id)))
        return ModuleResult(
            module=version.module,
            state=version.state,
            reason_code=version.reason_code,
            algorithm_version=version.algorithm_version,
            schema_version=version.schema_version,
            config_sha256=version.config_sha256.hex(),
            model_weight_sha256=(
                version.model_weight_sha256.hex() if version.model_weight_sha256 else None
            ),
            dependency_digest=version.dependency_digest.hex(),
            identity=cast(AnalysisCacheIdentity, None),
            authorization_snapshot=list(version.authorization_snapshot),
            summary=dict(version.summary_json),
            payload=None,
            cache_hit=True,
            feature_version_id=version.id,
            dependencies=dependencies,
        )

    def _find_dependencies(self, feature_version_id: UUID) -> list[AnalysisFeatureVersion]:
        with self.sessions() as session:
            ids = list(
                session.scalars(
                    select(AnalysisFeatureDependency.dependency_version_id).where(
                        AnalysisFeatureDependency.feature_version_id == feature_version_id
                    )
                )
            )
            if not ids:
                return []
            return list(
                session.scalars(
                    select(AnalysisFeatureVersion).where(AnalysisFeatureVersion.id.in_(ids))
                )
            )

    def _validate_bundle(
        self,
        bundle: AnalysisBundle,
        asr_segments: tuple[dict[str, object], ...],
    ) -> None:
        if not bundle.co_shot.shots:
            raise MediaError(
                code="ANALYSIS_NO_SHOT_PARTITION",
                message="CoShot did not produce a complete source partition",
            )
        if bundle.quality.frames_processed != len(bundle.video.frames):
            raise MediaError(
                code="ANALYSIS_PARTIAL_QUALITY_COVERAGE",
                message="Quality evidence does not cover the complete source frame range",
            )
        shots = tuple(sorted(bundle.co_shot.shots, key=lambda row: row.start_frame_index))
        if (
            shots[0].start_frame_index != 0
            or shots[-1].end_frame_index_exclusive != len(bundle.video.frames)
            or any(
                left.end_frame_index_exclusive != right.start_frame_index
                for left, right in pairwise(shots)
            )
        ):
            raise MediaError(
                code="ANALYSIS_SHOT_PARTITION_INVALID",
                message="CoShot intervals do not form an exact source-frame partition",
            )
        for shot in shots:
            start_frame = bundle.video.frames[shot.start_frame_index]
            if (
                shot.asset_id != bundle.video.asset_id
                or shot.source_sha256 != bundle.video.source_sha256
                or shot.source_stream_index != bundle.video.stream_index
                or shot.start_relative_time_us != start_frame.relative_time_us
            ):
                raise MediaError(
                    code="ANALYSIS_SHOT_SOURCE_IDENTITY_INVALID",
                    message="CoShot interval does not preserve its source frame identity",
                )
        quality_windows = tuple(
            sorted(bundle.quality.windows, key=lambda row: row.start_frame_index)
        )
        if (
            not quality_windows
            or quality_windows[0].start_frame_index != 0
            or quality_windows[-1].end_frame_index_exclusive != len(bundle.video.frames)
            or any(
                left.end_frame_index_exclusive != right.start_frame_index
                for left, right in pairwise(quality_windows)
            )
        ):
            raise MediaError(
                code="ANALYSIS_QUALITY_COVERAGE_INVALID",
                message="CoQuality windows do not form an exact source-frame partition",
            )
        shot_ids = {shot.interval_id for shot in shots}
        quality_by_id = {row.quality_window_id: row for row in quality_windows}
        if any(row.shot_interval_id not in shot_ids for row in quality_windows):
            raise MediaError(
                code="ANALYSIS_QUALITY_SHOT_REFERENCE_INVALID",
                message="A quality window references an unknown shot interval",
            )
        if any(
            key.frame.frame_index not in {frame.frame_index for frame in bundle.video.frames}
            for key in bundle.cokey.keyframes
        ):
            raise MediaError(
                code="ANALYSIS_KEYFRAME_IDENTITY_INVALID",
                message="A selected keyframe does not resolve to an exact source frame",
            )
        for keyframe in bundle.cokey.keyframes:
            matching_shot = next(
                (row for row in shots if row.interval_id == keyframe.shot_interval_id),
                None,
            )
            if matching_shot is None or not (
                matching_shot.start_frame_index
                <= keyframe.frame.frame_index
                < matching_shot.end_frame_index_exclusive
            ):
                raise MediaError(
                    code="ANALYSIS_KEYFRAME_SHOT_REFERENCE_INVALID",
                    message="A keyframe falls outside its referenced shot",
                )
            if keyframe.formal_quality is not None:
                quality = quality_by_id.get(keyframe.formal_quality.quality_window_id)
                if quality is None or not (
                    quality.start_frame_index
                    <= keyframe.frame.frame_index
                    < quality.end_frame_index_exclusive
                ):
                    raise MediaError(
                        code="ANALYSIS_KEYFRAME_QUALITY_REFERENCE_INVALID",
                        message="A keyframe references an unavailable quality window",
                    )
        audio = bundle.audio
        first = bundle.video.frames[0]
        if audio.stream is not None and (
            audio.stream.asset_id != bundle.video.asset_id
            or audio.stream.source_sha256 != bundle.video.source_sha256
            or audio.stream.video_first_pts != first.pts
            or audio.stream.video_first_time_us != first.source_time_us
            or audio.stream.video_index_sha256
            not in {None, bundle.video.index.summary.index_sha256}
        ):
            raise MediaError(
                code="ANALYSIS_AUDIO_SOURCE_IDENTITY_INVALID",
                message="CoAudio stream identity does not match the indexed video source",
            )
        if len({row.clock_run_id for row in audio.clock_runs}) != len(audio.clock_runs) or any(
            left.first_sample_relative_time_us > right.first_sample_relative_time_us
            for left, right in pairwise(audio.clock_runs)
        ):
            raise MediaError(
                code="ANALYSIS_AUDIO_CLOCK_ORDER_INVALID",
                message="CoAudio clock runs are duplicated or not ordered",
            )
        clock_by_id = {row.clock_run_id: row for row in audio.clock_runs}
        if any(
            cast(int, segment["end_us"]) <= cast(int, segment["start_us"])
            for segment in asr_segments
        ):
            raise MediaError(
                code="ANALYSIS_ASR_INTERVAL_INVALID",
                message="ASR output contains an invalid time interval",
            )
        if any(
            (row := clock_by_id.get(str(segment["clock_run_id"]))) is None
            or cast(int, segment["start_us"]) < row.first_sample_relative_time_us
            or cast(int, segment["end_us"]) > row.end_relative_time_us
            for segment in asr_segments
        ):
            raise MediaError(
                code="ANALYSIS_ASR_TIME_REFERENCE_INVALID",
                message="ASR timestamps do not resolve to a trusted audio clock run",
            )
        total = sum(item.staged.size_bytes for item in bundle.artifacts)
        if total > self.settings.analysis_max_artifact_bytes * 8:
            raise MediaError(
                code="ANALYSIS_ARTIFACT_TOTAL_BUDGET",
                message="Derived feature objects exceed the task publication budget",
            )

    def _publish(
        self,
        bundle: AnalysisBundle,
        asr: SemanticFeature | None,
        asr_segments: tuple[dict[str, object], ...],
        lease: Lease,
    ) -> UUID:
        control = operation.get()
        if control is None:
            raise RuntimeError("Analysis publication requires an active Worker control")
        run_id = uuid7()
        now = utc_now_naive()
        with self.sessions.begin() as session:
            control.fence(session, publishing=True)
            session.scalar(
                select(MediaAsset)
                .where(
                    MediaAsset.id == bundle.context.asset_id,
                    MediaAsset.scope_id == bundle.context.scope_id,
                )
                .with_for_update()
            )
            self.access.require(
                session,
                [grant.id for grant in bundle.context.grants.values()],
                purposes=set(bundle.context.grants),
                asset_id=bundle.context.asset_id,
                scope_id=bundle.context.scope_id,
                lock=True,
            )
            self._coalesce_concurrent_results(session, bundle)
            run = AnalysisRun(
                id=run_id,
                scope_id=bundle.context.scope_id,
                asset_id=bundle.context.asset_id,
                task_id=lease.task_id,
                schema_version=ANALYSIS_SCHEMA,
                source_sha256=_byte_digest(bundle.context.source_sha256),
                source_stream_index=bundle.video.stream_index,
                source_time_base_num=bundle.video.index.summary.time_base_num,
                source_time_base_den=bundle.video.index.summary.time_base_den,
                requested_modules=sorted(bundle.modules),
                recipe_digest=_byte_digest(bundle.recipe_digest),
                authorization_snapshot=[
                    {
                        "grant_id": str(grant.id),
                        "purpose": purpose,
                        "version": grant.version,
                    }
                    for purpose, grant in sorted(bundle.context.grants.items())
                ],
                lifecycle=bundle.lifecycle,
                partial_reasons=bundle.partial_reasons,
                metrics_json={
                    "frames": len(bundle.video.frames),
                    "shots": len(bundle.co_shot.shots),
                    "quality_windows": len(bundle.quality.windows),
                    "keyframes": len(bundle.cokey.keyframes),
                    "audio_state": bundle.audio.state,
                    "visual_features": len(bundle.visuals),
                    "semantic_features": len(bundle.semantics),
                    "asr_segments": len(asr_segments),
                },
                created_at=now,
                completed_at=now,
            )
            session.add(run)
            session.flush()
            version_ids: dict[str, UUID] = {}
            for module, result in bundle.modules.items():
                if result.feature_version_id is None:
                    result.feature_version_id = uuid7()
                    version = AnalysisFeatureVersion(
                        id=result.feature_version_id,
                        scope_id=bundle.context.scope_id,
                        asset_id=bundle.context.asset_id,
                        created_by_run_id=run_id,
                        module=module,
                        schema_version=result.schema_version,
                        algorithm_version=result.algorithm_version,
                        config_sha256=_byte_digest(result.config_sha256),
                        cache_key=_byte_digest(result.identity.sha256),
                        dependency_digest=_byte_digest(result.dependency_digest),
                        model_weight_sha256=(
                            _byte_digest(result.model_weight_sha256)
                            if result.model_weight_sha256
                            else None
                        ),
                        state=result.state,
                        reason_code=result.reason_code,
                        authorization_snapshot=result.authorization_snapshot,
                        summary_json=result.summary,
                        publication_state="PUBLISHED",
                        created_at=now,
                    )
                    session.add(version)
                    session.flush()
                version_ids[module] = result.feature_version_id
                session.add(
                    AnalysisRunModule(
                        run_id=run_id,
                        module=module,
                        feature_version_id=result.feature_version_id,
                        cache_hit=result.cache_hit,
                    )
                )
            for module, result in bundle.modules.items():
                if result.cache_hit:
                    continue
                for dependency in result.dependencies:
                    if dependency in version_ids:
                        session.add(
                            AnalysisFeatureDependency(
                                feature_version_id=version_ids[module],
                                dependency_version_id=version_ids[dependency],
                            )
                        )

            artifact_by_subject: dict[str, UUID] = {}
            artifact_by_ref: dict[str, UUID] = {}
            artifact_owners: dict[UUID, set[tuple[str, AnalysisPurpose]]] = defaultdict(set)
            for draft in bundle.artifacts:
                if bundle.modules[draft.module].cache_hit:
                    continue
                stored = self.objects.commit(bundle.context.scope_id, draft.staged)
                existing = session.scalar(
                    select(AnalysisArtifact).where(
                        AnalysisArtifact.scope_id == bundle.context.scope_id,
                        AnalysisArtifact.sha256 == _byte_digest(stored.sha256),
                        AnalysisArtifact.kind == draft.kind,
                    )
                )
                grant = bundle.context.grants[draft.grant_purpose]
                if existing is None:
                    existing = AnalysisArtifact(
                        scope_id=bundle.context.scope_id,
                        asset_id=bundle.context.asset_id,
                        created_by_run_id=run_id,
                        authorization_grant_id=grant.id,
                        kind=draft.kind,
                        object_key=stored.object_key,
                        content_type=draft.content_type,
                        format_name=draft.format_name,
                        schema_version=draft.schema_version,
                        dtype=draft.dtype,
                        shape_json=draft.shape,
                        size_bytes=stored.size_bytes,
                        sha256=_byte_digest(stored.sha256),
                        state="COMMITTED",
                        created_at=now,
                    )
                    session.add(existing)
                    session.flush()
                artifact_by_ref[draft.ref] = existing.id
                if draft.subject:
                    artifact_by_subject[draft.subject] = existing.id
                artifact_owners[existing.id].add((draft.module, draft.grant_purpose))
            for artifact_id, owners in artifact_owners.items():
                for module, grant_purpose in sorted(owners):
                    if module not in version_ids or bundle.modules[module].cache_hit:
                        continue
                    linked = session.get(
                        AnalysisFeatureArtifact,
                        (version_ids[module], artifact_id),
                    )
                    if linked is None:
                        ordinal = int(
                            session.scalar(
                                select(func.count())
                                .select_from(AnalysisFeatureArtifact)
                                .where(
                                    AnalysisFeatureArtifact.feature_version_id
                                    == version_ids[module]
                                )
                            )
                            or 0
                        )
                        session.add(
                            AnalysisFeatureArtifact(
                                feature_version_id=version_ids[module],
                                artifact_id=artifact_id,
                                ordinal=ordinal,
                            )
                        )
                    grant = bundle.context.grants[grant_purpose]
                    reference_identity = canonical_digest(
                        {
                            "schema_version": "coframe.analysis-artifact-reference/v1",
                            "scope_id": str(bundle.context.scope_id),
                            "asset_id": str(bundle.context.asset_id),
                            "feature_version_id": str(version_ids[module]),
                            "artifact_id": str(artifact_id),
                            "grant_id": str(grant.id),
                            "purpose": grant_purpose,
                        }
                    )
                    existing_reference = session.scalar(
                        select(AnalysisArtifactReference).where(
                            AnalysisArtifactReference.feature_version_id == version_ids[module],
                            AnalysisArtifactReference.artifact_id == artifact_id,
                            AnalysisArtifactReference.authorization_grant_id == grant.id,
                        )
                    )
                    if existing_reference is None:
                        session.add(
                            AnalysisArtifactReference(
                                scope_id=bundle.context.scope_id,
                                asset_id=bundle.context.asset_id,
                                feature_version_id=version_ids[module],
                                artifact_id=artifact_id,
                                authorization_grant_id=grant.id,
                                authorization_purpose=grant_purpose,
                                reference_sha256=_byte_digest(reference_identity),
                                state="COMMITTED",
                                created_at=now,
                            )
                        )

            if not bundle.modules["COSHOT"].cache_hit:
                self._persist_coshot(session, run_id, version_ids["COSHOT"], bundle)
            if not bundle.modules["COQUALITY"].cache_hit:
                self._persist_quality(session, run_id, version_ids["COQUALITY"], bundle)
            if not bundle.modules["COKEY"].cache_hit:
                self._persist_cokey(
                    session,
                    run_id,
                    version_ids["COKEY"],
                    bundle,
                    artifact_by_subject,
                )
            if not bundle.modules["COAUDIO"].cache_hit:
                self._persist_audio(
                    session,
                    run_id,
                    version_ids["COAUDIO"],
                    bundle,
                    artifact_by_subject,
                )
            if not bundle.modules["COSENSE_VISUAL"].cache_hit:
                self._persist_visual(
                    session,
                    run_id,
                    version_ids["COSENSE_VISUAL"],
                    bundle,
                    artifact_by_subject,
                )
            if not bundle.modules["COSENSE_SEMANTIC"].cache_hit:
                self._persist_semantic(
                    session,
                    run_id,
                    version_ids["COSENSE_SEMANTIC"],
                    bundle.semantics,
                    bundle,
                    artifact_by_subject,
                )
            if (
                asr is not None
                and "COSENSE_ASR" in version_ids
                and not bundle.modules["COSENSE_ASR"].cache_hit
            ):
                self._persist_asr(
                    session,
                    run_id,
                    version_ids["COSENSE_ASR"],
                    asr,
                    asr_segments,
                    bundle,
                )
            control.complete(session, run_id)
        return run_id

    def _coalesce_concurrent_results(
        self,
        session: Session,
        bundle: AnalysisBundle,
    ) -> None:
        """Reuse a concurrently published cache winner while the asset row is locked."""

        for module, result in bundle.modules.items():
            if result.cache_hit:
                continue
            grant_ids: list[UUID] = []
            purposes: set[AnalysisPurpose] = set()
            for purpose, expected_version in result.identity.authorization_versions:
                grant = session.scalar(
                    select(AnalysisGrant)
                    .where(
                        AnalysisGrant.scope_id == bundle.context.scope_id,
                        AnalysisGrant.asset_id == bundle.context.asset_id,
                        AnalysisGrant.purpose == purpose,
                        AnalysisGrant.version == expected_version,
                        AnalysisGrant.state == "ACTIVE",
                    )
                    .limit(1)
                )
                if grant is None:
                    break
                grant_ids.append(grant.id)
                purposes.add(cast(AnalysisPurpose, purpose))
            else:
                winner = session.scalar(
                    select(AnalysisFeatureVersion)
                    .where(
                        AnalysisFeatureVersion.scope_id == bundle.context.scope_id,
                        AnalysisFeatureVersion.asset_id == bundle.context.asset_id,
                        AnalysisFeatureVersion.module == module,
                        AnalysisFeatureVersion.cache_key == _byte_digest(result.identity.sha256),
                        AnalysisFeatureVersion.publication_state == "PUBLISHED",
                    )
                    .order_by(AnalysisFeatureVersion.created_at.desc())
                    .limit(1)
                )
                if winner is not None and is_cache_reusable(
                    winner.state,
                    winner.reason_code,
                    module=module,
                ):
                    self.access.require(
                        session,
                        grant_ids,
                        purposes=purposes,
                        asset_id=bundle.context.asset_id,
                        scope_id=bundle.context.scope_id,
                        lock=True,
                    )
                    try:
                        self._validate_cached_version_objects(session, winner)
                    except MediaError as exc:
                        winner.publication_state = "INVALIDATED"
                        winner.summary_json = {
                            **dict(winner.summary_json),
                            "cache_rejection": exc.code,
                        }
                        continue
                    result.feature_version_id = winner.id
                    result.cache_hit = True

    def _persist_coshot(
        self, session: Session, run_id: UUID, version_id: UUID, bundle: AnalysisBundle
    ) -> None:
        for shot in bundle.co_shot.shots:
            session.add(
                AnalysisShot(
                    run_id=run_id,
                    feature_version_id=version_id,
                    interval_id=shot.interval_id,
                    interval_kind=shot.interval_kind,
                    transition_type=shot.transition_type,
                    start_us=shot.start_relative_time_us,
                    end_us=shot.end_relative_time_us,
                    start_frame_index=shot.start_frame_index,
                    end_frame_index_exclusive=shot.end_frame_index_exclusive,
                    start_pts=shot.start_pts,
                    end_pts=shot.end_pts,
                    payload_json=shot.model_dump(mode="json"),
                )
            )

    def _persist_quality(
        self, session: Session, run_id: UUID, version_id: UUID, bundle: AnalysisBundle
    ) -> None:
        if len(bundle.quality.windows) > self.settings.analysis_max_windows:
            raise MediaError(
                code="ANALYSIS_QUALITY_WINDOW_BUDGET",
                message="CoQuality produced more windows than the persistence budget",
            )
        for window in bundle.quality.windows:
            session.add(
                AnalysisQualityWindow(
                    run_id=run_id,
                    feature_version_id=version_id,
                    quality_window_id=window.quality_window_id,
                    shot_interval_id=window.shot_interval_id,
                    start_us=window.start_us,
                    end_us=window.end_us,
                    state=window.state,
                    technical_quality_score=window.technical_quality_score,
                    payload_json=window.model_dump(mode="json"),
                )
            )
        result = bundle.modules["COQUALITY"]
        result.summary.update(
            {
                "invalid_intervals": [
                    row.model_dump(mode="json") for row in bundle.quality.invalid_intervals
                ],
                "uncertainty_intervals": [
                    row.model_dump(mode="json") for row in bundle.quality.uncertainty_intervals
                ],
                "frames_processed": bundle.quality.frames_processed,
                "unknown_window_count": bundle.quality.unknown_window_count,
                "reason": bundle.quality.reason,
            }
        )
        if not result.cache_hit:
            version = session.get(AnalysisFeatureVersion, version_id)
            assert version is not None
            version.summary_json = result.summary

    def _persist_cokey(
        self,
        session: Session,
        run_id: UUID,
        version_id: UUID,
        bundle: AnalysisBundle,
        artifact_by_subject: dict[str, UUID],
    ) -> None:
        for keyframe in bundle.cokey.keyframes:
            payload = keyframe.model_dump(mode="json")
            payload["preview_artifact_id"] = (
                str(artifact_by_subject[keyframe.keyframe_id])
                if keyframe.keyframe_id in artifact_by_subject
                else None
            )
            session.add(
                AnalysisKeyframe(
                    run_id=run_id,
                    feature_version_id=version_id,
                    keyframe_id=keyframe.keyframe_id,
                    shot_interval_id=keyframe.shot_interval_id,
                    frame_index=keyframe.frame.frame_index,
                    pts=keyframe.frame.pts,
                    relative_time_us=keyframe.frame.relative_time_us,
                    rank=keyframe.rank,
                    quality_window_id=(
                        keyframe.formal_quality.quality_window_id
                        if keyframe.formal_quality
                        else None
                    ),
                    payload_json=payload,
                )
            )
        result = bundle.modules["COKEY"]
        result.summary.update(
            {
                "global_budget": bundle.cokey.global_budget,
                "uncovered_shots": [
                    row.model_dump(mode="json") for row in bundle.cokey.uncovered_shots
                ],
                "frames_processed": bundle.cokey.frames_processed,
                "peak_candidates_current_shot": bundle.cokey.peak_candidates_current_shot,
                "feature_cache_bytes_estimate": bundle.cokey.feature_cache_bytes_estimate,
                "reason": bundle.cokey.reason,
            }
        )
        if not result.cache_hit:
            version = session.get(AnalysisFeatureVersion, version_id)
            assert version is not None
            version.summary_json = result.summary

    def _persist_audio(
        self,
        session: Session,
        run_id: UUID,
        version_id: UUID,
        bundle: AnalysisBundle,
        artifact_by_subject: dict[str, UUID],
    ) -> None:
        audio = bundle.audio
        payload = audio.model_dump(mode="json", exclude={"fingerprint"})
        if audio.fingerprint is not None:
            payload["fingerprint_count"] = audio.fingerprint.fingerprint_count
            payload["fingerprint_schema_version"] = audio.fingerprint.schema_version
            payload["fingerprint_artifact_id"] = str(
                artifact_by_subject[audio.fingerprint.fingerprint_object_id]
            )
        session.add(
            AnalysisAudioRun(
                run_id=run_id,
                feature_version_id=version_id,
                state=audio.state,
                reason_code=audio.reason_code,
                audio_stream_index=(
                    audio.stream.audio_stream_index if audio.stream is not None else None
                ),
                decoded_sample_count=audio.decoded_sample_count,
                payload_json=payload,
            )
        )

    def _persist_visual(
        self,
        session: Session,
        run_id: UUID,
        version_id: UUID,
        bundle: AnalysisBundle,
        artifact_by_subject: dict[str, UUID],
    ) -> None:
        grant = bundle.context.grants["VISUAL_ANALYSIS"]
        for feature in bundle.visuals:
            payload = feature.model_dump(mode="json", exclude={"orb_points", "orb_descriptors"})
            session.add(
                AnalysisVisualFeature(
                    run_id=run_id,
                    feature_version_id=version_id,
                    authorization_grant_id=grant.id,
                    keyframe_id=feature.keyframe_id,
                    frame_index=feature.frame.frame_index,
                    state=feature.state,
                    uncertainty_json=list(feature.uncertainty),
                    orb_artifact_id=artifact_by_subject.get("cosense-orb"),
                    payload_json=payload,
                )
            )

    def _persist_semantic(
        self,
        session: Session,
        run_id: UUID,
        version_id: UUID,
        features: tuple[SemanticFeature, ...],
        bundle: AnalysisBundle,
        artifact_by_subject: dict[str, UUID],
    ) -> None:
        grant = bundle.context.grants.get("SEMANTIC_EMBEDDING")
        if not features:
            return
        if grant is None:
            raise MediaError(
                code="ANALYSIS_SEMANTIC_AUTHORIZATION_MISSING",
                message="Semantic features cannot publish without their purpose grant",
            )
        keyframe_by_window = {
            visual.quality.quality_window_id: visual.keyframe_id
            for visual in bundle.visuals
            if visual.quality is not None
        }
        for index, feature in enumerate(features):
            payload = feature.model_dump(mode="json", exclude={"embedding"})
            payload["embedding_artifact_id"] = (
                str(artifact_by_subject[f"semantic:{index}"])
                if f"semantic:{index}" in artifact_by_subject
                else None
            )
            session.add(
                AnalysisSemanticFeature(
                    run_id=run_id,
                    feature_version_id=version_id,
                    authorization_grant_id=grant.id,
                    variant=feature.variant,
                    state=feature.state,
                    reason_code=feature.reason,
                    keyframe_id=(
                        keyframe_by_window.get(feature.quality.quality_window_id)
                        if feature.quality
                        else None
                    ),
                    frame_index=(feature.frame.frame_index if feature.frame is not None else None),
                    payload_json=payload,
                )
            )

    def _persist_asr(
        self,
        session: Session,
        run_id: UUID,
        version_id: UUID,
        feature: SemanticFeature,
        segments: tuple[dict[str, object], ...],
        bundle: AnalysisBundle,
    ) -> None:
        grant = bundle.context.grants["ASR_TRANSCRIPT"]
        payload = feature.model_dump(mode="json", exclude={"segments"})
        semantic = AnalysisSemanticFeature(
            run_id=run_id,
            feature_version_id=version_id,
            authorization_grant_id=grant.id,
            variant="ASR_TRANSCRIPT",
            state=feature.state,
            reason_code=feature.reason,
            payload_json=payload,
        )
        session.add(semantic)
        session.flush()
        for segment in segments:
            session.add(
                AnalysisTranscriptSegment(
                    run_id=run_id,
                    semantic_feature_id=semantic.id,
                    authorization_grant_id=grant.id,
                    clock_run_id=str(segment["clock_run_id"]),
                    start_us=int(cast(int, segment["start_us"])),
                    end_us=int(cast(int, segment["end_us"])),
                    text=str(segment["text"]),
                    timestamp_granularity=str(segment["timestamp_granularity"]),
                )
            )

    def _artifact(
        self,
        ref: str,
        module: str,
        kind: str,
        content_type: str,
        extension: str,
        schema_version: str,
        grant_purpose: AnalysisPurpose,
        content: bytes,
        *,
        subject: str | None = None,
    ) -> ArtifactDraft:
        return ArtifactDraft(
            ref=ref,
            module=module,
            kind=kind,
            content_type=content_type,
            format_name=extension,
            schema_version=schema_version,
            grant_purpose=grant_purpose,
            staged=self.objects.stage_bytes(content, extension),
            subject=subject,
        )

    def _recipe_digest(self, submission: AnalysisInput) -> str:
        lock = PROJECT_ROOT / "infra/toolchains/ffmpeg.lock.json"
        return canonical_digest(
            {
                "schema_version": ANALYSIS_SCHEMA,
                "input": submission.model_dump(mode="json"),
                "coshot_freeze": sha256_file(COSHOT_FREEZE),
                "coquality_freeze": sha256_file(COQUALITY_FREEZE),
                "cosense_freeze": sha256_file(COSENSE_FREEZE),
                "ffmpeg_lock": sha256_file(lock),
                "runtime": RUNTIME_IDENTITY,
                "limits": {
                    "max_keyframes": self.settings.analysis_max_keyframes,
                    "max_windows": self.settings.analysis_max_windows,
                    "max_semantic_items": self.settings.analysis_max_semantic_items,
                    "max_artifact_bytes": self.settings.analysis_max_artifact_bytes,
                },
            }
        )

    @staticmethod
    def _coquality_config() -> CoQualityConfig:
        freeze = json.loads(COQUALITY_FREEZE.read_text(encoding="utf-8"))
        return CoQualityConfig.model_validate(freeze["config"])

    @staticmethod
    def _cokey_config() -> CokeyConfig:
        return CokeyConfig()

    def _cokey_cache_config(self) -> str:
        config = self._cokey_config()
        return canonical_digest(
            {
                "config": config.model_dump(mode="json"),
                "global_budget": self.settings.analysis_max_keyframes,
            }
        )

    @staticmethod
    def _visual_config() -> VisualConfig:
        freeze = json.loads(COSENSE_FREEZE.read_text(encoding="utf-8"))
        return VisualConfig.model_validate(freeze["visual"])

    def _stage(self, stage: TaskStage) -> None:
        control = operation.get()
        if control is None:
            raise RuntimeError("Analysis pipeline requires an active Worker control")
        control.set_stage(stage)

    def _checkpoint(self) -> None:
        control = operation.get()
        if control is None:
            raise RuntimeError("Analysis pipeline requires an active Worker control")
        control.checkpoint()

    def _cancelled(self) -> bool:
        self._checkpoint()
        return False

    def _check_cancel(self) -> None:
        self._checkpoint()
