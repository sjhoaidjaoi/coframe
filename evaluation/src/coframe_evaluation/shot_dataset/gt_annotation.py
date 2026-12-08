"""Prepare and validate independent two-annotator natural-video Ground Truth."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import threading
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pydantic import Field

from coframe_evaluation.shot_dataset.frames import (
    FrameAsset,
    FrameIndexStore,
    format_media_time_us,
    media_ticks_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import (
    canonical_json,
    read_json,
    read_jsonl,
    write_json,
    write_jsonl,
)
from coframe_evaluation.shot_dataset.media import resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    SHA256_PATTERN,
    AnnotationCompletionBundle,
    AnnotationRecord,
    DatasetManifest,
    FrameIndexRecord,
    ProbeRecord,
    SplitManifest,
    StrictModel,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import (
    PilotAsset,
    PilotWorkpacket,
    frozen_files,
)
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file
from coframe_evaluation.shot_dataset.two_pass import compare_passes
from coframe_evaluation.shot_dataset.viewer import (
    GRADUAL_TYPES,
    ViewerServer,
    annotation_conflicts,
    serve,
    validate_annotation_frames,
)

PROTOCOL = "DUAL_ANNOTATOR_INDEPENDENT_ARBITRATION"
MAX_SUBMISSION_BYTES = 4 * 1024 * 1024
NATURAL_REAL_CLASSES = frozenset({"AUTHORIZED_REAL", "PUBLIC_REAL"})
COMPLETION_SUFFIX = ".completion.json"
MAX_REVIEW_BYTES = 64 * 1024 * 1024
SEAL_FILES = ("arbitration.json", "final-labels.jsonl", "final-completion.json")
PERSON_ID = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"


class ReviewedFrame(StrictModel):
    frame_index: int = Field(ge=0, strict=True)
    pts: int = Field(strict=True)


class ReviewedBoundary(StrictModel):
    boundary_type: Literal["HARD_CUT", "FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"]
    start: ReviewedFrame
    end: ReviewedFrame | None = None
    end_boundary_mode: Literal["BOUNDARY_FRAME", "LAST_INCLUDED_FRAME"] | None = None
    time_base_num: int = Field(gt=0, strict=True)
    time_base_den: int = Field(gt=0, strict=True)


class ArbitrationDecision(StrictModel):
    item_id: str
    decision: Literal[
        "CONFIRM_MATCH",
        "KEEP_BOTH_DISTINCT",
        "ACCEPT_A",
        "ACCEPT_B",
        "REJECT_BOTH",
        "MARK_UNCERTAIN",
        "PENDING",
        "CORRECT",
    ]
    evidence_notes: str = Field(min_length=1, max_length=4000)
    correction: ReviewedBoundary | None = None


class MissedBoundary(StrictModel):
    asset_id: str
    boundary: ReviewedBoundary
    evidence_notes: str = Field(min_length=1, max_length=2000)


class FullAssetReview(StrictModel):
    asset_id: str
    fully_viewed_confirmed: Literal[True]
    all_suspected_boundaries_checked: Literal[True]
    human_attestation: str = Field(min_length=1, max_length=4000)


class ArbitrationDecisions(StrictModel):
    schema_version: Literal["coframe.phase031-gt-arbitration/v2"]
    comparison_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    arbitrator_id: str = Field(pattern=PERSON_ID)
    independence_confirmed: Literal[True]
    human_attestation: str = Field(min_length=1, max_length=4000)
    reviewed_at_utc: datetime
    decisions: list[ArbitrationDecision]
    full_asset_reviews: list[FullAssetReview] = Field(default_factory=list)
    missed_boundaries: list[MissedBoundary] = Field(default_factory=list)


def _nonblind_items(paths: DatasetPaths) -> list[dict[str, Any]]:
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    split = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
    workpacket = read_json(paths.annotations / "workpacket.json")
    work_by_asset = {item["asset_id"]: item for item in workpacket["items"]}
    probes = {
        row.asset_id: row
        for row in (
            ProbeRecord.model_validate(raw)
            for raw in read_jsonl(paths.metadata / "probe_results.jsonl")
        )
    }
    split_by_asset = {item.asset_id: item for item in split.assets}
    result = []
    for asset in manifest.assets:
        split_item = split_by_asset.get(asset.asset_id)
        work_item = work_by_asset.get(asset.asset_id)
        probe = probes.get(asset.asset_id)
        if (
            split_item is None
            or work_item is None
            or probe is None
            or split_item.split not in {"train", "validation"}
            or asset.sample_class not in NATURAL_REAL_CLASSES
            or asset.rights_status != "ACCEPTED"
            or asset.original_status not in {"OWNER_CONFIRMED_ORIGINAL", "EXTERNAL_ORIGINAL"}
        ):
            continue
        result.append(
            {
                "asset": asset,
                "split": split_item.split,
                "probe": probe,
                "work_item": work_item,
            }
        )
    return sorted(result, key=lambda item: item["asset"].asset_id)


def _packet(
    paths: DatasetPaths,
    items: list[dict[str, Any]],
    *,
    annotator_id: Literal["ANNOTATOR_A", "ANNOTATOR_B"],
    pilot_id: str,
) -> PilotWorkpacket:
    if annotator_id not in {"ANNOTATOR_A", "ANNOTATOR_B"}:
        raise ValueError("GT annotator must be ANNOTATOR_A or ANNOTATOR_B")
    frozen = {name: sha256_file(path) for name, path in frozen_files(paths).items()}
    return PilotWorkpacket(
        schema_version="coframe.shot-pilot-workpacket/v1",
        pilot_id=pilot_id,
        annotator_id=annotator_id,
        annotation_role="PRIMARY" if annotator_id == "ANNOTATOR_A" else "SECONDARY",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        frozen_sha256=frozen,
        assets=[
            PilotAsset(
                asset_id=item["asset"].asset_id,
                source_work_id=item["asset"].source_work_id,
                source_sha256=item["asset"].sha256,
                index_sha256=sha256_file(paths.frame_indexes / f"{item['asset'].asset_id}.jsonl"),
                split=item["split"],
                time_base_num=item["probe"].time_base.num,
                time_base_den=item["probe"].time_base.den,
            )
            for item in items
        ],
    )


def prepare_nonblind_session(
    paths: DatasetPaths,
    output: Path,
    *,
    asset_ids: set[str] | None = None,
) -> dict[str, object]:
    """Prepare independent A/B packets without reading blind media or labels."""
    if output.exists():
        raise FileExistsError(output)
    available = _nonblind_items(paths)
    if asset_ids is not None:
        unknown = asset_ids - {item["asset"].asset_id for item in available}
        if unknown:
            raise ValueError(
                "Requested GT assets are not accepted non-blind natural videos: "
                + ", ".join(sorted(unknown))
            )
        available = [item for item in available if item["asset"].asset_id in asset_ids]
    if not available:
        raise ValueError("No accepted non-blind natural videos are available")
    output.mkdir(parents=True)
    pilot_id = "gt01-nonblind-20261206"
    packet_a = _packet(
        paths,
        available,
        annotator_id="ANNOTATOR_A",
        pilot_id=pilot_id,
    )
    packet_b = _packet(
        paths,
        available,
        annotator_id="ANNOTATOR_B",
        pilot_id=pilot_id,
    )
    if packet_a.assets != packet_b.assets:
        raise ValueError("Independent annotator scopes differ")
    packet_a.verify_assignment(paths)
    packet_b.verify_assignment(paths)
    write_json(
        output / "ANNOTATOR_A-workpacket.json",
        packet_a.model_dump(mode="json"),
        overwrite=False,
    )
    write_json(
        output / "ANNOTATOR_B-workpacket.json",
        packet_b.model_dump(mode="json"),
        overwrite=False,
    )
    scope = {
        "schema_version": "coframe.phase031-gt-session/v1",
        "protocol": PROTOCOL,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "dataset_version": DatasetManifest.model_validate(
            read_json(paths.manifest)
        ).dataset_version,
        "blind_test_read": False,
        "algorithm_predictions_exposed": False,
        "other_annotator_observations_exposed": False,
        "annotators": ["ANNOTATOR_A", "ANNOTATOR_B"],
        "asset_count": len(available),
        "duration_us": sum(int(item["probe"].duration_us or 0) for item in available),
        "assets": [
            {
                "asset_id": item["asset"].asset_id,
                "split": item["split"],
                "sample_class": item["asset"].sample_class,
                "duration_us": item["probe"].duration_us,
                "source_sha256": item["asset"].sha256,
                "frame_index_sha256": packet_a.assets[index].index_sha256,
            }
            for index, item in enumerate(available)
        ],
    }
    write_json(output / "scope.json", scope, overwrite=False)
    return {
        "status": "PASS",
        "output": str(output),
        "blind_test_read": False,
        "annotators": 2,
        "assets": len(available),
        "packet_sha256": {
            "ANNOTATOR_A": sha256_file(output / "ANNOTATOR_A-workpacket.json"),
            "ANNOTATOR_B": sha256_file(output / "ANNOTATOR_B-workpacket.json"),
        },
    }


def _display_path(path: Path, repo_root: Path) -> str:
    resolved = path.resolve()
    with suppress(ValueError):
        return resolved.relative_to(repo_root.resolve()).as_posix()
    return str(resolved)


def _completion_path(annotation_path: Path) -> Path:
    if annotation_path.name.endswith(".jsonl"):
        stem = annotation_path.name.removesuffix(".jsonl")
        return annotation_path.with_name(stem + COMPLETION_SUFFIX)
    return annotation_path.with_name(annotation_path.name + COMPLETION_SUFFIX)


def _bounded_bytes(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{path.name} exceeds the {limit // (1024 * 1024)} MiB input limit")
    return raw


def _unique_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Comparison or seal manifest contains a duplicate JSON key")
        result[key] = value
    return result


def upgrade_arbitration_review(source: Path, output: Path, human_attestation: str) -> None:
    """Keep the original decision file and add the arbitrator's required v2 declaration."""
    legacy = json.loads(_bounded_bytes(source, MAX_REVIEW_BYTES))
    if not isinstance(legacy, dict) or legacy.get("schema_version") != (
        "coframe.phase031-gt-arbitration/v1"
    ):
        raise ValueError("Upgrade requires a v1 arbitration decision file")
    if output.exists():
        raise FileExistsError(output)
    upgraded = {
        **legacy,
        "schema_version": "coframe.phase031-gt-arbitration/v2",
        "independence_confirmed": True,
        "human_attestation": human_attestation,
    }
    review = ArbitrationDecisions.model_validate(upgraded)
    _validate_arbitrator(review)
    write_json(output, upgraded, overwrite=False)


