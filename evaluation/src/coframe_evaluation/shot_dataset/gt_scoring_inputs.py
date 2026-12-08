"""Verified non-blind references and common source-PTS detector inputs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from coframe_evaluation.coshot_phase03124.config import load_final_engineering_identity
from coframe_evaluation.shot_dataset.frames import media_ticks_to_us
from coframe_evaluation.shot_dataset.gt_annotation import (
    MAX_REVIEW_BYTES,
    MAX_SUBMISSION_BYTES,
    PERSON_ID,
    PROTOCOL,
    _bounded_bytes,
    _frame_store,
    _regular_seal_file,
    _unique_json_keys,
    verify_arbitration_seal,
)
from coframe_evaluation.shot_dataset.models import (
    SHA256_PATTERN,
    AnnotationRecord,
    FrameIndexRecord,
    SplitManifest,
    StrictModel,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.viewer import (
    GRADUAL_TYPES,
    annotation_conflicts,
    validate_annotation_frames,
)
from shot_baselines.contracts import SHA256, Detection, FrameIdentity

NEGATIVE_TYPES = frozenset(
    {"FLASH_NEGATIVE", "MOTION_NEGATIVE", "OCCLUSION_NEGATIVE", "EXPOSURE_NEGATIVE", "CONTINUOUS"}
)
METHODS = Literal["CoShot", "B1", "B2", "B3", "B4"]


class PredictedEvent(StrictModel):
    event_id: str = Field(min_length=1)
    kind: Literal[
        "HARD_CUT",
        "FADE_IN",
        "FADE_OUT",
        "DISSOLVE",
        "WIPE",
        "OTHER_GRADUAL",
        "UNCERTAIN",
        "NO_EDIT",
    ]
    start_pts: int = Field(strict=True)
    end_pts: int | None = Field(default=None, strict=True)


class PredictionAssetIdentity(StrictModel):
    asset_id: str
    source_work_id: str
    source_sha256: SHA256
    frame_index_sha256: SHA256
    split: Literal["train", "validation"]


class AssetPredictions(PredictionAssetIdentity):
    candidates: list[PredictedEvent]
    final: list[PredictedEvent]


class PredictionRun(StrictModel):
    schema_version: Literal["coframe.phase031-gt-predictions/v1"]
    method: METHODS
    algorithm_version: str = Field(min_length=1)
    config_sha256: SHA256
    base_config_sha256: SHA256 | None = None
    algorithm_source_sha256: SHA256 | None = None
    dataset_version: str
    assets: list[AssetPredictions]


class NativeAsset(PredictionAssetIdentity):
    decisions: list[dict[str, Any]] | None = None
    candidate_detections: list[dict[str, Any]] | None = None
    final_detections: list[dict[str, Any]] | None = None


class NativeRun(StrictModel):
    schema_version: Literal["coframe.phase031-gt-native-predictions/v1"]
    method: METHODS
    algorithm_version: str = Field(min_length=1)
    config_sha256: SHA256
    base_config_sha256: SHA256 | None = None
    algorithm_source_sha256: SHA256 | None = None
    dataset_version: str
    assets: list[NativeAsset]


class OwnerReceipt(StrictModel):
    schema_version: Literal["coframe.phase031-gt-owner-verification/v1"]
    status: Literal["PASS"]
    verification_scope: Literal["TRUSTED_EXTERNAL_MANIFEST_SHA256"]
    expected_manifest_sha256: SHA256
    manifest_sha256: SHA256
    files_verified: Literal[3]
    files: dict[str, dict[str, Any]]
    owner_id: str = Field(pattern=PERSON_ID)
    owner_attestation: str = Field(min_length=1, max_length=4000)
    verified_at_utc: datetime


class AssetCompletion(StrictModel):
    asset_id: str
    source_work_id: str
    source_sha256: SHA256
    frame_index_sha256: SHA256
    final_label_count: int = Field(ge=0, strict=True)
    no_boundary_observed: bool = Field(strict=True)
    status: Literal["COMPLETE"]


class FinalCompletion(StrictModel):
    schema_version: Literal["coframe.phase031-gt-final-completion/v1"]
    status: Literal["COMPLETE"]
    asset_count: int
    assets: list[AssetCompletion]


@dataclass(frozen=True, slots=True)
class Event:
    key: str
    kind: str
    start_pts: int
    end_pts: int | None
    start_us: int
    end_us: int | None


@dataclass(frozen=True, slots=True)
class ScoringAsset:
    asset_id: str
    split: str
    source_group: str
    sample_class: str
    source_sha256: str
    frame_index_sha256: str
    time_base: TimeBase
    duration_us: int
    no_boundary: bool
    reference: list[Event]
    candidates: list[Event]
    final: list[Event]


def _expected_frame_identity(
    frame: FrameIdentity,
    expected_asset: PredictionAssetIdentity,
    frames: list[FrameIndexRecord],
) -> None:
    if (frame.asset_id, frame.source_sha256) != (
        expected_asset.asset_id,
        expected_asset.source_sha256,
    ):
        raise ValueError("Native decision refers to a different source asset")
    if not 0 <= frame.frame_index < len(frames):
        raise ValueError("Native decision frame index is outside the frozen frame index")
    row = frames[frame.frame_index]
    first = frames[0]
    if (
        frame.source_stream_index != row.stream_index
        or frame.pts != row.pts
        or frame.time_base_num != row.time_base_num
        or frame.time_base_den != row.time_base_den
        or frame.first_pts != first.pts
        or frame.source_time_us != row.presentation_time_us
        or frame.relative_time_us != row.relative_time_us
        or (frame.duration_pts is not None and frame.duration_pts != row.duration_pts)
    ):
        raise ValueError(
            "Native decision frame index, PTS, stream or time base differs from the "
            "frozen frame index"
        )


def baseline_event(
    detection: Detection,
    expected_asset: PredictionAssetIdentity,
    frames: list[FrameIndexRecord],
) -> PredictedEvent:
    """Convert an existing B1 through B4 detection without changing its boundary."""
    _expected_frame_identity(detection.start, expected_asset, frames)
    if detection.last_included is not None:
        _expected_frame_identity(detection.last_included, expected_asset, frames)
    return PredictedEvent(
        event_id=detection.detection_id,
        kind=detection.kind,
        start_pts=detection.start.pts,
        end_pts=detection.end_pts,
    )


def coshot_event(
    decision: dict[str, Any],
    expected_asset: PredictionAssetIdentity,
    frames: list[FrameIndexRecord],
) -> PredictedEvent:
    """Consume the existing v0.2.3 decision/anchor wire format."""
    selected = decision["selected"]
    kind = selected["kind"]
    end = selected.get("end_frame")
    if decision["category"] == "UNCERTAIN":
        kind, end = "UNCERTAIN", None
    elif kind != "HARD_CUT" and kind not in GRADUAL_TYPES:
        kind, end = "NO_EDIT", None
    anchor = FrameIdentity.model_validate(decision["anchor"])
    selected_start = FrameIdentity.model_validate(selected["start_frame"])
    _expected_frame_identity(anchor, expected_asset, frames)
    _expected_frame_identity(selected_start, expected_asset, frames)
    if selected_start != anchor:
        raise ValueError("CoShot selected start frame differs from its recorded anchor")
    if end is not None:
        _expected_frame_identity(FrameIdentity.model_validate(end), expected_asset, frames)
    return PredictedEvent(
        event_id=decision["decision_id"],
        kind=kind,
        start_pts=anchor.pts,
        end_pts=FrameIdentity.model_validate(end).pts if end else None,
    )


def _verify_frozen_coshot_identity(run: PredictionRun | NativeRun) -> None:
    if run.method != "CoShot":
        return
    identity = load_final_engineering_identity()
    if (
        run.algorithm_version != identity["algorithm_version"]
        or run.config_sha256 != identity["fusion_config_sha256"]
        or run.base_config_sha256 != identity["base_config_sha256"]
        or run.algorithm_source_sha256 != identity["source_sha256"]
    ):
        raise ValueError(
            "CoShot prediction is not bound to the frozen v0.2.3 algorithm, "
            "base configuration, fusion configuration and source identity"
        )


def _prediction_run(
    raw: bytes, frames_by_asset: dict[str, list[FrameIndexRecord]]
) -> PredictionRun:
    document = json.loads(raw, object_pairs_hook=_unique_json_keys)
    if not isinstance(document, dict):
        raise ValueError("Predictions must be a versioned object")
    if document.get("schema_version") != "coframe.phase031-gt-native-predictions/v1":
        run = PredictionRun.model_validate(document)
        _verify_frozen_coshot_identity(run)
        return run
    native = NativeRun.model_validate(document)
    _verify_frozen_coshot_identity(native)
    assets = []

    def baseline_events(
        detections: list[dict[str, Any]], asset: NativeAsset
    ) -> list[PredictedEvent]:
        events = []
        for row in detections:
            detection = Detection.model_validate(row)
            if (detection.algorithm_version, detection.config_sha256) != (
                native.algorithm_version,
                native.config_sha256,
            ):
                raise ValueError("Baseline decision version or config differs from its run")
            events.append(baseline_event(detection, asset, frames_by_asset[asset.asset_id]))
        return events

    for asset in native.assets:
        frames = frames_by_asset[asset.asset_id]
        if native.method == "CoShot":
            if (
                asset.decisions is None
                or asset.candidate_detections is not None
                or asset.final_detections is not None
            ):
                raise ValueError("Native CoShot runs use decision records only")
            candidates = []
            final = []
            for decision in asset.decisions:
                if (
                    decision.get("schema_version") != "coframe.coshot-fusion-decision/v1"
                    or decision.get("algorithm_version") != native.algorithm_version
                ):
                    raise ValueError("CoShot decision version differs from its run")
                selected_start = FrameIdentity.model_validate(decision["selected"]["start_frame"])
                expected_decision_id = hashlib.sha256(
                    (
                        f"{native.algorithm_version}:{native.config_sha256}:"
                        f"{selected_start.model_dump_json()}"
                    ).encode()
                ).hexdigest()
                if decision["decision_id"] != expected_decision_id:
                    raise ValueError("CoShot decision ID does not bind to the frozen configuration")
                event = coshot_event(decision, asset, frames)
                candidates.append(event)
                if decision["continuation_of"] is None:
                    final.append(event)
        else:
            if (
                asset.decisions is not None
                or asset.candidate_detections is None
                or asset.final_detections is None
            ):
                raise ValueError("Native baselines require both recorded decision stages")
            candidates = baseline_events(asset.candidate_detections, asset)
            final = baseline_events(asset.final_detections, asset)
        assets.append(
            AssetPredictions(
                asset_id=asset.asset_id,
                source_work_id=asset.source_work_id,
                source_sha256=asset.source_sha256,
                frame_index_sha256=asset.frame_index_sha256,
                split=asset.split,
                candidates=candidates,
                final=final,
            )
        )
    return PredictionRun(
        schema_version="coframe.phase031-gt-predictions/v1",
        method=native.method,
        algorithm_version=native.algorithm_version,
        config_sha256=native.config_sha256,
        base_config_sha256=native.base_config_sha256,
        algorithm_source_sha256=native.algorithm_source_sha256,
        dataset_version=native.dataset_version,
        assets=assets,
    )


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _verified_bytes(path: Path, digest: str, limit: int) -> bytes:
    if not SHA256_PATTERN.fullmatch(digest.lower()):
        raise ValueError("Expected a trusted SHA-256 digest")
    if not path.is_file() or not _regular_seal_file(path):
        raise ValueError(f"Required scoring file is missing or is not regular: {path.name}")
    raw = _bounded_bytes(path, limit)
    if _sha(raw) != digest.lower():
        raise ValueError(f"Trusted digest mismatch: {path.name}")
    return raw


def _seal_payload(
    paths: DatasetPaths, seal: Path, manifest_sha256: str, receipt_path: Path, receipt_sha256: str
) -> tuple[dict[str, Any], dict[str, bytes]]:
    if receipt_path.resolve().is_relative_to(seal.resolve()):
        raise ValueError("Scoring requires an independent owner receipt outside the seal")
    receipt = OwnerReceipt.model_validate_json(
        _verified_bytes(receipt_path, receipt_sha256, MAX_SUBMISSION_BYTES)
    )
    checked = verify_arbitration_seal(paths, seal, expected_manifest_sha256=manifest_sha256)
    manifest = json.loads(
        _verified_bytes(seal / "seal-manifest.json", manifest_sha256, MAX_SUBMISSION_BYTES),
        object_pairs_hook=_unique_json_keys,
    )
    offset = receipt.verified_at_utc.utcoffset()
    if (
        manifest["schema_version"] != "coframe.phase031-gt-reference-seal/v2"
        or manifest.get("protocol") != PROTOCOL
        or receipt.manifest_sha256 != checked["manifest_sha256"]
        or receipt.expected_manifest_sha256 != checked["manifest_sha256"]
        or receipt.files != checked["files"]
        or receipt.owner_id.casefold()
        in {"annotator_a", "annotator_b", manifest["arbitrator_id"].casefold()}
        or not receipt.owner_attestation.strip()
        or offset is None
        or offset.total_seconds()
        or receipt.verified_at_utc < datetime.fromisoformat(manifest["sealed_at_utc"])
    ):
        raise ValueError("Owner receipt does not independently verify this v2 seal")
    payload = {
        name: _verified_bytes(seal / name, entry["sha256"], MAX_REVIEW_BYTES)
        for name, entry in receipt.files.items()
    }
    adjudication = json.loads(payload["arbitration.json"], object_pairs_hook=_unique_json_keys)
    if (
        adjudication.get("schema_version") != "coframe.phase031-gt-arbitration-closure/v2"
        or adjudication.get("unresolved_item_ids") != []
        or adjudication.get("arbitrator_id") != manifest["arbitrator_id"]
    ):
        raise ValueError("Scoring requires closed independent arbitration")
    return manifest, payload


def _event(
    key: str,
    kind: str,
    start: int,
    end: int | None,
    frame_pts: set[int],
    origin: int,
    eof: int,
    time_base: TimeBase,
    *,
    explicit_interval: bool = False,
) -> Event:
    if start not in frame_pts:
        raise ValueError("Event start PTS does not match the frozen source frame index")
    if explicit_interval or kind in GRADUAL_TYPES:
        if end is None or start >= end or (end != eof and end not in frame_pts):
            raise ValueError("Invalid exclusive event end PTS")
    elif end is not None:
        raise ValueError("A point event cannot carry an interval end")
    start_us = media_ticks_to_us(start - origin, time_base)
    end_us = media_ticks_to_us(end - origin, time_base) if end is not None else None
    if end_us is not None and end_us <= start_us:
        raise ValueError("Event interval is empty in protocol microseconds")
    return Event(key, kind, start, end, start_us, end_us)


def _asset_events(
    rows: list[AnnotationRecord],
    predicted: AssetPredictions,
    frames: list[FrameIndexRecord],
) -> tuple[TimeBase, int, list[Event], list[Event], list[Event]]:
    origin, last = frames[0].pts, frames[-1]
    if last.duration_pts is None or last.duration_pts <= 0:
        raise ValueError("Exact EOF requires the final indexed source frame duration")
    eof = last.pts + last.duration_pts
    time_base = TimeBase(num=last.time_base_num, den=last.time_base_den)
    frame_pts = {frame.pts for frame in frames}
    reference = []
    for row in rows:
        validate_annotation_frames(row, frames)
        kind = row.boundary_type
        if kind == "HARD_CUT" and row.boundary_pts is not None:
            reference.append(
                _event(
                    row.annotation_id,
                    kind,
                    row.boundary_pts,
                    None,
                    frame_pts,
                    origin,
                    eof,
                    time_base,
                )
            )
        elif kind is not None and row.start_pts is not None:
            reference.append(
                _event(
                    row.annotation_id,
                    kind,
                    row.start_pts,
                    row.end_pts,
                    frame_pts,
                    origin,
                    eof,
                    time_base,
                    explicit_interval=True,
                )
            )

    for window in reference:
        if window.kind not in NEGATIVE_TYPES or window.end_us is None:
            continue
        for edit in reference:
            if edit.kind == "HARD_CUT" and window.start_us <= edit.start_us < window.end_us:
                raise ValueError("Difficult-negative window contains a true hard cut")
            if (
                edit.kind in GRADUAL_TYPES
                and edit.end_us is not None
                and max(window.start_us, edit.start_us) < min(window.end_us, edit.end_us)
            ):
                raise ValueError("Difficult-negative window overlaps a true gradual boundary")

    def prediction_events(items: list[PredictedEvent]) -> list[Event]:
        if len({event.event_id for event in items}) != len(items):
            raise ValueError("Prediction IDs must be unique within an asset and decision stage")
        return [
            _event(
                item.event_id,
                item.kind,
                item.start_pts,
                item.end_pts,
                frame_pts,
                origin,
                eof,
                time_base,
            )
            for item in items
        ]

    return (
        time_base,
        media_ticks_to_us(eof - origin, time_base),
        reference,
        prediction_events(predicted.candidates),
        prediction_events(predicted.final),
    )


def load_scoring_inputs(
    paths: DatasetPaths,
    *,
    seal: Path,
    manifest_sha256: str,
    receipt: Path,
    receipt_sha256: str,
    packet_a: Path,
    predictions: Path,
) -> tuple[PredictionRun, str, list[ScoringAsset]]:
    manifest, payload = _seal_payload(paths, seal, manifest_sha256, receipt, receipt_sha256)
    packet = PilotWorkpacket.model_validate_json(
        _verified_bytes(
            packet_a, manifest["input_bindings"]["packet_a_sha256"], MAX_SUBMISSION_BYTES
        ).decode("utf-8-sig")
    )
    if packet.annotator_id != "ANNOTATOR_A":
        raise ValueError("Scoring requires the original ANNOTATOR_A packet")
    allowed = packet.verify_assignment(paths)
    split_raw = _verified_bytes(
        paths.splits / "split_manifest.json",
        packet.frozen_sha256["split_manifest"],
        MAX_SUBMISSION_BYTES,
    )
    split = SplitManifest.model_validate_json(split_raw.decode("utf-8-sig"))
    split_assets = {asset.asset_id: asset for asset in split.assets if asset.asset_id in allowed}
    train_groups = {asset.source_group for asset in split_assets.values() if asset.split == "train"}
    validation_groups = {
        asset.source_group for asset in split_assets.values() if asset.split == "validation"
    }
    if train_groups & validation_groups:
        raise ValueError("Source groups must be isolated across train and validation")
    store = _frame_store(paths, packet)
    frames_by_asset = {item.asset_id: store.frame_records(item.asset_id) for item in packet.assets}
    raw = _bounded_bytes(predictions, MAX_REVIEW_BYTES)
    run = _prediction_run(raw, frames_by_asset)
    predicted = {item.asset_id: item for item in run.assets}
    completion = FinalCompletion.model_validate_json(payload["final-completion.json"])
    declared = {item.asset_id: item for item in completion.assets}
    if (
        split.dataset_version != run.dataset_version
        or set(predicted) != allowed
        or len(run.assets) != len(allowed)
        or set(declared) != allowed
        or len(completion.assets) != len(allowed)
        or completion.asset_count != len(allowed)
        or manifest["workpacket_asset_count"] != len(allowed)
    ):
        raise ValueError("Non-blind prediction, completion or dataset scope differs from the seal")
    rows: dict[str, list[AnnotationRecord]] = {asset_id: [] for asset_id in allowed}
    for line in payload["final-labels.jsonl"].splitlines():
        row = AnnotationRecord.model_validate_json(line)
        if (
            row.asset_id not in allowed
            or row.annotator_id != manifest["arbitrator_id"]
            or row.annotation_role != "ARBITRATION"
            or row.annotation_status != "COMPLETE"
            or row.annotator_certainty not in {"CERTAIN", "PROBABLE"}
            or row.boundary_type not in {"HARD_CUT", *GRADUAL_TYPES, *NEGATIVE_TYPES}
            or row.annotation_version != packet.annotation_version
            or row.frame_identity_version != packet.frame_identity_version
        ):
            raise ValueError("Final label is not a resolved record from this seal")
        rows[row.asset_id].append(row)
    all_rows = [row for asset_rows in rows.values() for row in asset_rows]
    if len(all_rows) != manifest["final_label_count"] or annotation_conflicts(all_rows):
        raise ValueError("Final labels have a count mismatch or a conflict")
    assets = []
    for item in packet.assets:
        asset_id = item.asset_id
        declaration, prediction, assignment = (
            declared[asset_id],
            predicted[asset_id],
            split_assets[asset_id],
        )
        identity = (item.source_work_id, item.source_sha256, item.index_sha256)
        if (
            prediction.split != item.split
            or prediction.split != assignment.split
            or identity
            != (prediction.source_work_id, prediction.source_sha256, prediction.frame_index_sha256)
            or identity
            != (
                declaration.source_work_id,
                declaration.source_sha256,
                declaration.frame_index_sha256,
            )
            or any(
                (row.source_work_id, row.time_base_num, row.time_base_den)
                != (item.source_work_id, item.time_base_num, item.time_base_den)
                for row in rows[asset_id]
            )
        ):
            raise ValueError(f"Sealed label or prediction source identity differs for {asset_id}")
        time_base, duration, reference, candidates, final = _asset_events(
            rows[asset_id], prediction, frames_by_asset[asset_id]
        )
        if declaration.final_label_count != len(
            rows[asset_id]
        ) or declaration.no_boundary_observed != (
            not any(event.kind not in NEGATIVE_TYPES for event in reference)
        ):
            raise ValueError(f"Sealed asset completion disagrees with final labels for {asset_id}")
        assets.append(
            ScoringAsset(
                asset_id,
                assignment.split,
                assignment.source_group,
                assignment.sample_class,
                prediction.source_sha256,
                prediction.frame_index_sha256,
                time_base,
                duration,
                declaration.no_boundary_observed,
                reference,
                candidates,
                final,
            )
        )
    return run, _sha(raw), assets
