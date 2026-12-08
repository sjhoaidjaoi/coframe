"""Reference-only reader for versioned supplemental scoring coverage."""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity

from .b1_evaluation import Window
from .b1_matching import Cut
from .supplemental import PARTITIONS, SupplementalDataset

COVERAGE_SCHEMA = "coframe.phase03115-scoring-coverage/v1"
FROZEN_REFERENCE_SCHEMA = "coframe.phase03115-ground-truth/v1"
R1_REFERENCE_SCHEMA = "coframe.phase03115-ground-truth-r1/v1"
COMPLETE = "FULLY_ANNOTATED_INTERVAL"
POSITIVE = "KNOWN_POSITIVE_BOUNDARY"
NEGATIVE = "VERIFIED_NEGATIVE_WINDOW"
UNANNOTATED = "UNANNOTATED_INTERVAL"
UNCERTAIN = "UNCERTAIN_INTERVAL"


def _guard_reference_path(path: Path) -> None:
    if any(
        "blind" in part.lower() for candidate in (path, path.resolve()) for part in candidate.parts
    ):
        raise ValueError("BLIND_REFERENCE_ACCESS_FORBIDDEN")


def read_reference_rows(path: Path) -> list[dict[str, Any]]:
    _guard_reference_path(path)
    try:
        with path.open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream]
    except FileNotFoundError as exc:
        raise ValueError(f"GROUND_TRUTH_MISSING: {path.name}") from exc
    if not rows or any(
        row["schema_version"] not in {FROZEN_REFERENCE_SCHEMA, R1_REFERENCE_SCHEMA} for row in rows
    ):
        raise ValueError("GROUND_TRUTH_SCHEMA_INVALID")
    if len({row["annotation_id"] for row in rows}) != len(rows):
        raise ValueError("GROUND_TRUTH_DUPLICATE_ID")
    return rows


def endpoint_pts(frames: list[FrameIdentity], index: int) -> int:
    if 0 <= index < len(frames):
        return frames[index].pts
    if index == len(frames) and (duration := frames[-1].duration_pts):
        return frames[-1].pts + duration
    raise ValueError("COVERAGE_ENDPOINT_OUTSIDE_EXACT_FRAME_INDEX")


def checked_reference_endpoint(
    row: dict[str, Any], frames: list[FrameIdentity], prefix: str = ""
) -> int:
    index = row[f"{prefix}frame_index"]
    if not isinstance(index, int) or isinstance(index, bool):
        raise ValueError("GROUND_TRUTH_FRAME_INDEX_INVALID")
    first = frames[0]
    pts = endpoint_pts(frames, index)
    expected_us = ticks_to_us(pts, TimeBase(first.time_base_num, first.time_base_den))
    if index < len(frames):
        expected_us = frames[index].source_time_us
    if (
        (row["time_base_num"], row["time_base_den"]) != (first.time_base_num, first.time_base_den)
        or row[f"{prefix}pts"] != pts
        or row[f"{prefix}source_time_us"] != expected_us
        or row["source_sha256"] != first.source_sha256
    ):
        raise ValueError("GROUND_TRUTH_EXACT_FRAME_MISMATCH")
    return index


def union_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for begin, end in sorted(intervals):
        if merged and begin <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((begin, end))
    return merged


@dataclass(frozen=True, slots=True)
class AssetCoverage:
    cuts: list[Cut]
    complete: list[Window]
    negative: list[Window]
    unannotated: list[Window]
    uncertain: list[Window]
    source_group: str