def _frame_store(paths: DatasetPaths, packet: PilotWorkpacket) -> FrameIndexStore:
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    by_id = {asset.asset_id: asset for asset in manifest.assets}
    return FrameIndexStore(
        paths,
        MediaToolchain.load(paths.repo_root),
        {
            item.asset_id: FrameAsset(
                asset_id=item.asset_id,
                source_sha256=item.source_sha256,
                media_path=resolve_asset_path(paths.repo_root, by_id[item.asset_id]),
            )
            for item in packet.assets
        },
        frozen_index_hashes={
            item.asset_id: item.index_sha256
            for item in packet.assets
            if item.index_sha256 is not None
        },
    )


def _submission(
    paths: DatasetPaths,
    packet: PilotWorkpacket,
    path: Path,
    *,
    packet_path: Path,
    packet_sha256: str,
    store: FrameIndexStore,
    completion_path: Path | None = None,
) -> tuple[list[AnnotationRecord], dict[str, object]]:
    raw = _bounded_bytes(path, MAX_SUBMISSION_BYTES)
    rows = [
        AnnotationRecord.model_validate_json(line)
        for line in raw.decode("utf-8-sig").splitlines()
        if line.strip()
    ]
    by_asset = {item.asset_id: item for item in packet.assets}
    rows_by_asset: dict[str, list[AnnotationRecord]] = {asset_id: [] for asset_id in by_asset}
    seen_ids: set[str] = set()
    for row in rows:
        packet.validate_row(row, seen_ids)
        rows_by_asset[row.asset_id].append(row)
    drafts = sorted(row.annotation_id for row in rows if row.annotation_status != "COMPLETE")
    if drafts:
        raise ValueError(
            "Formal Ground Truth submission contains unfinished drafts: " + ", ".join(drafts)
        )

    completion_path = completion_path or _completion_path(path)
    if not completion_path.is_file():
        raise ValueError(f"Formal submission requires completion declarations: {completion_path}")
    completion_raw = _bounded_bytes(completion_path, MAX_SUBMISSION_BYTES)
    completion = AnnotationCompletionBundle.model_validate_json(completion_raw)
    annotation_sha256 = hashlib.sha256(raw).hexdigest()
    if (
        completion.annotator_id != packet.annotator_id
        or completion.pilot_id != packet.pilot_id
        or completion.packet_sha256 != packet_sha256
        or completion.annotation_sha256 != annotation_sha256
    ):
        raise ValueError("Completion declaration does not bind this annotator and submission")
    if completion.status == "IN_PROGRESS":
        raise ValueError("IN_PROGRESS completion bundle cannot enter formal Ground Truth")
    declarations = {item.asset_id: item for item in completion.assets}
    if declarations.keys() != by_asset.keys():
        raise ValueError("Completion declarations must cover exactly the work packet assets")

    uncertain_assets = []
    for asset_id, item in by_asset.items():
        declaration = declarations[asset_id]
        asset_rows = rows_by_asset[asset_id]
        if item.index_sha256 is None:
            raise ValueError(f"Formal submission lacks a frozen frame index for {asset_id}")
        if (
            declaration.source_work_id != item.source_work_id
            or declaration.source_sha256 != item.source_sha256
            or declaration.frame_index_sha256 != item.index_sha256
        ):
            raise ValueError(f"Completion declaration digest binding differs for {asset_id}")
        annotation_ids = {row.annotation_id for row in asset_rows}
        if set(declaration.annotation_ids) != annotation_ids:
            raise ValueError(f"Completion declaration record list differs for {asset_id}")
        uncertain_ids = {
            row.annotation_id
            for row in asset_rows
            if row.boundary_type == "UNCERTAIN" or row.annotator_certainty == "UNCERTAIN"
        }
        if set(declaration.uncertain_annotation_ids) != uncertain_ids:
            raise ValueError(f"Completion declaration uncertainty list differs for {asset_id}")
        cut_rows = [
            row
            for row in asset_rows
            if row.boundary_type == "HARD_CUT"
            or row.boundary_type in {"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
        ]
        if declaration.no_boundary_observed and cut_rows:
            raise ValueError(f"No-boundary declaration conflicts with cut records for {asset_id}")
        if not asset_rows and not declaration.no_boundary_observed:
            raise ValueError("Asset without records requires an explicit no-boundary declaration")
        if declaration.status == "NEEDS_ARBITRATION":
            uncertain_assets.append(asset_id)
        elif declaration.status != "COMPLETE":
            raise ValueError(f"Asset completion status is not formal for {asset_id}")
        frames = store.frame_records(asset_id)
        for row in asset_rows:
            validate_annotation_frames(row, frames)
    expected_bundle_status = (
        "COMPLETE_WITH_ARBITRATION_REQUIRED" if uncertain_assets else "COMPLETE"
    )
    if completion.status != expected_bundle_status:
        raise ValueError("Completion bundle status disagrees with asset-level uncertainty")
    conflicts = annotation_conflicts(rows)
    if conflicts:
        raise ValueError("Annotation conflicts: " + json.dumps(conflicts, ensure_ascii=False))
    return rows, {
        "path": _display_path(path, paths.repo_root),
        "sha256": annotation_sha256,
        "completion_path": _display_path(completion_path, paths.repo_root),
        "completion_sha256": hashlib.sha256(completion_raw).hexdigest(),
        "packet_path": _display_path(packet_path, paths.repo_root),
        "packet_sha256": packet_sha256,
        "completion_status": completion.status,
        "records": len(rows),
        "assets": sorted(by_asset),
        "uncertain_assets": sorted(uncertain_assets),
        "asset_declarations": [
            declarations[asset_id].model_dump(mode="json") for asset_id in sorted(declarations)
        ],
        "source_and_index_verified": True,
        "source_sha256": {item.asset_id: item.source_sha256 for item in packet.assets},
        "frame_index_sha256": {
            item.asset_id: item.index_sha256
            for item in packet.assets
            if item.index_sha256 is not None
        },
    }


def compare_independent_submissions(
    paths: DatasetPaths,
    *,
    packet_a: Path,
    submission_a: Path,
    completion_a: Path | None = None,
    packet_b: Path,
    submission_b: Path,
    completion_b: Path | None = None,
    output: Path,
) -> dict[str, object]:
    if output.exists():
        raise FileExistsError(output)
    report, _, _ = _build_comparison(
        paths,
        packet_a=packet_a,
        submission_a=submission_a,
        completion_a=completion_a,
        packet_b=packet_b,
        submission_b=submission_b,
        completion_b=completion_b,
    )
    write_json(output, report, overwrite=False)
    return {
        "status": "PASS",
        "output": str(output),
        "review_items": report["review_item_count"],
        "reference_state": report["reference_state"],
    }


def _build_comparison(
    paths: DatasetPaths,
    *,
    packet_a: Path,
    submission_a: Path,
    completion_a: Path | None,
    packet_b: Path,
    submission_b: Path,
    completion_b: Path | None,
) -> tuple[dict[str, Any], PilotWorkpacket, FrameIndexStore]:
    first_raw = _bounded_bytes(packet_a, MAX_SUBMISSION_BYTES)
    second_raw = _bounded_bytes(packet_b, MAX_SUBMISSION_BYTES)
    first_packet = PilotWorkpacket.model_validate_json(first_raw.decode("utf-8-sig"))
    second_packet = PilotWorkpacket.model_validate_json(second_raw.decode("utf-8-sig"))
    if (
        first_packet.annotator_id != "ANNOTATOR_A"
        or second_packet.annotator_id != "ANNOTATOR_B"
        or first_packet.pilot_id != second_packet.pilot_id
        or first_packet.assets != second_packet.assets
        or first_packet.frozen_sha256 != second_packet.frozen_sha256
        or first_packet.annotation_version != second_packet.annotation_version
        or first_packet.frame_identity_version != second_packet.frame_identity_version
        or first_packet.pass_id is not None
        or second_packet.pass_id is not None
    ):
        raise ValueError("A/B packets do not share one frozen non-blind scope")
    first_packet.verify_assignment(paths)
    second_packet.verify_assignment(paths)
    store = _frame_store(paths, first_packet)
    first, first_receipt = _submission(
        paths,
        first_packet,
        submission_a,
        packet_path=packet_a,
        packet_sha256=hashlib.sha256(first_raw).hexdigest(),
        store=store,
        completion_path=completion_a,
    )
    second, second_receipt = _submission(
        paths,
        second_packet,
        submission_b,
        packet_path=packet_b,
        packet_sha256=hashlib.sha256(second_raw).hexdigest(),
        store=store,
        completion_path=completion_b,
    )
    review_items = []
    for item in compare_passes(first, second):
        review_items.append(
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key not in {"pass1", "pass2", "relation"}
                },
                "relation": {
                    "PASS1_ONLY": "ANNOTATOR_A_ONLY",
                    "PASS2_ONLY": "ANNOTATOR_B_ONLY",
                }.get(item["relation"], item["relation"]),
                "annotator_a": item["pass1"],
                "annotator_b": item["pass2"],
            }
        )
    first_uncertain = first_receipt["uncertain_assets"]
    second_uncertain = second_receipt["uncertain_assets"]
    if not isinstance(first_uncertain, list) or not isinstance(second_uncertain, list):
        raise ValueError("Submission receipts contain invalid uncertain asset lists")
    report: dict[str, Any] = {
        "schema_version": "coframe.phase031-gt-comparison/v1",
        "protocol": PROTOCOL,
        "status": "INDEPENDENT_INPUTS_VALIDATED",
        "reference_state": "NEEDS_HUMAN_ARBITRATION",
        "blind_test_read": False,
        "metrics_note": "This is inter-annotator comparison, not algorithm accuracy.",
        "annotator_a": first_receipt,
        "annotator_b": second_receipt,
        "review_item_count": len(review_items),
        "review_items": review_items,
        "uncertain_assets": sorted(
            {str(item) for item in first_uncertain} | {str(item) for item in second_uncertain}
        ),
        "arbitration_template": [
            {
                "item_id": item["item_id"],
                "asset_id": item["asset_id"],
                "family": item["family"],
                "decision": "PENDING",
                "reason": "",
            }
            for item in review_items
        ],
    }
    return report, first_packet, store


