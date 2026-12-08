"""Same-person pilot comparison and explicitly reviewed reference exports."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any, Literal, cast

from pydantic import Field

from coframe_evaluation.shot_dataset.annotations import compare_annotations
from coframe_evaluation.shot_dataset.frames import FrameIndexRecord, frame_store_for_assets
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord, BoundaryType, StrictModel
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.pilot import PilotWorkpacket
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource
from coframe_evaluation.shot_dataset.viewer import validate_annotation_frames

PILOT_ASSETS = frozenset(
    {
        "pub-commons-hdr-pq",
        "pub-nasa-artemis-ii-rollout",
        "pub-nasa-twin-rover-home",
    }
)
GRADUAL_TYPES = frozenset({"FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"})
HARD_CUT_TOLERANCE_US = 100_000
WINDOW_IOU_THRESHOLD = 0.5
MAX_PASS_BYTES = 4 * 1024 * 1024


class ReviewDecision(StrictModel):
    item_id: str
    decision: Literal["SELECT", "REJECT", "DEFER"]
    selected_annotation_id: str | None = None
    reason: str = Field(min_length=1, max_length=2000)


class ReviewDecisions(StrictModel):
    schema_version: Literal["coframe.single-annotator-review/v1"]
    comparison_sha256: str
    reviewed_by: Literal["ANNOTATOR_A"]
    reviewed_at_utc: datetime
    decisions: list[ReviewDecision]


@dataclass(frozen=True, slots=True)
class PassData:
    files: list[dict[str, str]]
    content: bytes
    records: list[AnnotationRecord]


def _read_pass(
    files: list[Path],
    packet: PilotWorkpacket,
    frames: dict[str, list[FrameIndexRecord]],
    seen_ids: set[str],
) -> PassData:
    source_files = []
    rows = []
    data_parts: list[bytes] = []
    total = 0
    for path in files:
        with path.open("rb") as stream:
            data = stream.read(MAX_PASS_BYTES + 1)
        total += len(data)
        if total > MAX_PASS_BYTES:
            raise ValueError("Combined annotation input exceeds the 4 MiB pass limit")
        source_files.append(
            {
                "path": str(path.resolve()),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
        for number, line in enumerate(data.decode("utf-8-sig").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = AnnotationRecord.model_validate_json(line)
                packet.validate_row(row, seen_ids)
                validate_annotation_frames(row, frames[row.asset_id])
            except ValueError as exc:
                raise ValueError(f"{packet.pass_id} file {path.name} line {number}: {exc}") from exc
            rows.append(row)
        if data:
            # Keep original bytes for a single input. A merged JSONL has one leading BOM at most.
            merged_part = data.removeprefix(b"\xef\xbb\xbf") if data_parts else data
            data_parts.append(merged_part)
    combined = b"".join(
        part if i == len(data_parts) - 1 or part.endswith(b"\n") else part + b"\n"
        for i, part in enumerate(data_parts)
    )
    return PassData(source_files, combined, rows)


def _family(row: AnnotationRecord) -> str:
    if row.boundary_type == "HARD_CUT":
        return "hard_cut"
    if row.boundary_type in GRADUAL_TYPES:
        return "gradual"
    return "uncertain" if row.boundary_type == "UNCERTAIN" else "negative"


def _comparison_row(row: AnnotationRecord, family: str) -> AnnotationRecord:
    # Match overlapping windows first, then compare the recorded human categories.
    # Record completion and annotator certainty are intentionally preserved.
    kinds: dict[str, BoundaryType] = {
        "hard_cut": "HARD_CUT",
        "gradual": "OTHER_GRADUAL",
        "negative": "CONTINUOUS",
    }
    return row.model_copy(update={"boundary_type": kinds[family]})


def _review_item(
    family: str,
    left: AnnotationRecord | None,
    right: AnnotationRecord | None,
    *,
    score: float | None = None,
    comparison_scope: str = "FORMAL_GROUND_TRUTH",
) -> dict[str, Any]:
    if left is None and right is None:
        raise ValueError("Review item has no recorded annotation")
    row = left if left is not None else cast(AnnotationRecord, right)
    left_id = left.annotation_id if left is not None else ""
    right_id = right.annotation_id if right is not None else ""
    paired = left is not None and right is not None
    offset_us = None
    if family == "hard_cut" and left and right:
        assert left.presentation_time_us is not None and right.presentation_time_us is not None
        offset_us = right.presentation_time_us - left.presentation_time_us
    return {
        "item_id": hashlib.sha256(
            json.dumps([row.asset_id, family, left_id, right_id]).encode("utf-8")
        ).hexdigest(),
        "asset_id": row.asset_id,
        "family": family,
        "comparison_scope": comparison_scope,
        "relation": "MATCH" if paired else "PASS1_ONLY" if left is not None else "PASS2_ONLY",
        "pass1": left.model_dump(mode="json") if left else None,
        "pass2": right.model_dump(mode="json") if right else None,
        "category_agreement": left.boundary_type == right.boundary_type if left and right else None,
        "pass2_minus_pass1_us": offset_us,
        "iou": 1.0 - score if score is not None and family in {"gradual", "negative"} else None,
    }


def _compare_records(
    pass1: list[AnnotationRecord],
    pass2: list[AnnotationRecord],
    *,
    accepted_statuses: frozenset[str],
    comparison_scope: str,
) -> list[dict[str, Any]]:
    left = {row.annotation_id: row for row in pass1}
    right = {row.annotation_id: row for row in pass2}
    items = []
    for family in ("hard_cut", "gradual", "negative"):
        result = compare_annotations(
            [_comparison_row(row, family) for row in pass1 if _family(row) == family],
            [_comparison_row(row, family) for row in pass2 if _family(row) == family],
            hard_tolerance_us=HARD_CUT_TOLERANCE_US,
            gradual_iou_threshold=WINDOW_IOU_THRESHOLD,
            accepted_statuses=accepted_statuses,
        )
        for match in cast(list[dict[str, Any]], result["matches"]):
            items.append(
                _review_item(
                    family,
                    left[match["primary_annotation_id"]],
                    right[match["secondary_annotation_id"]],
                    score=match["score"],
                    comparison_scope=comparison_scope,
                )
            )
        for unmatched in cast(list[dict[str, Any]], result["disagreements"]):
            key = unmatched["annotation"]["annotation_id"]
            items.append(
                _review_item(
                    family,
                    left.get(key),
                    right.get(key),
                    comparison_scope=comparison_scope,
                )
            )
    items.extend(
        _review_item("uncertain", row, None, comparison_scope=comparison_scope)
        for row in pass1
        if _family(row) == "uncertain" and row.annotation_status in accepted_statuses
    )
    items.extend(
        _review_item("uncertain", None, row, comparison_scope=comparison_scope)
        for row in pass2
        if _family(row) == "uncertain" and row.annotation_status in accepted_statuses
    )
    return sorted(items, key=lambda item: (item["asset_id"], item["family"], item["item_id"]))


def compare_passes(
    pass1: list[AnnotationRecord], pass2: list[AnnotationRecord]
) -> list[dict[str, Any]]:
    """Compare only formal observations; unfinished drafts are never promoted."""
    drafts = [row.annotation_id for row in [*pass1, *pass2] if row.annotation_status != "COMPLETE"]
    if drafts:
        raise ValueError(
            "Formal comparison rejects non-COMPLETE observations: " + ", ".join(sorted(drafts))
        )
    return _compare_records(
        pass1,
        pass2,
        accepted_statuses=frozenset({"COMPLETE"}),
        comparison_scope="FORMAL_GROUND_TRUTH",
    )


def compare_draft_passes(
    pass1: list[AnnotationRecord], pass2: list[AnnotationRecord]
) -> list[dict[str, Any]]:
    """Explicitly non-reference comparison for continuing work only."""
    return _compare_records(
        pass1,
        pass2,
        accepted_statuses=frozenset({"IN_PROGRESS", "COMPLETE", "NEEDS_ARBITRATION"}),
        comparison_scope="DRAFT_NOT_GROUND_TRUTH",
    )


def _summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    summaries: dict[str, Any] = {}
    for family in ("hard_cut", "gradual", "negative", "uncertain"):
        subset = [item for item in items if item["family"] == family]
        pairs = [item for item in subset if item["relation"] == "MATCH"]
        primary_only = sum(item["relation"] == "PASS1_ONLY" for item in subset)
        secondary_only = sum(item["relation"] == "PASS2_ONLY" for item in subset)
        metrics: dict[str, Any] = {
            "pass1_count": len(pairs) + primary_only,
            "pass2_count": len(pairs) + secondary_only,
            "matched": len(pairs),
            "pass1_only": primary_only,
            "pass2_only": secondary_only,
            "overlap_ratio": len(pairs) / len(subset) if subset and family != "uncertain" else None,
        }
        if family == "hard_cut":
            errors = [abs(item["pass2_minus_pass1_us"]) / 1000 for item in pairs]
            metrics["absolute_error_ms"] = (
                {"mean": mean(errors), "median": median(errors), "max": max(errors)}
                if errors
                else None
            )
        if family in {"gradual", "negative"}:
            metrics["mean_iou"] = mean(item["iou"] for item in pairs) if pairs else None
            metrics["matched_category_agreement"] = (
                sum(item["category_agreement"] for item in pairs) / len(pairs) if pairs else None
            )
        summaries[family] = metrics
    return summaries


def _apply_review(
    review: ReviewDecisions, fingerprint: str, items: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if review.comparison_sha256 != fingerprint:
        raise ValueError("Human decisions refer to a different comparison")
    offset = review.reviewed_at_utc.utcoffset()
    if offset is None or offset.total_seconds():
        raise ValueError("Human review timestamp must be expressed in UTC")
    queue = {item["item_id"]: item for item in items}
    seen = set()
    resolved = []
    reference = []
    for decision in review.decisions:
        item = queue.get(decision.item_id)
        if item is None or decision.item_id in seen or not decision.reason.strip():
            raise ValueError("Human decision has unknown/duplicate item ID or blank reason")
        seen.add(decision.item_id)
        row = None
        source_pass = None
        if decision.decision == "SELECT":
            for pass_id in ("pass1", "pass2"):
                candidate = item[pass_id]
                if candidate and candidate["annotation_id"] == decision.selected_annotation_id:
                    recorded = AnnotationRecord.model_validate(candidate)
                    if recorded.annotation_status != "COMPLETE":
                        raise ValueError("Formal review cannot select an unfinished draft")
                    if review.reviewed_at_utc < recorded.updated_at_utc:
                        raise ValueError("Review timestamp precedes the source annotation")
                    row = {
                        **candidate,
                        "updated_at_utc": review.reviewed_at_utc.isoformat(),
                    }
                    source_pass = pass_id
            if row is None:
                raise ValueError("Selected annotation does not belong to the human review item")
            if row["boundary_type"] != "UNCERTAIN":
                reference.append(row)
        elif decision.selected_annotation_id is not None:
            raise ValueError("Only SELECT decisions may carry an annotation ID")
        resolved.append(
            {
                **decision.model_dump(mode="json"),
                "asset_id": item["asset_id"],
                "source_pass": source_pass,
                "final_annotation": row,
                "uncertainty_preserved": bool(row and row["boundary_type"] == "UNCERTAIN"),
            }
        )
    return resolved, reference


def run_two_pass_review(
    paths: DatasetPaths,
    *,
    packet1: PilotWorkpacket,
    packet2: PilotWorkpacket,
    pass1_files: list[Path],
    pass2_files: list[Path],
    confirmed: bool,
    decisions: ReviewDecisions | None,
    output: Path,
) -> dict[str, Any]:
    if (
        (packet1.pass_id, packet2.pass_id) != ("PASS1", "PASS2")
        or packet1.annotator_id != "ANNOTATOR_A"
        or packet2.annotator_id != "ANNOTATOR_A"
        or packet1.pilot_id != packet2.pilot_id
        or packet1.frozen_sha256 != packet2.frozen_sha256
        or packet1.verify_assignment(paths) != PILOT_ASSETS
        or packet2.verify_assignment(paths) != PILOT_ASSETS
    ):
        raise ValueError(
            "Both work packets must bind the same A annotator and three frozen train assets"
        )
    resolved_files = [path.resolve() for path in [*pass1_files, *pass2_files]]
    if len(resolved_files) != len(set(resolved_files)):
        raise ValueError("A source JSONL cannot be used more than once across the two passes")
    store = frame_store_for_assets(
        paths, toolchain=MediaToolchain.load(paths.repo_root), asset_ids=set(PILOT_ASSETS)
    )
    frames = {}
    for asset_id, asset in sorted(store.assets.items()):
        VerifiedSource.verify(asset.media_path, asset.source_sha256)
        records = store._validated_cached_records(asset, paths.frame_indexes / f"{asset_id}.jsonl")
        if records is None:
            raise ValueError(f"Cannot verify the existing frame index for {asset_id}")
        frames[asset_id] = records
    seen_ids: set[str] = set()
    first = _read_pass(pass1_files, packet1, frames, seen_ids)
    second = _read_pass(pass2_files, packet2, frames, seen_ids)
    if confirmed and not (first.files and second.files):
        raise ValueError("Coverage confirmation requires both pass files")
    ready = bool(first.files and second.files and confirmed)
    if decisions is not None and not ready:
        raise ValueError("Human review requires both passes and coverage confirmation")
    items = compare_passes(first.records, second.records) if ready else []
    evidence = {"pass1": first.files, "pass2": second.files, "frozen_sha256": packet1.frozen_sha256}
    fingerprint = (
        hashlib.sha256(
            json.dumps(
                {
                    "pass1_sha256": [item["sha256"] for item in first.files],
                    "pass2_sha256": [item["sha256"] for item in second.files],
                    "frozen_sha256": packet1.frozen_sha256,
                    "items": items,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        if ready
        else None
    )
    reviews, reference = (
        _apply_review(decisions, cast(str, fingerprint), items)
        if decisions is not None
        else ([], [])
    )
    adjudicated = bool(
        decisions is not None
        and len(reviews) == len(items)
        and not any(review["decision"] == "DEFER" for review in reviews)
    )
    status = (
        "HUMAN_REVIEW_COMPLETE"
        if adjudicated
        else "PENDING_HUMAN_REVIEW"
        if ready
        else "PENDING_HUMAN_COVERAGE_CONFIRMATION"
        if first.files and second.files
        else "MISSING_PASS2"
        if not second.files
        else "MISSING_PASS1"
    )
    counts = {
        asset: {
            "PASS1": sum(row.asset_id == asset for row in first.records),
            "PASS2": sum(row.asset_id == asset for row in second.records) if second.files else None,
        }
        for asset in sorted(PILOT_ASSETS)
    }
    progress = {
        "status": status,
        "PHASE_03_1_0_STATUS": "PARTIAL",
        "PHASE_03_1_1_STATUS": "NOT_STARTED",
        "INTER_ANNOTATOR_AGREEMENT": "NOT_APPLICABLE",
        "INTRA_ANNOTATOR_CONSISTENCY": "COMPUTED" if ready else "NOT_RUN",
        "annotator_id": "ANNOTATOR_A",
        "all_assets_reviewed_by_same_person_attested": confirmed,
        "imported_records_by_asset": counts,
        "reference_record_count": len(reference) if adjudicated else None,
        "unresolved_uncertain_count": sum(review["uncertainty_preserved"] for review in reviews),
        "owner_phase_acceptance": "PENDING",
    }
    packet1.verify_frozen_files(paths)
    output.mkdir(parents=True, exist_ok=False)
    for name, batch in (("PASS1", first), ("PASS2", second)):
        if batch.files:
            (output / f"ANNOTATOR_A_{name}.jsonl").write_bytes(batch.content)
    write_json(
        output / "intra-annotator-differences.json",
        {
            "schema_version": "coframe.intra-annotator-differences/v1",
            **progress,
            "inputs": evidence,
            "comparison_sha256": fingerprint,
            "method": {
                "hard_cut_tolerance_us": HARD_CUT_TOLERANCE_US,
                "window_iou_threshold": WINDOW_IOU_THRESHOLD,
                "matching": (
                    "exact one-to-one maximum cardinality, then minimum total "
                    "hard-cut error or maximum total gradual IoU"
                ),
            },
            "by_asset": {
                asset: _summarize([item for item in items if item["asset_id"] == asset])
                for asset in sorted(PILOT_ASSETS)
            }
            if ready
            else None,
            "overall": _summarize(items) if ready else None,
            "review_items": items,
        },
    )
    write_json(
        output / "single-annotator-adjudication.json",
        {
            "schema_version": "coframe.single-annotator-adjudication/v1",
            "status": status,
            "comparison_sha256": fingerprint,
            "reviewed_by": decisions.reviewed_by if decisions else None,
            "reviewed_at_utc": decisions.reviewed_at_utc.isoformat() if decisions else None,
            "decisions": reviews,
            "pending_item_ids": sorted(
                {item["item_id"] for item in items}
                - {review["item_id"] for review in reviews if review["decision"] != "DEFER"}
            ),
        },
    )
    if adjudicated:
        write_jsonl(output / "single-annotator-reference.jsonl", reference)
    write_json(output / "progress.json", progress)
    _write_reports(output, progress, counts, items if ready else None)
    return progress


def _write_reports(
    output: Path,
    progress: dict[str, Any],
    counts: dict[str, dict[str, int | None]],
    items: list[dict[str, Any]] | None,
) -> None:
    lines = [
        "# 单人双轮盲标一致性",
        "",
        "两轮均使用同一标注员 ANNOTATOR_A。标注员间一致性不适用。",
        f"当前状态 `{progress['status']}`。"
        f"标注员内一致性 `{progress['INTRA_ANNOTATOR_CONSISTENCY']}`。",
        "",
        "| 素材 | 第一轮已导入记录 | 第二轮已导入记录 |",
        "| --- | ---: | ---: |",
        *(
            f"| {asset} | {values['PASS1']} | "
            f"{values['PASS2'] if values['PASS2'] is not None else '未提交'} |"
            for asset, values in counts.items()
        ),
        "",
        "记录数和人工确认的素材覆盖率分别记录。空类别的一致率为无数据。",
    ]
    if items is not None:
        lines.extend(
            [
                "",
                "| 范围 | 类别 | 匹配 | 仅第一轮 | 仅第二轮 | "
                "重合比 | 平均偏差 ms / IoU | 类别一致率 |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for scope in (*counts, "全部"):
            subset = [item for item in items if scope == "全部" or item["asset_id"] == scope]
            for family, stats in _summarize(subset).items():
                error = stats.get("absolute_error_ms")
                score = error["mean"] if error else stats.get("mean_iou")
                lines.append(
                    f"| {scope} | {family} | {stats['matched']} | {stats['pass1_only']} | "
                    f"{stats['pass2_only']} | {_number(stats['overlap_ratio'])} | "
                    f"{_number(score)} | {_number(stats.get('matched_category_agreement'))} |"
                )
    lines.extend(
        [
            "",
            "硬切容差为 100 ms。区间 IoU 阈值为 0.5。"
            "一对一配对先最大化匹配数, 再优化总误差或总 IoU。"
            "单轮独有项交由人工确认漏标或多标。",
            "不确定项单列复核。配对报告保留原始类别、帧身份和无匹配记录。 "
            "[差异与复核队列](intra-annotator-differences.json)",
        ]
    )
    (output / "intra-annotator-consistency-report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    (output / "phase-03-1-0-final-report.md").write_text(
        "# CoFrame Phase 03.1.0 单人双轮验收记录\n\n"
        f"本轮试点状态 `{progress['status']}`。"
        f"标注员内一致性 `{progress['INTRA_ANNOTATOR_CONSISTENCY']}`。\n\n"
        "正式阶段仍为 PARTIAL。Phase 03.1.1 保持 NOT_STARTED。"
        "负责人验收还需复核输入覆盖、回归证据与三段试点之外的阶段要求。\n\n"
        "同一人的重复标注可衡量复测稳定性。记忆和个人判断偏差可能影响结果。"
        "三段 train 的结果只覆盖试点。\n\n"
        "[一致性报告](intra-annotator-consistency-report.md) · "
        "[单人复核记录](single-annotator-adjudication.json) · [机器进度](progress.json)\n",
        encoding="utf-8",
    )


def _number(value: float | None) -> str:
    return "无数据" if value is None else f"{value:.4f}"
