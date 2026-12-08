"""Build versioned R1 coverage and reference records without writing original assets."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from typing import Any

from build_phase03115_dataset import ROOT, SYNTHETIC_SPECS

from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.shot_baselines.supplemental import SupplementalDataset
from coframe_evaluation.shot_baselines.supplemental_scoring import (
    COMPLETE,
    COVERAGE_SCHEMA,
    NEGATIVE,
    POSITIVE,
    R1_REFERENCE_SCHEMA,
    UNANNOTATED,
    UNCERTAIN,
    checked_reference_endpoint,
    endpoint_pts,
    read_reference_rows,
    union_intervals,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity

EVIDENCE = ROOT / ".tools/phase-03-1-1-5-r1-acceptance"
REFERENCE_NAME = "corrected-ground-truth-manifest.jsonl"
COVERAGE_NAME = "scoring-coverage-manifest.json"

# Adjacent-frames review on derivative and source, localized by exact ordinal/PTS.
# The inherited changes are outside the frozen construction-defined target.
INHERITED = (
    ("hard-cut-mixed", 231, "pub-commons-fish-market", 651, None),
    ("similar-scene-cut", 14, "pub-commons-bangkok-night-market", 812, "bangkok-cut-07"),
    ("similar-scene-cut", 171, "pub-commons-fish-market", 651, None),
    ("occlusion-negative", 50, "pub-commons-bangkok-night-market", 1792, None),
    ("wipe-negative", 51, "pub-usnavy-umgc-commencement", 111, "umgc-cut-02"),
)
NEGATIVE_SEGMENTS = {
    "syn03115-flash-negative": ("FLASH", ((0, 120),)),
    "syn03115-occlusion-negative": ("OCCLUSION_SCENARIO", ((0, 50), (51, 120))),
}


def _span(
    frames: list[FrameIdentity], kind: str, begin: int, end: int, **evidence: Any
) -> dict[str, Any]:
    return {
        "kind": kind,
        "start_frame_index": begin,
        "start_pts": endpoint_pts(frames, begin),
        "end_frame_index_exclusive": end,
        "end_pts_exclusive": endpoint_pts(frames, end),
        **evidence,
    }


def _gaps(intervals: list[tuple[int, int]], frame_count: int) -> list[tuple[int, int]]:
    starts = [0, *(end for _, end in intervals)]
    ends = [*(begin for begin, _ in intervals), frame_count]
    return [(begin, end) for begin, end in zip(starts, ends, strict=True) if begin < end]


def _provenance(media: SupplementalDataset) -> tuple[dict[str, str], dict[str, Any]]:
    build_specs = {spec["asset_id"]: spec for spec in SYNTHETIC_SPECS}
    licenses = read_json(media.root / "license_manifest.json")
    license_parents = {
        row["asset_id"]: row["source_assets"] for row in licenses["synthetic_derivatives"]
    }
    groups = {key: {key} for key in media.assets}

    def connect(keys: list[str]) -> None:
        connected = set().union(*(groups[key] for key in keys))
        for key in connected:
            groups[key] = connected

    known_originals: dict[tuple[str, str], str] = {}
    public_ids = media.select("supplemental_validation")
    for key in public_ids:
        source = media.sources[key]
        if source["rights_status"] != "ACCEPTED":
            raise ValueError("SOURCE_PROVENANCE_NOT_AUTHORIZED")
        for field in ("source_url", "source_sha256", "source_group"):
            value = source[field]
            previous = known_originals.setdefault((field, value), key)
            connect([key, previous])
    rows = []
    for key, spec in build_specs.items():
        parents = [parent for parent, _, _ in spec["segments"]]
        if parents != license_parents[key] or media.sources[key]["source_url"] != [
            media.sources[parent]["source_url"] for parent in parents
        ]:
            raise ValueError("SOURCE_PROVENANCE_DERIVATION_MISMATCH")
        connect([key, *parents])
        rows.append(
            {
                "asset_id": key,
                "source_assets": sorted(set(parents)),
                "segments": [
                    {"source_asset_id": parent, "seek_seconds": start, "duration_seconds": duration}
                    for parent, start, duration in spec["segments"]
                ],
                "filter": spec["filter"],
                "inserted_hard_cut_frames": spec["hard_cuts"],
            }
        )
    identifiers = {key: f"source:{min(groups[key].intersection(public_ids))}" for key in groups}
    for row in rows:
        row["dependency_group"] = identifiers[row["asset_id"]]
    return identifiers, {
        "schema_version": "coframe.phase03115-r1-source-provenance/v1",
        "grouping_rule": "Connected components of shared public originals or derivative parents.",
        "aggregation_rule": "Asset-level micro counts per partition. Shared sources are grouped.",
        "public_sources": [
            {**media.sources[key], "dependency_group": identifiers[key]} for key in public_ids
        ],
        "derivatives": rows,
        "dependency_groups": {
            group: {
                "public_originals": sorted(key for key in public_ids if identifiers[key] == group),
                "assets": sorted(key for key in groups if identifiers[key] == group),
            }
            for group in sorted(set(identifiers.values()))
        },
        "screened_not_adopted": [
            row for row in media.sources.values() if row["rights_status"] == "SCREENED_NOT_ADOPTED"
        ],
    }


def main() -> int:
    media = SupplementalDataset(ROOT)
    indexes = {key: media.frames(key) for key in media.assets}
    frozen = media.root / "ground_truth_manifest.jsonl"
    references = read_reference_rows(frozen)
    by_annotation = {row["annotation_id"]: row for row in references}
    groups, provenance = _provenance(media)
    construction = read_json(EVIDENCE / "synthetic-construction-replay.json")
    if {row["asset_id"] for row in construction} != set(
        media.select("synthetic_validation")
    ) or any(
        not row["byte_identical"]
        or row["rerendered_sha256"] != media.assets[row["asset_id"]]["local_sha256"]
        for row in construction
    ):
        raise ValueError("SYNTHETIC_CONSTRUCTION_REPLAY_NOT_VERIFIED")
    uncertainty: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for name, ordinal, parent, source_ordinal, existing in INHERITED:
        key = f"syn03115-{name}"
        frames = indexes[key]
        parent_frames = indexes[parent]
        if existing and (
            by_annotation[existing]["asset_id"] != parent
            or checked_reference_endpoint(by_annotation[existing], parent_frames) != source_ordinal
        ):
            raise ValueError("INHERITED_SOURCE_REFERENCE_MISMATCH")
        uncertainty[key].append(
            _span(
                frames,
                UNCERTAIN,
                ordinal,
                ordinal + 1,
                evidence_source="R1_DERIVATIVE_SOURCE_CORRESPONDENCE",
                reason="INHERITED_SOURCE_DISCONTINUITY_OUTSIDE_FROZEN_CONSTRUCTION_REFERENCE",
                source_asset_id=parent,
                adjacent_source_frames=[
                    frame.model_dump(mode="json")
                    for frame in parent_frames[source_ordinal - 1 : source_ordinal + 1]
                ],
                existing_source_annotation_id=existing,
                adjacent_frame_evidence="synthetic-source-frame-verification.json",
            )
        )
    for key, (category, spans) in NEGATIVE_SEGMENTS.items():
        frames = indexes[key]
        if len(frames) != 120 or any(
            frame.source_time != Fraction(i, 30) for i, frame in enumerate(frames)
        ):
            raise ValueError("SYNTHETIC_NEGATIVE_FRAME_CADENCE_MISMATCH")
        for begin, end in spans:
            first = frames[begin]
            end_pts = endpoint_pts(frames, end)
            references.append(
                {
                    "schema_version": R1_REFERENCE_SCHEMA,
                    "annotation_id": f"{key}-r1-no-cut-{begin}-{end}",
                    "asset_id": key,
                    "source_sha256": first.source_sha256,
                    "dataset_partition": "synthetic_validation",
                    "boundary_type": category,
                    "frame_index": begin,
                    "pts": first.pts,
                    "source_time_us": first.source_time_us,
                    "time_base_num": first.time_base_num,
                    "time_base_den": first.time_base_den,
                    "end_frame_index": end,
                    "end_pts": end_pts,
                    "end_source_time_us": ticks_to_us(
                        end_pts, TimeBase(first.time_base_num, first.time_base_den)
                    ),
                    "annotation_source": "SYNTHETIC_CONSTRUCTION_VERIFIED_R1",
                    "annotation_confidence": "REPLAY_AND_EXACT_FRAME_INDEX",
                    "annotation_status": "CONFIRMED_CONSTRUCTION_NEGATIVE_WINDOW",
                    "evidence": ["synthetic-construction-replay.json", "source-provenance.json"],
                    "review_note": (
                        "Continuous source region without an inserted cut. The inherited "
                        "occlusion-clip discontinuity has its own excluded exact frame cell."
                    ),
                }
            )
    coverage = []
    for key, frames in indexes.items():
        source = media.assets[key]
        entries = [*uncertainty[key]]
        negative_ranges = []
        for row in references:
            if row["asset_id"] != key:
                continue
            begin = checked_reference_endpoint(row, frames)
            provenance_fields = {
                "annotation_id": row["annotation_id"],
                "evidence_source": row["annotation_source"],
            }
            if row["boundary_type"] == "HARD_CUT":
                entries.append(
                    {
                        "kind": POSITIVE,
                        "start_frame_index": begin,
                        "start_pts": frames[begin].pts,
                        **provenance_fields,
                    }
                )
            else:
                end = checked_reference_endpoint(row, frames, "end_")
                negative_ranges.append((begin, end))
                entries.append(
                    _span(
                        frames,
                        NEGATIVE,
                        begin,
                        end,
                        category=row["boundary_type"],
                        **provenance_fields,
                    )
                )
        if source["partition"] == "synthetic_validation":
            excluded = [
                (row["start_frame_index"], row["end_frame_index_exclusive"])
                for row in uncertainty[key]
            ]
            entries.extend(
                _span(
                    frames,
                    COMPLETE,
                    begin,
                    end,
                    evidence_source="FROZEN_RECIPE_REPLAY_WITH_SOURCE_DISCONTINUITIES_DECLARED",
                )
                for begin, end in _gaps(union_intervals(excluded), len(frames))
            )
        else:
            entries.extend(
                _span(frames, UNANNOTATED, begin, end, reason="NO_EXHAUSTIVE_ANNOTATION_EVIDENCE")
                for begin, end in _gaps(union_intervals(negative_ranges), len(frames))
            )
        coverage.append(
            {
                **{
                    field: source[field]
                    for field in (
                        "partition",
                        "local_sha256",
                        "frame_index_sha256",
                        "frame_count",
                        "time_base_num",
                        "time_base_den",
                    )
                },
                "asset_id": key,
                "source_group": groups[key],
                "coverage": sorted(
                    entries, key=lambda row: (row["start_frame_index"], row["kind"])
                ),
            }
        )
    write_jsonl(EVIDENCE / REFERENCE_NAME, references)
    write_json(
        EVIDENCE / COVERAGE_NAME,
        {
            "schema_version": COVERAGE_SCHEMA,
            "reference_version": "phase-03-1-1-5-r1",
            "frozen_reference_sha256": sha256_file(frozen),
            "corrected_reference_sha256": sha256_file(EVIDENCE / REFERENCE_NAME),
            "dataset_manifest_sha256": media.manifest_sha256,
            "timestamp_basis": "source PTS, exact rational time base, half-open intervals",
            "natural_label_source": "AI_ASSISTED_PROVISIONAL",
            "assets": coverage,
        },
    )
    write_json(EVIDENCE / "source-provenance.json", provenance)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