def _selected_final_rows(
    item: dict[str, Any],
    decision: ArbitrationDecision,
    *,
    arbitrator_id: str,
    reviewed_at_utc: datetime,
) -> list[AnnotationRecord]:
    if decision.decision == "REJECT_BOTH":
        return []
    choices: tuple[str, ...]
    if decision.decision == "KEEP_BOTH_DISTINCT":
        if item["relation"] != "MATCH":
            raise ValueError("KEEP_BOTH_DISTINCT is only valid for a matched item")
        choices = ("annotator_a", "annotator_b")
    elif decision.decision == "CONFIRM_MATCH":
        if item["relation"] != "MATCH":
            raise ValueError("CONFIRM_MATCH requires a matched item")
        choices = ("annotator_a",)
    elif decision.decision == "ACCEPT_A":
        choices = ("annotator_a",)
    else:
        choices = ("annotator_b",)
    result = []
    for key in choices:
        candidate = item.get(key)
        if not isinstance(candidate, dict):
            raise ValueError(f"Arbitration selected a missing {key} observation")
        source = AnnotationRecord.model_validate(candidate)
        if (
            source.annotation_status != "COMPLETE"
            or source.boundary_type == "UNCERTAIN"
            or source.annotator_certainty == "UNCERTAIN"
        ):
            raise ValueError("Final Ground Truth cannot seal unresolved uncertainty")
        final_id = (
            "final-"
            + hashlib.sha256(
                f"{item['item_id']}:{key}:{source.annotation_id}".encode()
            ).hexdigest()[:40]
        )
        result.append(
            source.model_copy(
                update={
                    "annotation_id": final_id,
                    "annotator_id": arbitrator_id,
                    "annotation_role": "ARBITRATION",
                    "updated_at_utc": reviewed_at_utc,
                }
            )
        )
    return result


