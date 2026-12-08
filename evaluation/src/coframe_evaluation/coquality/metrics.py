"""Objective interval and component metrics for controlled CoQuality runs."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from coquality import CoQualityResult, InvalidInterval


def interval_union(start_end: Iterable[tuple[int, int]]) -> int:
    rows = sorted((start, end) for start, end in start_end if end > start)
    total = 0
    cursor_start: int | None = None
    cursor_end: int | None = None
    for start, end in rows:
        if cursor_start is None:
            cursor_start, cursor_end = start, end
        elif cursor_end is not None and start <= cursor_end:
            cursor_end = max(cursor_end, end)
        else:
            assert cursor_start is not None and cursor_end is not None
            total += cursor_end - cursor_start
            cursor_start, cursor_end = start, end
    if cursor_start is not None and cursor_end is not None:
        total += cursor_end - cursor_start
    return total


def _intersection(left: tuple[int, int], right: tuple[int, int]) -> int:
    return max(0, min(left[1], right[1]) - max(left[0], right[0]))


def match_interval_metrics(
    predicted: list[tuple[int, int]],
    reference: list[tuple[int, int]],
    *,
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    candidates: list[tuple[float, int, int]] = []
    for left_index, left in enumerate(predicted):
        for right_index, right in enumerate(reference):
            intersection = _intersection(left, right)
            union = max(left[1], right[1]) - min(left[0], right[0])
            iou = intersection / union if union else 0.0
            if iou >= iou_threshold:
                candidates.append((iou, left_index, right_index))
    matched_left: set[int] = set()
    matched_right: set[int] = set()
    matched_iou: list[float] = []
    for iou, left_index, right_index in sorted(candidates, reverse=True):
        if left_index in matched_left or right_index in matched_right:
            continue
        matched_left.add(left_index)
        matched_right.add(right_index)
        matched_iou.append(iou)
    true_positive = len(matched_left)
    false_positive = len(predicted) - true_positive
    false_negative = len(reference) - true_positive
    precision = true_positive / len(predicted) if predicted else (1.0 if not reference else 0.0)
    recall = true_positive / len(reference) if reference else (1.0 if not predicted else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "predicted_count": len(predicted),
        "reference_count": len(reference),
        "matched_count": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "mean_matched_iou": (sum(matched_iou) / len(matched_iou) if matched_iou else None),
        "predicted_duration_us": interval_union(predicted),
        "reference_duration_us": interval_union(reference),
    }


def intervals_for_reason(
    intervals: Iterable[InvalidInterval], reason: str
) -> list[tuple[int, int]]:
    return [(row.start_us, row.end_us) for row in intervals if row.reason == reason]


def summarize_quality(result: CoQualityResult) -> dict[str, Any]:
    scores = [
        row.technical_quality_score
        for row in result.windows
        if row.technical_quality_score is not None
    ]
    return {
        "state": result.state,
        "frames_processed": result.frames_processed,
        "window_count": len(result.windows),
        "available_windows": sum(row.state == "AVAILABLE" for row in result.windows),
        "partial_windows": sum(row.state == "PARTIAL" for row in result.windows),
        "unknown_windows": result.unknown_window_count,
        "invalid_interval_count": len(result.invalid_intervals),
        "invalid_union_us": interval_union(
            (row.start_us, row.end_us) for row in result.invalid_intervals
        ),
        "uncertainty_interval_count": len(result.uncertainty_intervals),
        "mean_technical_quality": sum(scores) / len(scores) if scores else None,
        "risk_counts": {
            reason: sum(row.reason == reason for row in result.invalid_intervals)
            for reason in sorted({row.reason for row in result.invalid_intervals})
        },
    }


__all__ = [
    "interval_union",
    "intervals_for_reason",
    "match_interval_metrics",
    "summarize_quality",
]
