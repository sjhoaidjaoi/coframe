"""Authorized EventGraph Worker pipeline over CoAlign and FeatureBundle v2."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Engine, select
from uuid6 import uuid7

from coalign.contracts import AlignmentResult, TimeTransform
from coframe_backend.analysis.grants import AnalysisAccessService
from coframe_backend.analysis.repository import AnalysisRepository
from coframe_backend.config import Settings
from coframe_backend.db.base import utc_now_naive
from coframe_backend.db.models import (
    AlignmentInput,
    EventGraphAssessment,
    EventGraphEdge,
    EventGraphEdgeEvidence,
    EventGraphEvent,
    EventGraphInput,
    EventGraphInputDependency,
    EventGraphNode,
    EventGraphRun,
)
from coframe_backend.db.session import create_session_factory
from coframe_backend.eventgraph.service import (
    EVENTGRAPH_SCHEMA,
    EVENTGRAPH_VERSION,
    EventGraphService,
)
from coframe_backend.media.control import operation
from coframe_backend.media.errors import MediaError
from coframe_backend.media.task_queue import Lease
from coframe_contracts.analysis import FeatureBundleV2, FeatureModuleIdentity
from coframe_contracts.eventgraph import EventGraphInput as EventGraphInputContract
from coframe_contracts.task import TaskStage
from eventgraph import (
    EventEvidenceWindow,
    EventGraph,
    EventGraphResult,
    EventGraphResultV2,
    EventShot,
    EventSignal,
    EventUserConstraint,
)

TOKEN = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)


class EventGraphPipeline:
    def __init__(self, settings: Settings, engine: Engine) -> None:
        self.settings = settings
        self.engine = engine
        self.sessions = create_session_factory(
            engine.execution_options(isolation_level="READ COMMITTED")
        )
        self.access = AnalysisAccessService(settings)
        self.service = EventGraphService(settings, engine)

    def run(self, lease: Lease) -> UUID:
        input_value = lease.submission.input
        if not isinstance(input_value, EventGraphInputContract):
            raise ValueError("EventGraphPipeline requires EVENT_GRAPH input")
        with self.sessions() as session:
            control = operation.get()
            if control is None:
                raise RuntimeError("EventGraph publication requires Worker control")
            control.checkpoint()
            control.set_stage(TaskStage.EVENT_GRAPH)
            scope_id = self.service._scope_id(session)
            alignment = self.service._alignment(
                session,
                input_value.alignment_run_id,
                scope_id,
            )
            alignment_payload = {
                key: value
                for key, value in alignment.result_json.items()
                if key != "dependency_identity"
            }
            alignment_result = AlignmentResult.model_validate_json(
                json.dumps(alignment_payload)
            )
            alignment_result_digest = self.service.digest(alignment_payload)
            alignment_inputs = list(
                session.scalars(
                    select(AlignmentInput)
                    .where(AlignmentInput.run_id == alignment.id)
                    .order_by(AlignmentInput.asset_id)
                )
            )
            repository = AnalysisRepository(session, scope_id, self.access)
            bundles: list[FeatureBundleV2] = []
            bundle_digests: list[bytes] = []
            for alignment_input in alignment_inputs:
                bundle = repository.feature_bundle(alignment_input.analysis_run_id)
                if bundle.run.asset_id != alignment_input.asset_id:
                    raise MediaError(
                        code="EVENTGRAPH_SOURCE_IDENTITY_MISMATCH",
                        message="EventGraph analysis run and asset identity differ",
                    )
                bundles.append(bundle)
                bundle_digests.append(
                    self.service.digest(bundle.model_dump(mode="json"))
                )
            shots = [
                shot
                for bundle in bundles
                for shot in self._shots(bundle, alignment_result)
            ]
            constraints = [
                EventUserConstraint(
                    source_shot_id=row.source_shot_id,
                    target_shot_id=row.target_shot_id,
                    relation=row.relation,
                    source_ref=row.source_ref,
                )
                for row in input_value.constraints
            ]
            prior: EventGraphResultV2 | EventGraphResult | None = None
            prior_digest: bytes | None = None
            if input_value.prior_graph_run_id is not None:
                prior_run = session.scalar(
                    select(EventGraphRun).where(
                        EventGraphRun.id == input_value.prior_graph_run_id,
                        EventGraphRun.scope_id == scope_id,
                        EventGraphRun.status != "WITHDRAWN",
                    )
                )
                if prior_run is None:
                    raise MediaError(
                        code="EVENTGRAPH_PRIOR_VERSION_UNAVAILABLE",
                        message="Prior EventGraph version is unavailable",
                        status_code=404,
                    )
                prior_payload = {
                    key: value
                    for key, value in prior_run.result_json.items()
                    if key != "dependency_identity"
                }
                prior = EventGraphResult.model_validate_json(
                    json.dumps(prior_payload)
                )
                prior_digest = prior_run.input_digest
            input_digest = self.service.digest(
                {
                    "schema": EVENTGRAPH_SCHEMA,
                    "alignment": alignment.input_digest.hex(),
                    "bundles": [digest.hex() for digest in bundle_digests],
                    "constraints": [
                        row.model_dump(mode="json") for row in input_value.constraints
                    ],
                    "prior": prior_digest.hex() if prior_digest else None,
                    "config": self.service.config.sha256,
                    "alignment_result_digest": alignment_result_digest.hex(),
                }
            )
            session.rollback()
            graph_builder = EventGraph(self.service.config)
            if prior is None:
                result = graph_builder.build(shots, constraints=constraints)
            elif isinstance(prior, EventGraphResultV2):
                # The pure algorithm currently uses a safe full rebuild. Pass
                # every identity so no caller can interpret an empty changed
                # set as permission to retain stale events.
                changed = tuple(shot.shot_id for shot in shots)
                result = graph_builder.incremental_update(
                    prior,
                    shots,
                    changed_shot_ids=changed,
                    constraints=constraints,
                )
            else:
                result = graph_builder.build(
                    shots,
                    constraints=constraints,
                )
            control.set_stage(TaskStage.EVENT_GRAPH_PUBLICATION)
            control.fence(session, publishing=True)
            locked_alignment = self.service._alignment(
                session,
                input_value.alignment_run_id,
                scope_id,
            )
            locked_alignment_payload = {
                key: value
                for key, value in locked_alignment.result_json.items()
                if key != "dependency_identity"
            }
            if (
                locked_alignment.id != alignment.id
                or locked_alignment.input_digest != alignment.input_digest
                or self.service.digest(locked_alignment_payload)
                != alignment_result_digest
            ):
                raise MediaError(
                    code="EVENTGRAPH_ALIGNMENT_CHANGED_DURING_COMPUTE",
                    message="EventGraph alignment dependency changed before publication",
                    status_code=409,
                )
            if input_value.prior_graph_run_id is not None:
                from coframe_backend.eventgraph.repository import (
                    EventGraphRepository,
                )

                EventGraphRepository(
                    session,
                    scope_id,
                    self.access,
                )._run(input_value.prior_graph_run_id)
            publication_repository = AnalysisRepository(session, scope_id, self.access)
            revalidated: list[FeatureBundleV2] = []
            for alignment_input, original_digest in zip(
                alignment_inputs, bundle_digests, strict=True
            ):
                current = publication_repository.feature_bundle(
                    alignment_input.analysis_run_id
                )
                if (
                    current.run.asset_id != alignment_input.asset_id
                    or self.service.digest(current.model_dump(mode="json"))
                    != original_digest
                ):
                    raise MediaError(
                        code="EVENTGRAPH_INPUT_CHANGED_DURING_COMPUTE",
                        message="EventGraph feature input changed before publication",
                    )
                revalidated.append(current)
            bundles = revalidated
            run_id = uuid7()
            now = utc_now_naive()
            consumed = {
                bundle.run.asset_id: self._consumed_modules(bundle)
                for bundle in bundles
            }
            authorization_snapshot = list(
                {
                    (
                        str(bundle.run.asset_id),
                        str(grant["grant_id"]),
                        str(grant["purpose"]),
                    ): {"asset_id": str(bundle.run.asset_id), **grant}
                    for bundle in bundles
                    for module in consumed[bundle.run.asset_id]
                    for grant in module.authorization_snapshot
                }.values()
            )
            result_json = result.model_dump(mode="json")
            result_json["dependency_identity"] = {
                "eventgraph": {
                    "algorithm_version": EVENTGRAPH_VERSION,
                    "config_sha256": self.service.config.sha256,
                },
                "alignment_run_id": str(alignment.id),
                "alignment_algorithm_version": alignment.algorithm_version,
                "alignment_input_digest": alignment.input_digest.hex(),
                "feature_bundles": [
                    {
                        "asset_id": str(bundle.run.asset_id),
                        "analysis_run_id": str(bundle.run.run_id),
                        "feature_bundle_digest": digest.hex(),
                        "source_sha256": bundle.run.source_sha256,
                        "feature_version_ids": sorted(
                            str(row.feature_version_id)
                            for row in consumed[bundle.run.asset_id]
                        ),
                    }
                    for bundle, digest in zip(bundles, bundle_digests, strict=True)
                ],
            }
            run = EventGraphRun(
                id=run_id,
                scope_id=scope_id,
                task_id=lease.task_id,
                alignment_run_id=alignment.id,
                prior_graph_run_id=input_value.prior_graph_run_id,
                schema_version=EVENTGRAPH_SCHEMA,
                algorithm_version=EVENTGRAPH_VERSION,
                config_sha256=bytes.fromhex(result.config_sha256),
                input_digest=input_digest,
                status=result.status,
                result_json=result_json,
                authorization_snapshot=authorization_snapshot,
                created_at=now,
                completed_at=now,
            )
            session.add(run)
            session.flush()
            self._persist_projection(session, run_id, result)
            for bundle, digest in zip(bundles, bundle_digests, strict=True):
                modules = consumed[bundle.run.asset_id]
                session.add(
                    EventGraphInput(
                        run_id=run_id,
                        asset_id=bundle.run.asset_id,
                        analysis_run_id=bundle.run.run_id,
                        feature_bundle_digest=digest,
                        authorization_snapshot=[
                            grant
                            for module in modules
                            for grant in module.authorization_snapshot
                        ],
                        feature_version_ids=[
                            str(module.feature_version_id) for module in modules
                        ],
                    )
                )
                for module in modules:
                    for grant in module.authorization_snapshot:
                        session.add(
                            EventGraphInputDependency(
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
                "COKEY",
                "COQUALITY",
                "COAUDIO",
                "COSENSE_VISUAL",
                "COSENSE_SEMANTIC",
                "COSENSE_ASR",
            }
            and row.publication_state == "PUBLISHED"
        ]

    def _shots(
        self,
        bundle: FeatureBundleV2,
        alignment: AlignmentResult,
    ) -> list[EventShot]:
        asset_id = str(bundle.run.asset_id)
        transform = next(
            (
                row
                for component in alignment.components
                for row in component.transforms
                if row.asset_id == asset_id
            ),
            None,
        )
        visuals = {
            self._as_int(row.get("frame_index"), -1): row
            for row in bundle.visual_features
        }
        embeddings = {
            self._as_int(row.get("frame_index"), -1): tuple(
                self._as_float(value)
                for value in cast(list[object], row.get("embedding", []))
            )
            for row in bundle.semantic_features
            if row.get("variant") == "IMAGE_EMBEDDING" and row.get("embedding")
        }
        scenes = self._scene_labels(bundle.semantic_features)
        audio_entries = [
            (
                self._as_int(entry.get("anchor_time_us")),
                str(entry.get("hash_value")),
                str(fingerprint.get("fingerprint_sha256") or "audio-fingerprint"),
            )
            for fingerprint in bundle.audio_fingerprints
            for entry in cast(
                list[dict[str, object]], fingerprint.get("entries", [])
            )
            if entry.get("hash_value")
        ]
        keyframes_by_shot: dict[str, list[dict[str, object]]] = {}
        for row in bundle.keyframes:
            keyframes_by_shot.setdefault(str(row["shot_interval_id"]), []).append(row)
        quality_by_shot: dict[str, list[dict[str, object]]] = {}
        for row in bundle.quality_windows:
            quality_by_shot.setdefault(str(row["shot_interval_id"]), []).append(row)
        result: list[EventShot] = []
        for shot in bundle.shots:
            interval_id = str(shot["interval_id"])
            start_us = self._as_int(shot["start_us"])
            end_us = self._as_int(shot["end_us"])
            keyframes = keyframes_by_shot.get(interval_id, [])
            quality = quality_by_shot.get(interval_id, [])
            local_audio = self._audio_tokens(audio_entries, start_us, end_us)
            speech = self._speech_tokens(bundle.transcripts, start_us, end_us)
            shot_scenes = tuple(
                sorted(
                    {
                        label
                        for keyframe in keyframes
                        for label in scenes.get(str(keyframe["keyframe_id"]), ())
                    }
                )
            )
            quality_scores = [
                self._as_float(row["technical_quality_score"])
                for row in quality
                if row.get("technical_quality_score") is not None
            ]
            quality_risks = sorted(
                {
                    str(flag)
                    for row in quality
                    for flag in cast(
                        list[object],
                        cast(dict[str, object], row.get("payload", {})).get(
                            "uncertainty_flags", []
                        ),
                    )
                }
            )
            evidence_windows: list[EventEvidenceWindow] = []
            ordered_keyframes = sorted(
                keyframes,
                key=lambda row: self._as_int(row["relative_time_us"]),
            )
            for index, keyframe in enumerate(ordered_keyframes):
                keyframe_us = self._as_int(keyframe["relative_time_us"])
                previous_us = (
                    self._as_int(
                        ordered_keyframes[index - 1]["relative_time_us"]
                    )
                    if index
                    else start_us
                )
                next_us = (
                    self._as_int(
                        ordered_keyframes[index + 1]["relative_time_us"]
                    )
                    if index + 1 < len(ordered_keyframes)
                    else end_us
                )
                window_start = max(start_us, (previous_us + keyframe_us) // 2)
                window_end = min(end_us, (keyframe_us + next_us + 1) // 2)
                if window_end <= window_start:
                    continue
                window_speech = self._speech_tokens(
                    bundle.transcripts, window_start, window_end
                )
                window_audio = self._audio_tokens(
                    audio_entries, window_start, window_end
                )
                window_risks = {
                    str(flag)
                    for row in quality
                    if self._overlaps(
                        row,
                        window_start,
                        window_end,
                    )
                    for flag in cast(
                        list[object],
                        cast(dict[str, object], row.get("payload", {})).get(
                            "uncertainty_flags", []
                        ),
                    )
                }
                evidence_windows.append(
                    EventEvidenceWindow(
                        start_us=window_start,
                        end_us=window_end,
                        source_ref=f"keyframe:{keyframe['keyframe_id']}",
                        evidence_kind="VISUAL",
                        audio_tokens=window_audio,
                        speech_tokens=window_speech,
                        scene_labels=scenes.get(
                            str(keyframe["keyframe_id"]), ()
                        ),
                        keyframe_ids=(str(keyframe["keyframe_id"]),),
                        quality_score=(
                            self._as_float(
                                next(
                                    (
                                        row["technical_quality_score"]
                                        for row in quality
                                        if self._overlaps(
                                            row, window_start, window_end
                                        )
                                        and row.get(
                                            "technical_quality_score"
                                        )
                                        is not None
                                    ),
                                    None,
                                ),
                                0.0,
                            )
                            if any(
                                self._overlaps(row, window_start, window_end)
                                for row in quality
                            )
                            else None
                        ),
                        quality_risks=tuple(sorted(window_risks)),
                        independent_group=f"{asset_id}:visual",
                        producer_identity=self._producer_identity(
                            bundle, "COSENSE_VISUAL"
                        ),
                    )
                )
            for index, transcript in enumerate(bundle.transcripts):
                transcript_start = self._as_int(transcript["start_us"])
                transcript_end = self._as_int(transcript["end_us"])
                if (
                    transcript_end <= start_us
                    or transcript_start >= end_us
                ):
                    continue
                evidence_windows.append(
                    EventEvidenceWindow(
                        start_us=max(start_us, transcript_start),
                        end_us=min(end_us, transcript_end),
                        source_ref=f"transcript:{asset_id}:{index}",
                        evidence_kind="SPEECH",
                        speech_tokens=self._speech_tokens(
                            [transcript],
                            transcript_start,
                            transcript_end,
                        ),
                        producer_identity=self._producer_identity(
                            bundle, "COSENSE_ASR"
                        ),
                    )
                )
            for index, quality_row in enumerate(quality):
                quality_start = max(
                    start_us,
                    self._as_int(quality_row["start_us"]),
                )
                quality_end = min(
                    end_us,
                    self._as_int(quality_row["end_us"]),
                )
                if quality_end <= quality_start:
                    continue
                evidence_windows.append(
                    EventEvidenceWindow(
                        start_us=quality_start,
                        end_us=quality_end,
                        source_ref=f"quality:{asset_id}:{index}",
                        evidence_kind="QUALITY",
                        quality_score=(
                            self._as_float(
                                quality_row["technical_quality_score"]
                            )
                            if quality_row.get(
                                "technical_quality_score"
                            )
                            is not None
                            else None
                        ),
                        quality_risks=tuple(
                            sorted(
                                str(flag)
                                for flag in cast(
                                    list[object],
                                    cast(
                                        dict[str, object],
                                        quality_row.get("payload", {}),
                                    ).get("uncertainty_flags", []),
                                )
                            )
                        ),
                        producer_identity=self._producer_identity(
                            bundle, "COQUALITY"
                        ),
                    )
                )
            mapped_start, mapped_end = self._map_interval(
                transform,
                start_us,
                end_us,
            )
            signals: list[EventSignal] = []
            previous_embedding: tuple[float, ...] = ()
            for keyframe in ordered_keyframes:
                frame_index = self._as_int(keyframe["frame_index"])
                time_us = self._as_int(keyframe["relative_time_us"])
                embedding = embeddings.get(frame_index, ())
                visual_change = self._distance(previous_embedding, embedding)
                previous_embedding = embedding or previous_embedding
                local_slice_speech = self._speech_tokens(
                    bundle.transcripts, time_us, min(end_us, time_us + 500_000)
                )
                local_slice_audio = self._audio_tokens(
                    audio_entries, time_us, min(end_us, time_us + 500_000)
                )
                signals.append(
                    EventSignal(
                        time_us=time_us,
                        visual_change=visual_change,
                        audio_change=min(
                            1.0,
                            (len(local_slice_speech) + len(local_slice_audio))
                            / 32,
                        ),
                        semantic_change=0.0,
                        # edge_mean is static edge strength, not motion.
                        motion=0.0,
                        visual_embedding=embedding,
                        keyframe_id=str(keyframe["keyframe_id"]),
                        frame_index=frame_index,
                        scene_labels=scenes.get(
                            str(keyframe["keyframe_id"]), ()
                        ),
                        quality_score=(
                            self._as_float(
                                quality[0]["technical_quality_score"]
                            )
                            if len(quality) == 1
                            and quality[0].get(
                                "technical_quality_score"
                            )
                            is not None
                            else None
                        ),
                        visual_model_id=self._producer_identity(
                            bundle, "COSENSE_VISUAL"
                        ),
                    )
                )
            primary_embedding = next(
                (signal.visual_embedding for signal in signals if signal.visual_embedding),
                (),
            )
            visual_hash = next(
                (
                    str(visuals[self._as_int(row["frame_index"])].get("phash"))
                    for row in keyframes
                    if self._as_int(row["frame_index"]) in visuals
                    and visuals[self._as_int(row["frame_index"])].get("phash")
                ),
                None,
            )
            result.append(
                EventShot(
                    shot_id=f"{asset_id}:{interval_id}",
                    interval_id=interval_id,
                    asset_id=asset_id,
                    viewpoint_id=asset_id,
                    device_id=None,
                    source_sha256=bundle.run.source_sha256,
                    start_us=start_us,
                    end_us=end_us,
                    mapped_start_us=mapped_start,
                    mapped_end_us=mapped_end,
                    alignment_component_id=(
                        transform.component_id if transform is not None else None
                    ),
                    alignment_status=cast(
                        Any,
                        (
                            transform.status
                            if transform is not None
                            and mapped_start is not None
                            and mapped_end is not None
                            else "UNKNOWN"
                        ),
                    ),
                    quality_score=(
                        sum(quality_scores) / len(quality_scores)
                        if quality_scores
                        else None
                    ),
                    quality_risks=tuple(quality_risks),
                    visual_embedding=primary_embedding,
                    visual_hash=visual_hash,
                    scene_labels=shot_scenes,
                    activity_labels=(),
                    audio_tokens=local_audio,
                    speech_tokens=speech,
                    keyframe_ids=tuple(str(row["keyframe_id"]) for row in keyframes),
                    signals=tuple(signals),
                    evidence_windows=tuple(evidence_windows),
                    alignment_support_start_us=(
                        transform.valid_source_start_us
                        if transform is not None
                        else None
                    ),
                    alignment_support_end_us=(
                        transform.valid_source_end_us
                        if transform is not None
                        else None
                    ),
                    alignment_uncertainty_us=(
                        transform.uncertainty_us
                        if transform is not None
                        else None
                    ),
                    first_verified_frame_index=(
                        min(
                            self._as_int(row["frame_index"])
                            for row in keyframes
                        )
                        if keyframes
                        else None
                    ),
                    last_verified_frame_index=(
                        max(
                            self._as_int(row["frame_index"])
                            for row in keyframes
                        )
                        if keyframes
                        else None
                    ),
                    feature_identity=tuple(
                        sorted(
                            f"{row.module}:{row.feature_version_id}:"
                            f"{row.algorithm_version}:{row.schema_version}"
                            for row in bundle.module_identities
                            if row.publication_state == "PUBLISHED"
                        )
                    ),
                    authorization_identity=tuple(
                        sorted(
                            f"{grant.get('grant_id')}:{grant.get('purpose')}:"
                            f"{grant.get('version')}"
                            for row in bundle.module_identities
                            for grant in row.authorization_snapshot
                        )
                    ),
                )
            )
        return result

    @staticmethod
    def _map_interval(
        transform: TimeTransform | None,
        start_us: int,
        end_us: int,
    ) -> tuple[int | None, int | None]:
        if (
            transform is None
            or transform.status != "EXACT_SYNC"
            or start_us < transform.valid_source_start_us
            or end_us > transform.valid_source_end_us
        ):
            return None, None
        mapped_start = transform.map_us(start_us)
        mapped_end = transform.map_us(end_us)
        if mapped_end <= mapped_start:
            mapped_end = mapped_start + 1
        return mapped_start, mapped_end

    @classmethod
    def _audio_tokens(
        cls,
        entries: list[tuple[int, str, str]],
        start_us: int,
        end_us: int,
    ) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    token
                    for anchor_us, token, _producer in entries
                    if start_us <= anchor_us < end_us
                }
            )[:128]
        )

    @classmethod
    def _overlaps(
        cls,
        row: dict[str, object],
        start_us: int,
        end_us: int,
    ) -> bool:
        return not (
            cls._as_int(row.get("end_us")) <= start_us
            or cls._as_int(row.get("start_us")) >= end_us
        )

    @staticmethod
    def _producer_identity(
        bundle: FeatureBundleV2,
        module: str,
    ) -> str:
        row = next(
            (
                item
                for item in bundle.module_identities
                if item.module == module
                and item.publication_state == "PUBLISHED"
            ),
            None,
        )
        return (
            f"{module}:{row.feature_version_id}:{row.algorithm_version}:"
            f"{row.schema_version}"
            if row is not None
            else f"{module}:UNAVAILABLE"
        )

    @staticmethod
    def _distance(left: Iterable[float], right: Iterable[float]) -> float:
        left_rows, right_rows = tuple(left), tuple(right)
        if not left_rows or not right_rows or len(left_rows) != len(right_rows):
            return 0.0
        similarity = sum(a * b for a, b in zip(left_rows, right_rows, strict=True))
        return max(0.0, min(1.0, 1.0 - similarity))

    @staticmethod
    def _as_int(value: object, default: int = 0) -> int:
        if isinstance(value, (int, str)):
            return int(value)
        return default

    @staticmethod
    def _as_float(value: object, default: float = 0.0) -> float:
        if isinstance(value, (int, float, str)):
            return float(value)
        return default

    @staticmethod
    def _scene_labels(
        rows: list[dict[str, object]],
    ) -> dict[str, tuple[str, ...]]:
        result: dict[str, tuple[str, ...]] = {}
        for row in rows:
            if row.get("variant") != "SCENE_LABELS":
                continue
            labels = cast(list[object], row.get("labels", []))
            names = tuple(
                str(item.get("name"))
                for item in labels
                if isinstance(item, dict) and item.get("name")
            )
            if names and row.get("keyframe_id") is not None:
                result[str(row["keyframe_id"])] = names
        return result

    @classmethod
    def _speech_tokens(
        cls,
        transcripts: list[dict[str, object]],
        start_us: int,
        end_us: int,
    ) -> tuple[str, ...]:
        tokens: set[str] = set()
        for row in transcripts:
            if (
                cls._as_int(row["end_us"]) <= start_us
                or cls._as_int(row["start_us"]) >= end_us
            ):
                continue
            for match in TOKEN.finditer(str(row["text"])):
                token = match.group(0).casefold()
                if len(token) >= 2:
                    tokens.add(hashlib.sha256(token.encode()).hexdigest()[:16])
        return tuple(sorted(tokens))

    @staticmethod
    def _persist_projection(
        session: object,
        run_id: UUID,
        result: EventGraphResultV2,
    ) -> None:
        from sqlalchemy.orm import Session

        assert isinstance(session, Session)
        for event in result.events:
            session.add(
                EventGraphEvent(
                    run_id=run_id,
                    event_id=event.event_id,
                    title=event.title,
                    time_status=event.time_status,
                    core_start_ref_us=event.core_start_ref_us,
                    core_end_ref_us=event.core_end_ref_us,
                    creative_score=event.importance.creative_score,
                    user_confirmed=event.user_confirmed,
                    payload_json=event.model_dump(mode="json"),
                )
            )
        for node in result.nodes:
            session.add(
                EventGraphNode(
                    run_id=run_id,
                    node_id=node.node_id,
                    node_type=node.node_type,
                    target_id=node.target_id,
                    event_id=node.event_id,
                    label=node.label,
                    payload_json=node.model_dump(mode="json"),
                )
            )
        for edge in result.edges:
            session.add(
                EventGraphEdge(
                    run_id=run_id,
                    edge_id=edge.edge_id,
                    source_node_id=edge.source_node_id,
                    target_node_id=edge.target_node_id,
                    relation=edge.relation,
                    score_raw=edge.score_raw,
                    user_confirmed=edge.user_confirmed,
                    payload_json=edge.model_dump(mode="json"),
                )
            )
            for evidence in edge.evidence:
                session.add(
                    EventGraphEdgeEvidence(
                        run_id=run_id,
                        edge_id=edge.edge_id,
                        evidence_id=evidence.evidence_id,
                        kind=evidence.kind,
                        score_raw=evidence.score_raw,
                        weight=evidence.weight,
                        source_ref=evidence.source_ref,
                        reason=evidence.reason,
                    )
                )
        for assessment in result.assessments:
            assessment_id = hashlib.sha256(
                f"{assessment.source_candidate_id}:{assessment.target_candidate_id}".encode()
            ).hexdigest()
            session.add(
                EventGraphAssessment(
                    run_id=run_id,
                    assessment_id=assessment_id,
                    source_candidate_id=assessment.source_candidate_id,
                    target_candidate_id=assessment.target_candidate_id,
                    status=assessment.status,
                    score_raw=assessment.score_raw,
                    support_groups=assessment.support_groups,
                    payload_json=assessment.model_dump(mode="json"),
                )
            )