def _make_read_only(paths: list[Path]) -> None:
    for path in paths:
        path.chmod(stat.S_IREAD)


def _validate_arbitrator(review: ArbitrationDecisions) -> None:
    if review.reviewed_at_utc.utcoffset() is None or review.reviewed_at_utc.utcoffset():
        raise ValueError("Arbitration timestamp must be UTC")
    if review.arbitrator_id.casefold() in {"annotator_a", "annotator_b"}:
        raise ValueError("Arbitrator must be independent of both annotators")
    if not review.human_attestation.strip():
        raise ValueError("Arbitrator must provide a human attestation")


def _reviewed_frame(ref: ReviewedFrame, frames: list[FrameIndexRecord]) -> FrameIndexRecord:
    if ref.frame_index >= len(frames):
        raise ValueError("Arbitration frame index is outside the source frame index")
    frame = frames[ref.frame_index]
    if (frame.frame_index, frame.pts) != (ref.frame_index, ref.pts):
        raise ValueError("Arbitration frame identity does not match the source frame index")
    return frame


def _arbitrator_label(
    boundary: ReviewedBoundary,
    *,
    asset: PilotAsset,
    frames: list[FrameIndexRecord],
    record_key: str,
    note: str,
    review: ArbitrationDecisions,
) -> AnnotationRecord:
    time_base = TimeBase(num=asset.time_base_num, den=asset.time_base_den)
    if (boundary.time_base_num, boundary.time_base_den) != (time_base.num, time_base.den):
        raise ValueError("Arbitration time base differs from the assigned source")
    start = _reviewed_frame(boundary.start, frames)
    if boundary.boundary_type == "HARD_CUT":
        if boundary.end is not None or boundary.end_boundary_mode is not None:
            raise ValueError("An arbitration hard cut requires exactly one source frame")
        location = {
            "frame_index": start.frame_index,
            "pts": start.pts,
            "boundary_pts": start.pts,
            "presentation_time_us": start.presentation_time_us,
            "presentation_time": start.presentation_time,
        }
    else:
        if boundary.end is None:
            raise ValueError("An arbitration gradual boundary requires both source endpoints")
        end = _reviewed_frame(boundary.end, frames)
        mode = boundary.end_boundary_mode or "BOUNDARY_FRAME"
        end_pts = end.pts
        if mode == "LAST_INCLUDED_FRAME":
            if end.frame_index < start.frame_index:
                raise ValueError("The last included frame precedes the arbitration interval")
            next_index = end.frame_index + 1
            if next_index < len(frames):
                end_pts = frames[next_index].pts
            elif end.duration_pts is not None and end.duration_pts > 0:
                end_pts += end.duration_pts
            else:
                raise ValueError("Cannot determine exact EOF for the arbitration interval")
        end_us = media_ticks_to_us(end_pts, time_base)
        location = {
            "start_frame_index": start.frame_index,
            "start_pts": start.pts,
            "start_time_us": start.presentation_time_us,
            "start_time": start.presentation_time,
            "end_frame_index": end.frame_index,
            "end_pts": end_pts,
            "end_time_us": end_us,
            "end_time": format_media_time_us(end_us),
            "end_boundary_mode": mode,
        }
    row = AnnotationRecord.model_validate(
        {
            **location,
            "annotation_id": "final-" + hashlib.sha256(record_key.encode()).hexdigest()[:40],
            "asset_id": asset.asset_id,
            "source_work_id": asset.source_work_id,
            "annotation_version": "shot-annotation/v1.1",
            "frame_identity_version": "coframe.frame-index/v1",
            "annotator_id": review.arbitrator_id,
            "annotation_role": "ARBITRATION",
            "annotation_status": "COMPLETE",
            "boundary_type": boundary.boundary_type,
            "time_base_num": time_base.num,
            "time_base_den": time_base.den,
            "confidence": None,
            "annotator_certainty": "CERTAIN",
            "evidence_notes": note,
            "created_at_utc": review.reviewed_at_utc,
            "updated_at_utc": review.reviewed_at_utc,
        }
    )
    validate_annotation_frames(row, frames)
    return row


