"""Annotation work packets, contact sheets, and disagreement checks."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_dataset.exact_matching import Candidate, match_candidates
from coframe_evaluation.shot_dataset.frames import (
    FrameIndexStore,
    format_media_time_us,
    frame_store_for_assets,
    media_ticks_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import (
    read_json,
    read_jsonl,
    write_json,
    write_jsonl,
)
from coframe_evaluation.shot_dataset.media import resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    AnnotationCompletionBundle,
    AnnotationRecord,
    AnnotationWorkItem,
    AnnotationWorkpacket,
    DatasetManifest,
    ProbeRecord,
    SplitManifest,
    SyntheticManifest,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

ANNOTATION_VERSION = "shot-annotation/v1.1"


def _duration_seconds(duration_us: int | None) -> float:
    return max(1.0, (duration_us or 1_000_000) / 1_000_000)


def _create_contact_sheet(
    asset_id: str,
    path: Path,
    probe: ProbeRecord,
    destination: Path,
    toolchain: MediaToolchain,
) -> None:
    interval = max(0.5, _duration_seconds(probe.duration_us) / 12)
    if destination.is_file() and destination.stat().st_size > 0:
        return
    arguments = [
        "-hide_banner",
        "-nostdin",
        "-v",
        "error",
        "-n",
        "-i",
        str(path),
        "-vf",
        (
            f"fps=1/{interval:.6f},"
            "scale=320:180:force_original_aspect_ratio=decrease,"
            "pad=320:180:(ow-iw)/2:(oh-ih)/2,"
            "drawtext=text='%{pts\\:hms}':x=8:y=8:fontsize=16:fontcolor=white:"
            "box=1:boxcolor=black@0.65,"
            "tile=4x3"
        ),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(destination),
    ]
    completed = toolchain.run(arguments, timeout_seconds=180)
    if completed.returncode != 0 or not destination.is_file():
        raise RuntimeError(f"Contact sheet generation failed for {asset_id}")


def _template_record(
    asset_id: str,
    source_work_id: str,
    probe: ProbeRecord,
    *,
    annotator_id: str,
    annotation_role: str,
    now: datetime,
) -> AnnotationRecord:
    return AnnotationRecord(
        annotation_id=f"template-{annotation_role.lower()}-{asset_id}",
        asset_id=asset_id,
        source_work_id=source_work_id,
        annotation_version=ANNOTATION_VERSION,
        annotator_id=annotator_id,
        annotation_role=annotation_role,  # type: ignore[arg-type]
        annotation_status="NOT_STARTED",
        boundary_type=None,
        frame_identity_version="coframe.frame-index/v1",
        boundary_pts=None,
        start_pts=None,
        end_pts=None,
        time_base_num=probe.time_base.num,
        time_base_den=probe.time_base.den,
        confidence=None,
        annotator_certainty=None,
        evidence_notes="No observation has been entered.",
        created_at_utc=now,
        updated_at_utc=now,
    )


def create_annotation_package(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
) -> AnnotationWorkpacket:
    paths.ensure()
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    split_manifest = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
    probes = {
        row.asset_id: row
        for row in (
            ProbeRecord.model_validate(raw)
            for raw in read_jsonl(paths.metadata / "probe_results.jsonl")
        )
    }
    split_by_id = {asset.asset_id: asset.split for asset in split_manifest.assets}
    now = datetime.now(UTC)
    work_items: list[AnnotationWorkItem] = []
    primary_rows: list[dict[str, Any]] = []
    secondary_rows: list[dict[str, Any]] = []
    development_rows: list[dict[str, Any]] = []
    blind_rows: list[dict[str, Any]] = []
    contact_manifest: list[dict[str, object]] = []
    for asset in manifest.assets:
        if asset.sample_class == "SYNTHETIC":
            continue
        probe = probes.get(asset.asset_id)
        if probe is None:
            continue
        split = split_by_id[asset.asset_id]
        contact_path = paths.contact_sheets / f"{asset.asset_id}.jpg"
        _create_contact_sheet(
            asset.asset_id,
            resolve_asset_path(paths.repo_root, asset),
            probe,
            contact_path,
            toolchain,
        )
        contact_relative = contact_path.relative_to(paths.dataset_root).as_posix()
        contact_manifest.append(
            {
                "asset_id": asset.asset_id,
                "relative_path": contact_relative,
                "cadence": probe.timing.cadence,
                "duration_us": probe.duration_us,
            }
        )
        primary = _template_record(
            asset.asset_id,
            asset.source_work_id,
            probe,
            annotator_id="ANNOTATOR_A",
            annotation_role="PRIMARY",
            now=now,
        )
        secondary = _template_record(
            asset.asset_id,
            asset.source_work_id,
            probe,
            annotator_id="ANNOTATOR_B",
            annotation_role="SECONDARY",
            now=now,
        )
        primary_rows.append(primary.model_dump(mode="json"))
        secondary_rows.append(secondary.model_dump(mode="json"))
        if split == "blind_test":
            blind_rows.extend([primary.model_dump(mode="json"), secondary.model_dump(mode="json")])
        else:
            development_rows.extend(
                [primary.model_dump(mode="json"), secondary.model_dump(mode="json")]
            )
        work_items.append(
            AnnotationWorkItem(
                asset_id=asset.asset_id,
                source_work_id=asset.source_work_id,
                split=split,
                duration_us=probe.duration_us,
                time_base_num=probe.time_base.num,
                time_base_den=probe.time_base.den,
                frame_rate=probe.frame_rate,
                cadence=probe.timing.cadence,
                contact_sheet=contact_relative,
                status="NOT_STARTED",
            )
        )

    write_jsonl(paths.annotations / "template_primary.jsonl", primary_rows)
    write_jsonl(paths.annotations / "template_secondary.jsonl", secondary_rows)
    development_path = paths.annotations / "development_labels.jsonl"
    blind_path = paths.blind_labels / "real_blind_labels.jsonl"
    if not _annotation_work_started(development_path):
        write_jsonl(development_path, development_rows)
    if not _annotation_work_started(blind_path):
        write_jsonl(blind_path, blind_rows)
    write_jsonl(paths.annotations / "arbitration_template.jsonl", [])
    write_json(
        paths.annotations / "contact_sheet_manifest.json",
        {
            "schema_version": "coframe.shot-contact-sheet-manifest/v1",
            "generated_at_utc": now.isoformat(),
            "contact_sheets": contact_manifest,
        },
    )
    synthetic_ids = {
        asset.asset_id for asset in manifest.assets if asset.sample_class == "SYNTHETIC"
    }
    synthetic_store = frame_store_for_assets(paths, toolchain, asset_ids=synthetic_ids)
    _write_synthetic_reference(paths, synthetic_store)
    total = len(work_items)
    packet = AnnotationWorkpacket(
        schema_version="coframe.shot-annotation-workpacket/v1",
        annotation_version=ANNOTATION_VERSION,
        generated_at_utc=now,
        annotator_slots=["ANNOTATOR_A", "ANNOTATOR_B"],
        items=work_items,
        complete_count=0,
        total_count=total,
        completion_ratio=0.0,
    )
    write_json(
        paths.annotations / "workpacket.json",
        packet.model_dump(mode="json"),
    )
    write_json(
        paths.annotations / "annotation_schema.json",
        AnnotationRecord.model_json_schema(),
    )
    update_annotation_completion(paths)
    return AnnotationWorkpacket.model_validate(read_json(paths.annotations / "workpacket.json"))


def _annotation_work_started(path: Path) -> bool:
    return any(row.get("annotation_status") != "NOT_STARTED" for row in read_jsonl(path))


def update_annotation_completion(paths: DatasetPaths) -> dict[str, object]:
    packet = AnnotationWorkpacket.model_validate(read_json(paths.annotations / "workpacket.json"))
    rows: list[AnnotationRecord] = []
    annotation_paths = (
        paths.annotations / "development_labels.jsonl",
        paths.blind_labels / "real_blind_labels.jsonl",
        paths.annotations / "arbitration.jsonl",
    )
    for path in annotation_paths:
        rows.extend(AnnotationRecord.model_validate(row) for row in read_jsonl(path))
    started_assets = {row.asset_id for row in rows}
    annotation_hashes = {sha256_file(path) for path in annotation_paths if path.is_file()}
    declared_roles: dict[str, dict[str, str]] = defaultdict(dict)
    for path in sorted(paths.annotations.glob("*.completion.json")):
        try:
            bundle = AnnotationCompletionBundle.model_validate(read_json(path))
        except (OSError, ValueError):
            continue
        if bundle.annotation_sha256 not in annotation_hashes or bundle.status == "IN_PROGRESS":
            continue
        role = "PRIMARY" if bundle.annotator_id == "ANNOTATOR_A" else "SECONDARY"
        for declaration in bundle.assets:
            if declaration.status in {"COMPLETE", "NEEDS_ARBITRATION"}:
                declared_roles[declaration.asset_id][role] = declaration.status
    arbitration_complete: set[str] = set()
    for row in rows:
        if row.annotation_role == "ARBITRATION" and row.annotation_status == "COMPLETE":
            arbitration_complete.add(row.asset_id)
    complete_assets: set[str] = set()
    arbitration_assets: set[str] = set()
    for asset_id, roles in declared_roles.items():
        if "PRIMARY" not in roles or "SECONDARY" not in roles:
            continue
        if "NEEDS_ARBITRATION" in roles.values():
            arbitration_assets.add(asset_id)
        elif asset_id in arbitration_complete or roles == {
            "PRIMARY": "COMPLETE",
            "SECONDARY": "COMPLETE",
        }:
            complete_assets.add(asset_id)
    updated_items: list[AnnotationWorkItem] = []
    per_split: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "complete": 0})
    for item in packet.items:
        if item.asset_id in complete_assets:
            status: str = "COMPLETE"
        elif item.asset_id in arbitration_assets:
            status = "NEEDS_ARBITRATION"
        elif item.asset_id in started_assets:
            status = "IN_PROGRESS"
        else:
            status = "NOT_STARTED"
        per_split[item.split]["total"] += 1
        if status == "COMPLETE":
            per_split[item.split]["complete"] += 1
        updated_items.append(item.model_copy(update={"status": status}))
    total = len(updated_items)
    complete = len(complete_assets)
    updated = AnnotationWorkpacket(
        schema_version="coframe.shot-annotation-workpacket/v1",
        annotation_version=packet.annotation_version,
        generated_at_utc=packet.generated_at_utc,
        annotator_slots=packet.annotator_slots,
        items=updated_items,
        complete_count=complete,
        total_count=total,
        completion_ratio=complete / total if total else 0.0,
    )
    write_json(paths.annotations / "workpacket.json", updated.model_dump(mode="json"))
    statistics = {
        "schema_version": "coframe.shot-annotation-completion/v1",
        "annotation_version": packet.annotation_version,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_assets": total,
        "complete_assets": complete,
        "completion_ratio": complete / total if total else 0.0,
        "per_split": dict(sorted(per_split.items())),
        "complete_rule": (
            "Digest-bound primary and secondary asset declarations are COMPLETE, "
            "or a COMPLETE arbitration record closes an uncertainty declaration"
        ),
        "arbitration_required_assets": sorted(arbitration_assets),
        "in_progress_assets": sorted(started_assets - complete_assets - arbitration_assets),
        "human_annotations_present": complete > 0,
    }
    write_json(paths.annotations / "completion_statistics.json", statistics)
    return statistics


def _write_synthetic_reference(
    paths: DatasetPaths,
    frame_store: FrameIndexStore,
) -> None:
    synthetic = SyntheticManifest.model_validate(
        read_json(paths.metadata / "synthetic_manifest.json")
    )
    split_manifest = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
    split_by_id = {item.asset_id: item.split for item in split_manifest.assets}
    development: list[dict[str, Any]] = []
    blind: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    for record in synthetic.records:
        is_blind = split_by_id.get(record.synthetic_id) == "blind_test"
        target = blind if is_blind else development
        frame_records = frame_store.frame_records(record.synthetic_id)
        by_pts = {frame.pts: frame for frame in frame_records}
        for ordinal, event in enumerate(record.events, start=1):
            boundary_record = (
                by_pts.get(event.boundary_pts) if event.boundary_pts is not None else None
            )
            start_record = by_pts.get(event.start_pts) if event.start_pts is not None else None
            end_inside_frames = (
                [
                    frame
                    for frame in frame_records
                    if event.end_pts is not None and frame.pts < event.end_pts
                ]
                if event.end_pts is not None
                else []
            )
            end_record = end_inside_frames[-1] if end_inside_frames else None
            annotation = AnnotationRecord(
                annotation_id=f"synthetic-reference-{record.synthetic_id}-{ordinal}",
                asset_id=record.synthetic_id,
                source_work_id=record.source_work_id,
                annotation_version=ANNOTATION_VERSION,
                annotator_id="GENERATOR",
                annotation_role="SYNTHETIC_REFERENCE",
                annotation_status="COMPLETE",
                boundary_type=event.boundary_type,
                frame_identity_version="coframe.frame-index/v1",
                frame_index=boundary_record.frame_index if boundary_record else None,
                pts=boundary_record.pts if boundary_record else None,
                presentation_time_us=(
                    boundary_record.presentation_time_us if boundary_record else None
                ),
                presentation_time=boundary_record.presentation_time if boundary_record else None,
                boundary_pts=event.boundary_pts,
                start_frame_index=start_record.frame_index if start_record else None,
                start_pts=event.start_pts,
                start_time_us=(start_record.presentation_time_us if start_record else None),
                start_time=start_record.presentation_time if start_record else None,
                end_frame_index=end_record.frame_index if end_record else None,
                end_pts=event.end_pts,
                end_time_us=(
                    media_ticks_to_us(
                        event.end_pts,
                        record.time_base,
                    )
                    if event.end_pts is not None
                    else None
                ),
                end_time=(
                    format_media_time_us(media_ticks_to_us(event.end_pts, record.time_base))
                    if event.end_pts is not None
                    else None
                ),
                end_boundary_mode=("LAST_INCLUDED_FRAME" if event.end_pts is not None else None),
                time_base_num=record.time_base.num,
                time_base_den=record.time_base.den,
                confidence=None,
                annotator_certainty="CERTAIN",
                evidence_notes=(
                    "Exact generator schedule verified against output PTS; "
                    "confidence remains null because this is not a calibrated probability."
                ),
                created_at_utc=now,
                updated_at_utc=now,
            )
            target.append(annotation.model_dump(mode="json"))
    write_jsonl(paths.annotations / "synthetic_development_reference.jsonl", development)
    write_jsonl(paths.blind_labels / "synthetic_blind_reference.jsonl", blind)


def _pts_to_seconds(value: int, time_base_num: int, time_base_den: int) -> float:
    return value * time_base_num / time_base_den


def _interval_iou(left: AnnotationRecord, right: AnnotationRecord) -> float:
    if (
        left.start_pts is None
        or left.end_pts is None
        or right.start_pts is None
        or right.end_pts is None
        or left.time_base_den != right.time_base_den
        or left.time_base_num != right.time_base_num
    ):
        return 0.0
    intersection = max(0, min(left.end_pts, right.end_pts) - max(left.start_pts, right.start_pts))
    union = max(left.end_pts, right.end_pts) - min(left.start_pts, right.start_pts)
    return intersection / union if union else 0.0


def _interval_iou_fraction(left: AnnotationRecord, right: AnnotationRecord) -> Fraction | None:
    if (
        left.start_pts is None
        or left.end_pts is None
        or right.start_pts is None
        or right.end_pts is None
        or left.time_base_den != right.time_base_den
        or left.time_base_num != right.time_base_num
    ):
        return None
    intersection = max(0, min(left.end_pts, right.end_pts) - max(left.start_pts, right.start_pts))
    union = max(left.end_pts, right.end_pts) - min(left.start_pts, right.start_pts)
    return Fraction(intersection, union) if union else Fraction(0)


def compare_annotations(
    primary: list[AnnotationRecord],
    secondary: list[AnnotationRecord],
    *,
    hard_tolerance_us: int = 100_000,
    gradual_iou_threshold: float = 0.5,
    accepted_statuses: frozenset[str] = frozenset({"COMPLETE"}),
) -> dict[str, object]:
    primary = [row for row in primary if row.annotation_status in accepted_statuses]
    secondary = [row for row in secondary if row.annotation_status in accepted_statuses]
    by_asset: dict[str, tuple[list[AnnotationRecord], list[AnnotationRecord]]] = {}
    for label in {row.asset_id for row in primary} | {row.asset_id for row in secondary}:
        by_asset[label] = (
            [row for row in primary if row.asset_id == label],
            [row for row in secondary if row.asset_id == label],
        )
    matches: list[dict[str, object]] = []
    disagreements: list[dict[str, object]] = []
    for asset_id, (left_rows, right_rows) in sorted(by_asset.items()):
        categories = sorted(
            {row.boundary_type for row in [*left_rows, *right_rows] if row.boundary_type}
        )
        for category in categories:
            left = sorted(
                (row for row in left_rows if row.boundary_type == category),
                key=lambda row: row.annotation_id,
            )
            right = sorted(
                (row for row in right_rows if row.boundary_type == category),
                key=lambda row: row.annotation_id,
            )
            candidates: list[Candidate] = []
            for left_index, left_row in enumerate(left):
                for right_index, right_row in enumerate(right):
                    if category == "HARD_CUT":
                        if (
                            left_row.boundary_pts is None
                            or right_row.boundary_pts is None
                            or left_row.time_base_num != right_row.time_base_num
                            or left_row.time_base_den != right_row.time_base_den
                        ):
                            continue
                        left_time = Fraction(
                            left_row.boundary_pts * left_row.time_base_num,
                            left_row.time_base_den,
                        )
                        right_time = Fraction(
                            right_row.boundary_pts * right_row.time_base_num,
                            right_row.time_base_den,
                        )
                        error = abs(left_time - right_time)
                        if error <= Fraction(hard_tolerance_us, 1_000_000):
                            candidates.append(Candidate(left_index, right_index, error))
                    else:
                        iou = _interval_iou_fraction(left_row, right_row)
                        if iou is not None and iou >= Fraction(str(gradual_iou_threshold)):
                            candidates.append(Candidate(left_index, right_index, -iou))
            exact_matches = match_candidates(len(left), len(right), candidates)
            used_left = {match.left for match in exact_matches}
            used_right = {match.right for match in exact_matches}
            for exact_match in exact_matches:
                score = (
                    exact_match.cost if category == "HARD_CUT" else Fraction(1) + exact_match.cost
                )
                matches.append(
                    {
                        "asset_id": asset_id,
                        "boundary_type": category,
                        "primary_annotation_id": left[exact_match.left].annotation_id,
                        "secondary_annotation_id": right[exact_match.right].annotation_id,
                        "score": float(score),
                    }
                )
            for index, row in enumerate(left):
                if index not in used_left:
                    disagreements.append(
                        {
                            "type": "PRIMARY_ONLY",
                            "annotation": row.model_dump(mode="json"),
                        }
                    )
            for index, row in enumerate(right):
                if index not in used_right:
                    disagreements.append(
                        {
                            "type": "SECONDARY_ONLY",
                            "annotation": row.model_dump(mode="json"),
                        }
                    )
    comparable = len(matches) + len(disagreements)
    return {
        "schema_version": "coframe.shot-annotation-difference/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "hard_tolerance_us": hard_tolerance_us,
        "gradual_iou_threshold": gradual_iou_threshold,
        "accepted_statuses": sorted(accepted_statuses),
        "complete_primary": len(primary),
        "complete_secondary": len(secondary),
        "matches": matches,
        "disagreements": disagreements,
        "agreement_ratio": (len(matches) / comparable if comparable else None),
        "status": "PASS" if not disagreements else "REVIEW_REQUIRED",
    }


def run_difference_check(
    paths: DatasetPaths,
    *,
    primary_path: Path,
    secondary_path: Path,
    output_path: Path,
    hard_tolerance_us: int = 100_000,
    gradual_iou_threshold: float = 0.5,
) -> dict[str, object]:
    primary = [AnnotationRecord.model_validate(row) for row in read_jsonl(primary_path)]
    secondary = [AnnotationRecord.model_validate(row) for row in read_jsonl(secondary_path)]
    result = compare_annotations(
        primary,
        secondary,
        hard_tolerance_us=hard_tolerance_us,
        gradual_iou_threshold=gradual_iou_threshold,
    )
    write_json(output_path, result)
    return result


def annotation_counts(path: Path) -> dict[str, int]:
    rows = [AnnotationRecord.model_validate(row) for row in read_jsonl(path)]
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[f"status:{row.annotation_status}"] += 1
        if row.boundary_type:
            counts[f"type:{row.boundary_type}"] += 1
    return dict(sorted(counts.items()))