class SupplementalScoringDataset:
    def __init__(
        self, media: SupplementalDataset, reference_path: Path, coverage_path: Path
    ) -> None:
        self.media = media
        annotations = read_reference_rows(reference_path)
        self.annotations: dict[str, dict[str, dict[str, Any]]] = {
            asset_id: {} for asset_id in media.assets
        }
        for row in annotations:
            asset_id = row["asset_id"]
            if (
                asset_id not in media.assets
                or row["dataset_partition"] != media.assets[asset_id]["partition"]
            ):
                raise ValueError("GROUND_TRUTH_OUTSIDE_VALIDATION_ASSETS")
            self.annotations[asset_id][row["annotation_id"]] = row
        _guard_reference_path(coverage_path)
        try:
            with coverage_path.open(encoding="utf-8") as stream:
                manifest = json.load(stream)
        except FileNotFoundError as exc:
            raise ValueError(f"SCORING_COVERAGE_MISSING: {coverage_path.name}") from exc
        self.rows = {row["asset_id"]: row for row in manifest["assets"]}
        if (
            manifest["schema_version"] != COVERAGE_SCHEMA
            or manifest["dataset_manifest_sha256"] != media.manifest_sha256
            or manifest["corrected_reference_sha256"] != sha256_file(reference_path)
            or len(self.rows) != len(manifest["assets"])
            or self.rows.keys() != media.assets.keys()
        ):
            raise ValueError("SCORING_COVERAGE_ASSET_SET_MISMATCH")
        self.manifest = manifest

    def partition(
        self, partition: str
    ) -> tuple[dict[str, AssetCoverage], dict[str, list[FrameIdentity]]]:
        if partition not in PARTITIONS:
            raise ValueError("SCORING_PARTITION_INVALID")
        frames = {
            asset_id: self.media.frames(asset_id) for asset_id in self.media.select(partition)
        }
        return {
            asset_id: self._asset(asset_id, index) for asset_id, index in frames.items()
        }, frames

    def _asset(self, asset_id: str, frames: list[FrameIdentity]) -> AssetCoverage:
        row = self.rows[asset_id]
        source = self.media.assets[asset_id]
        if any(
            row[key] != source[key]
            for key in ("partition", "local_sha256", "frame_index_sha256", "frame_count")
        ):
            raise ValueError("SCORING_COVERAGE_ASSET_IDENTITY_MISMATCH")
        first = frames[0]
        base = Fraction(first.time_base_num, first.time_base_den)
        cuts: list[Cut] = []
        windows: dict[str, list[Window]] = {
            kind: [] for kind in (COMPLETE, NEGATIVE, UNANNOTATED, UNCERTAIN)
        }
        annotation_ids = set()
        covered: list[tuple[int, int]] = []
        exclusive: list[tuple[int, int]] = []
        for entry in row["coverage"]:
            kind = entry["kind"]
            begin = entry["start_frame_index"]
            if endpoint_pts(frames, begin) != entry["start_pts"]:
                raise ValueError("SCORING_COVERAGE_START_MISMATCH")
            reference_id = entry.get("annotation_id")
            reference = None
            if reference_id is not None:
                reference = self.annotations[asset_id][reference_id]
                if (
                    reference_id in annotation_ids
                    or checked_reference_endpoint(reference, frames) != begin
                    or reference["annotation_source"] != entry["evidence_source"]
                ):
                    raise ValueError("SCORING_COVERAGE_REFERENCE_MISMATCH")
                annotation_ids.add(reference_id)
            if kind == POSITIVE:
                if (
                    reference is None
                    or reference["boundary_type"] != "HARD_CUT"
                    or not 0 < begin < len(frames)
                ):
                    raise ValueError("SCORING_POSITIVE_INVALID")
                cuts.append(Cut(reference["annotation_id"], frames[begin].source_time))
                continue
            end = entry["end_frame_index_exclusive"]
            end_pts = endpoint_pts(frames, end)
            if end <= begin or end_pts != entry["end_pts_exclusive"]:
                raise ValueError("SCORING_COVERAGE_END_MISMATCH")
            if kind == NEGATIVE:
                if (
                    reference is None
                    or reference["boundary_type"] == "HARD_CUT"
                    or checked_reference_endpoint(reference, frames, "end_") != end
                    or entry["category"] != reference["boundary_type"]
                ):
                    raise ValueError("SCORING_NEGATIVE_REFERENCE_INVALID")
            elif reference is not None:
                raise ValueError("SCORING_UNEXPECTED_REFERENCE")
            windows[kind].append(
                Window(entry.get("category", kind), entry["start_pts"] * base, end_pts * base)
            )
            covered.append((begin, end))
            if kind != NEGATIVE:
                exclusive.append((begin, end))
        if annotation_ids != self.annotations[asset_id].keys():
            raise ValueError("SCORING_OMITTED_REFERENCE")
        if union_intervals(covered) != [(0, len(frames))]:
            raise ValueError("SCORING_COVERAGE_HAS_UNDECLARED_GAP")
        ordered = sorted(exclusive)
        if any(end > next_begin for (_, end), (next_begin, _) in pairwise(ordered)):
            raise ValueError("SCORING_BASE_COVERAGES_OVERLAP")
        for window in windows[NEGATIVE]:
            if any(
                window.begin < other.end and other.begin < window.end
                for other in [*windows[UNCERTAIN], *windows[UNANNOTATED]]
            ) or any(window.covers(cut.time) for cut in cuts):
                raise ValueError("SCORING_NEGATIVE_CONTRADICTS_OTHER_EVIDENCE")
        if any(window.covers(cut.time) for cut in cuts for window in windows[UNCERTAIN]):
            raise ValueError("SCORING_POSITIVE_CONTRADICTS_UNCERTAIN_INTERVAL")
        return AssetCoverage(
            cuts,
            windows[COMPLETE],
            windows[NEGATIVE],
            windows[UNANNOTATED],
            windows[UNCERTAIN],
            row["source_group"],
        )