def finalize_independent_arbitration(
    paths: DatasetPaths,
    *,
    comparison_path: Path,
    decisions_path: Path,
    output: Path,
    packet_a: Path,
    submission_a: Path,
    completion_a: Path | None = None,
    packet_b: Path,
    submission_b: Path,
    completion_b: Path | None = None,
) -> dict[str, object]:
    """Close every comparison item and publish a locally read-only, digest-bound seal."""
    if output.exists():
        raise FileExistsError(output)
    raw = _bounded_bytes(comparison_path, MAX_REVIEW_BYTES)
    comparison_sha256 = hashlib.sha256(raw).hexdigest()
    comparison = json.loads(raw, object_pairs_hook=_unique_json_keys)
    decisions = ArbitrationDecisions.model_validate_json(
        _bounded_bytes(decisions_path, MAX_REVIEW_BYTES)
    )
    if decisions.comparison_sha256 != comparison_sha256:
        raise ValueError("Arbitration decisions refer to a different comparison")
    _validate_arbitrator(decisions)
    recomputed, first_packet, store = _build_comparison(
        paths,
        packet_a=packet_a,
        submission_a=submission_a,
        completion_a=completion_a,
        packet_b=packet_b,
        submission_b=submission_b,
        completion_b=completion_b,
    )
    if canonical_json(comparison) != canonical_json(recomputed):
        raise ValueError("Comparison differs from independently recomputed A/B inputs")
    first_receipt = recomputed["annotator_a"]
    second_receipt = recomputed["annotator_b"]
    items = recomputed["review_items"]
    queue = {str(item["item_id"]): item for item in items}
    seen: set[str] = set()
    decisions_by_item: dict[str, ArbitrationDecision] = {}
    for decision in decisions.decisions:
        if decision.item_id in seen or decision.item_id not in queue:
            raise ValueError("Arbitration contains an unknown or duplicate item ID")
        if not decision.evidence_notes.strip():
            raise ValueError("Every arbitration decision requires evidence")
        if (decision.decision == "CORRECT") != (decision.correction is not None):
            raise ValueError("Only CORRECT decisions carry an adjudicated replacement boundary")
        seen.add(decision.item_id)
        decisions_by_item[decision.item_id] = decision
    if seen != queue.keys():
        raise ValueError("Arbitration has not decided every comparison item")
    unresolved = sorted(
        item_id
        for item_id, decision in decisions_by_item.items()
        if decision.decision in {"MARK_UNCERTAIN", "PENDING"}
    )
    if unresolved:
        raise ValueError(
            "Unresolved uncertainty prevents final Ground Truth sealing: " + ", ".join(unresolved)
        )

    packet_assets = {item.asset_id: item for item in first_packet.assets}
    full_reviews = {}
    for full_review in decisions.full_asset_reviews:
        if full_review.asset_id not in packet_assets or full_review.asset_id in full_reviews:
            raise ValueError("Full asset review refers to an unknown or duplicate asset")
        if not full_review.human_attestation.strip():
            raise ValueError("Full asset review requires a human attestation")
        full_reviews[full_review.asset_id] = full_review

    final_rows: list[AnnotationRecord] = []
    resolved_decisions = []
    for item_id in sorted(queue):
        item = queue[item_id]
        decision = decisions_by_item[item_id]
        if decision.correction is None:
            selected = _selected_final_rows(
                item,
                decision,
                arbitrator_id=decisions.arbitrator_id,
                reviewed_at_utc=decisions.reviewed_at_utc,
            )
        else:
            asset_id = item["asset_id"]
            selected = [
                _arbitrator_label(
                    decision.correction,
                    asset=packet_assets[asset_id],
                    frames=store.frame_records(asset_id),
                    record_key=f"correction:{item_id}",
                    note=decision.evidence_notes,
                    review=decisions,
                )
            ]
        final_rows.extend(selected)
        resolved_decisions.append(
            {
                **decision.model_dump(mode="json"),
                "asset_id": item["asset_id"],
                "family": item["family"],
                "final_annotation_ids": [row.annotation_id for row in selected],
            }
        )
    missed_decisions = []
    for missed in decisions.missed_boundaries:
        if missed.asset_id not in full_reviews or not missed.evidence_notes.strip():
            raise ValueError("A missed boundary requires full asset review and distinct evidence")
        row = _arbitrator_label(
            missed.boundary,
            asset=packet_assets[missed.asset_id],
            frames=store.frame_records(missed.asset_id),
            record_key=f"missed:{missed.asset_id}:{canonical_json(missed.boundary.model_dump())}",
            note=missed.evidence_notes,
            review=decisions,
        )
        final_rows.append(row)
        missed_decisions.append(
            {**missed.model_dump(mode="json"), "final_annotation_id": row.annotation_id}
        )
    final_rows.sort(key=lambda row: (row.asset_id, row.boundary_pts or 0, row.start_pts or 0))
    conflicts = annotation_conflicts(final_rows)
    if conflicts:
        raise ValueError(
            "Final labels retain conflicts: " + json.dumps(conflicts, ensure_ascii=False)
        )
    for row in final_rows:
        asset = packet_assets.get(row.asset_id)
        if (
            asset is None
            or row.annotation_status != "COMPLETE"
            or row.boundary_type == "UNCERTAIN"
            or row.annotator_certainty == "UNCERTAIN"
            or row.source_work_id != asset.source_work_id
            or (row.time_base_num, row.time_base_den) != (asset.time_base_num, asset.time_base_den)
        ):
            raise ValueError("Final label failed packet, completion or uncertainty consistency")
    final_counts = Counter(row.asset_id for row in final_rows)
    boundary_counts = Counter(
        row.asset_id
        for row in final_rows
        if row.boundary_type == "HARD_CUT" or row.boundary_type in GRADUAL_TYPES
    )
    declaration_a = {item["asset_id"]: item for item in first_receipt["asset_declarations"]}
    declaration_b = {item["asset_id"]: item for item in second_receipt["asset_declarations"]}
    final_assets = []
    for asset_id in sorted(packet_assets):
        left = declaration_a[asset_id]
        right = declaration_b[asset_id]
        if (
            left["source_sha256"] != right["source_sha256"]
            or left["frame_index_sha256"] != right["frame_index_sha256"]
        ):
            raise ValueError("A/B completion declarations bind different source assets")
        final_assets.append(
            {
                "asset_id": asset_id,
                "source_work_id": left["source_work_id"],
                "source_sha256": left["source_sha256"],
                "frame_index_sha256": left["frame_index_sha256"],
                "final_label_count": final_counts[asset_id],
                "no_boundary_observed": boundary_counts[asset_id] == 0,
                "status": "COMPLETE",
            }
        )
    family_counts = Counter(item["family"] for item in items)
    sealed_at = datetime.now(UTC)
    arbitration_document = {
        "schema_version": "coframe.phase031-gt-arbitration-closure/v2",
        "comparison_sha256": comparison_sha256,
        "arbitrator_id": decisions.arbitrator_id,
        "independence_confirmed": decisions.independence_confirmed,
        "human_attestation": decisions.human_attestation,
        "reviewed_at_utc": decisions.reviewed_at_utc.isoformat(),
        "decision_count": len(resolved_decisions),
        "decisions": resolved_decisions,
        "full_asset_reviews": [
            full_reviews[asset_id].model_dump(mode="json") for asset_id in sorted(full_reviews)
        ],
        "missed_boundaries": missed_decisions,
        "unresolved_item_ids": [],
    }
    final_completion = {
        "schema_version": "coframe.phase031-gt-final-completion/v1",
        "status": "COMPLETE",
        "asset_count": len(final_assets),
        "assets": final_assets,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=f".{output.name}-") as scratch:
        sealed = Path(scratch) / output.name
        sealed.mkdir()
        write_json(sealed / "arbitration.json", arbitration_document, overwrite=False)
        write_jsonl(
            sealed / "final-labels.jsonl",
            (row.model_dump(mode="json") for row in final_rows),
        )
        write_json(sealed / "final-completion.json", final_completion, overwrite=False)
        payload = {
            name: {
                "sha256": sha256_file(sealed / name),
                "size_bytes": (sealed / name).stat().st_size,
            }
            for name in SEAL_FILES
        }
        manifest = {
            "schema_version": "coframe.phase031-gt-reference-seal/v2",
            "status": "SEALED_HUMAN_GROUND_TRUTH",
            "protocol": PROTOCOL,
            "sealed_at_utc": sealed_at.isoformat(),
            "arbitrator_id": decisions.arbitrator_id,
            "workpacket_asset_count": len(packet_assets),
            "review_item_count": len(items),
            "review_family_counts": dict(sorted(family_counts.items())),
            "final_label_count": len(final_rows),
            "missed_boundary_count": len(missed_decisions),
            "local_protection": "READ_ONLY_FILE_ATTRIBUTES",
            "input_bindings": {
                "packet_a_sha256": first_receipt["packet_sha256"],
                "packet_b_sha256": second_receipt["packet_sha256"],
                "annotation_a_sha256": first_receipt["sha256"],
                "annotation_b_sha256": second_receipt["sha256"],
                "completion_a_sha256": first_receipt["completion_sha256"],
                "completion_b_sha256": second_receipt["completion_sha256"],
                "comparison_sha256": comparison_sha256,
            },
            "files": payload,
        }
        manifest_path = sealed / "seal-manifest.json"
        write_json(manifest_path, manifest, overwrite=False)
        manifest_sha256 = sha256_file(manifest_path)
        _make_read_only([manifest_path, *(sealed / name for name in SEAL_FILES)])
        sealed.rename(output)
    return {
        "status": "SEALED",
        "output": _display_path(output, paths.repo_root),
        "review_items": len(items),
        "final_labels": len(final_rows),
        "assets": len(final_assets),
        "unresolved_items": 0,
        "files": payload,
        "seal_manifest_sha256": manifest_sha256,
        "owner_verification_receipt": "PENDING_INDEPENDENT_VERIFICATION",
    }


def _regular_seal_file(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def verify_arbitration_seal(
    paths: DatasetPaths,
    output: Path,
    *,
    expected_manifest_sha256: str | None = None,
    owner_id: str | None = None,
    owner_attestation: str | None = None,
    receipt_path: Path | None = None,
) -> dict[str, object]:
    manifest_path = output / "seal-manifest.json"
    if not manifest_path.exists() or not _regular_seal_file(manifest_path):
        raise ValueError("Seal manifest is missing or is not a regular file")
    raw = _bounded_bytes(manifest_path, MAX_SUBMISSION_BYTES)
    manifest_sha256 = hashlib.sha256(raw).hexdigest()
    if expected_manifest_sha256 is not None:
        expected_manifest_sha256 = expected_manifest_sha256.lower()
        if not SHA256_PATTERN.fullmatch(expected_manifest_sha256):
            raise ValueError("Trusted manifest SHA-256 must be 64 hexadecimal characters")
        if manifest_sha256 != expected_manifest_sha256:
            raise ValueError("Seal manifest does not match the trusted external SHA-256")
    manifest = json.loads(raw, object_pairs_hook=_unique_json_keys)
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version")
        not in {
            "coframe.phase031-gt-reference-seal/v1",
            "coframe.phase031-gt-reference-seal/v2",
        }
        or manifest.get("status") != "SEALED_HUMAN_GROUND_TRUTH"
    ):
        raise ValueError("Unexpected human Ground Truth seal")
    files = manifest.get("files")
    if not isinstance(files, dict) or files.keys() != set(SEAL_FILES):
        raise ValueError("Unexpected seal payload manifest")
    actual_names = {item.name for item in output.iterdir()}
    changed = actual_names.symmetric_difference({manifest_path.name, *SEAL_FILES})
    for name in SEAL_FILES:
        if name in changed:
            continue
        path = output / name
        expected = files[name]
        if (
            not isinstance(expected, dict)
            or not _regular_seal_file(path)
            or path.stat().st_size != expected.get("size_bytes")
            or sha256_file(path) != expected.get("sha256")
        ):
            changed.add(name)
    if changed:
        raise ValueError("Sealed human Ground Truth changed: " + ", ".join(sorted(changed)))
    result: dict[str, object] = {
        "status": "PASS",
        "manifest_sha256": manifest_sha256,
        "verification_scope": (
            "TRUSTED_EXTERNAL_MANIFEST_SHA256"
            if expected_manifest_sha256 is not None
            else "LOCAL_MANIFEST_CONSISTENCY"
        ),
        "files": files,
        "files_verified": len(SEAL_FILES),
        "seal_path": _display_path(output, paths.repo_root),
    }
    if receipt_path is not None or owner_id is not None or owner_attestation is not None:
        if (
            expected_manifest_sha256 is None
            or receipt_path is None
            or owner_id is None
            or owner_attestation is None
            or not owner_attestation.strip()
            or len(owner_attestation) > 4000
        ):
            raise ValueError(
                "Owner receipt requires a trusted hash, identity, attestation and path"
            )
        if (
            manifest.get("schema_version") != "coframe.phase031-gt-reference-seal/v2"
            or not re.fullmatch(PERSON_ID, owner_id)
            or owner_id.casefold()
            in {"annotator_a", "annotator_b", str(manifest.get("arbitrator_id")).casefold()}
        ):
            raise ValueError("Owner receipt requires an independent verifier and a v2 seal")
        if receipt_path.resolve().is_relative_to(output.resolve()):
            raise ValueError("Owner verification receipt must be stored outside the seal")
        receipt = {
            **{key: value for key, value in result.items() if key != "seal_path"},
            "schema_version": "coframe.phase031-gt-owner-verification/v1",
            "expected_manifest_sha256": expected_manifest_sha256,
            "owner_id": owner_id,
            "owner_attestation": owner_attestation,
            "verified_at_utc": datetime.now(UTC).isoformat(),
        }
        write_json(receipt_path, receipt, overwrite=False)
        result["owner_verification_receipt"] = _display_path(receipt_path, paths.repo_root)
    return result


def smoke_packet(paths: DatasetPaths, packet_path: Path, asset_id: str) -> dict[str, object]:
    packet = PilotWorkpacket.model_validate(read_json(packet_path))
    if asset_id not in {item.asset_id for item in packet.assets}:
        raise ValueError("Smoke asset is outside the packet")
    server = ViewerServer(
        ("127.0.0.1", 0),
        paths,
        pilot=packet,
        pilot_sha256=sha256_file(packet_path),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        root = urlopen(f"{base}/", timeout=10).read()  # noqa: S310 - fixed loopback URL
        assets = json.loads(urlopen(f"{base}/api/assets", timeout=10).read())  # noqa: S310
        frame_zero_response = urlopen(  # noqa: S310 - fixed loopback URL
            f"{base}/api/frame?asset_id={asset_id}&index=0", timeout=60
        )
        frame0 = json.loads(frame_zero_response.read())
        frame_one_response = urlopen(  # noqa: S310 - fixed loopback URL
            f"{base}/api/frame?asset_id={asset_id}&index=1", timeout=60
        )
        frame1 = json.loads(frame_one_response.read())
        image = urlopen(f"{base}{frame0['image_url']}", timeout=30).read(8)  # noqa: S310
        frame = frame1["frame"]
        now = datetime.now(UTC).isoformat()
        annotation = {
            "schema_version": "coframe.shot-annotation/v1",
            "annotation_id": "ANNOTATOR_A-gt-smoke-frame-1",
            "asset_id": asset_id,
            "source_work_id": next(
                item.source_work_id for item in packet.assets if item.asset_id == asset_id
            ),
            "annotation_version": "shot-annotation/v1.1",
            "frame_identity_version": "coframe.frame-index/v1",
            "annotator_id": "ANNOTATOR_A",
            "annotation_role": "PRIMARY",
            "annotation_status": "COMPLETE",
            "boundary_type": "HARD_CUT",
            "frame_index": frame["frame_index"],
            "pts": frame["pts"],
            "presentation_time_us": frame["presentation_time_us"],
            "presentation_time": frame["presentation_time"],
            "boundary_pts": frame["pts"],
            "time_base_num": frame["time_base_num"],
            "time_base_den": frame["time_base_den"],
            "confidence": None,
            "annotator_certainty": "CERTAIN",
            "evidence_notes": "Programmatic loopback validation, not human Ground Truth.",
            "created_at_utc": now,
            "updated_at_utc": now,
        }
        valid_request = Request(  # noqa: S310 - fixed loopback URL
            f"{base}/api/validate-annotation",
            data=(json.dumps(annotation) + "\n").encode("utf-8"),
            headers={"Content-Type": "application/x-ndjson"},
            method="POST",
        )
        validation = json.loads(
            urlopen(valid_request, timeout=60).read()  # noqa: S310 - fixed loopback URL
        )
        duplicate = {
            **annotation,
            "annotation_id": "ANNOTATOR_A-gt-smoke-duplicate",
        }
        duplicate_request = Request(  # noqa: S310 - fixed loopback URL
            f"{base}/api/validate-annotation",
            data=(json.dumps(annotation) + "\n" + json.dumps(duplicate) + "\n").encode(),
            headers={"Content-Type": "application/x-ndjson"},
            method="POST",
        )
        error_code = None
        try:
            urlopen(duplicate_request, timeout=60)  # noqa: S310 - fixed loopback URL
        except HTTPError as exc:
            error_code = json.loads(exc.read())["error"]["code"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    return {
        "schema_version": "coframe.phase031-gt-tool-smoke/v1",
        "status": "PASS",
        "pilot_client_injected": (
            b"const pilot=" in root and b"ANNOTATOR_A" in root and b'"ANNOTATOR_B"' not in root
        ),
        "asset_id": asset_id,
        "asset_count": len(assets),
        "source_sha256": assets[asset_id]["source_sha256"],
        "frame_index_sha256": assets[asset_id]["frame_index_sha256"],
        "frame0_pts": frame0["decoded_pts"],
        "frame1_pts": frame1["decoded_pts"],
        "distinct_adjacent_pts": frame0["frame"]["pts"] != frame1["frame"]["pts"],
        "png_preview": image.startswith(b"\x89PNG\r\n\x1a\n"),
        "annotation_sha256": validation["annotation_sha256"],
        "source_and_index_digests_returned": bool(validation["asset_digests"]),
        "conflict_rejected": error_code == "ANNOTATION_INVALID",
        "algorithm_predictions_exposed": False,
        "blind_test_read": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[4]))
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--asset-id", action="append", dest="asset_ids")
    viewer = commands.add_parser("serve")
    viewer.add_argument("--packet", type=Path, required=True)
    viewer.add_argument("--host", default="127.0.0.1")
    viewer.add_argument("--port", type=int, default=8765)
    smoke = commands.add_parser("smoke")
    smoke.add_argument("--packet", type=Path, required=True)
    smoke.add_argument("--asset-id", required=True)
    smoke.add_argument("--output", type=Path, required=True)
    compare = commands.add_parser("compare")
    arbitrate = commands.add_parser("arbitrate")
    for command in (compare, arbitrate):
        for slot in ("a", "b"):
            command.add_argument(f"--packet-{slot}", type=Path, required=True)
            command.add_argument(f"--submission-{slot}", type=Path, required=True)
            command.add_argument(f"--completion-{slot}", type=Path)
        command.add_argument("--output", type=Path, required=True)
    arbitrate.add_argument("--comparison", type=Path, required=True)
    arbitrate.add_argument("--decisions", type=Path, required=True)
    upgrade = commands.add_parser("upgrade-review")
    upgrade.add_argument("--input", type=Path, required=True)
    upgrade.add_argument("--output", type=Path, required=True)
    upgrade.add_argument("--human-attestation", required=True)
    verify = commands.add_parser("verify-seal")
    verify.add_argument("--seal", type=Path, required=True)
    verify.add_argument("--expected-manifest-sha256")
    verify.add_argument("--owner-id")
    verify.add_argument("--owner-attestation")
    verify.add_argument("--receipt", type=Path)
    args = parser.parse_args(argv)
    if args.command == "upgrade-review":
        upgrade_arbitration_review(args.input, args.output, args.human_attestation)
        return 0
    paths = DatasetPaths.from_repo(Path(args.repo_root))
    if args.command == "prepare":
        result = prepare_nonblind_session(
            paths,
            args.output,
            asset_ids=set(args.asset_ids) if args.asset_ids else None,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "serve":
        packet = PilotWorkpacket.model_validate(read_json(args.packet))
        serve(
            paths,
            host=args.host,
            port=args.port,
            pilot=packet,
            pilot_sha256=sha256_file(args.packet),
        )
        return 0
    if args.command == "smoke":
        result = smoke_packet(paths, args.packet, args.asset_id)
        write_json(args.output, result, overwrite=False)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "verify-seal":
        result = verify_arbitration_seal(
            paths,
            args.seal,
            expected_manifest_sha256=args.expected_manifest_sha256,
            owner_id=args.owner_id,
            owner_attestation=args.owner_attestation,
            receipt_path=args.receipt,
        )
    else:
        inputs = {
            "packet_a": args.packet_a,
            "submission_a": args.submission_a,
            "completion_a": args.completion_a,
            "packet_b": args.packet_b,
            "submission_b": args.submission_b,
            "completion_b": args.completion_b,
            "output": args.output,
        }
        if args.command == "arbitrate":
            result = finalize_independent_arbitration(
                paths, comparison_path=args.comparison, decisions_path=args.decisions, **inputs
            )
        else:
            result = compare_independent_submissions(paths, **inputs)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
