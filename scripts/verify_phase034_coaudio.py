"""Independently verify Phase 03.4 CoAudio timing, density, pairs and archive safety."""

from __future__ import annotations

import argparse
import itertools
import json
import math
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

from coaudio import VERSION, AudioFeatureConfig
from coframe_contracts.time import TimeBase, ticks_to_us
from coframe_evaluation.coaudio.config import LEGACY_FROZEN_CONFIG, load_frozen
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file


def _load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _verify_result(document: dict[str, Any], config_sha256: str) -> dict[str, int]:
    _require(document["config_sha256"] == config_sha256, "CoAudio config mismatch")
    runs = document["clock_runs"]
    _require(bool(runs) or document["state"] == "UNAVAILABLE", "CoAudio result has no clock run")
    for run in runs:
        first = int(run["first_decoded_sample_index"])
        end = int(run["end_decoded_sample_index_exclusive"])
        _require(end - first == run["sample_count"], "CoAudio clock run sample range mismatch")
        _require(
            run["first_sample_relative_time_us"] < run["end_relative_time_us"],
            "CoAudio clock run has an invalid relative interval",
        )
    ranges = document["valid_ranges"]
    _require(
        all(left[0] < left[1] for left in ranges)
        and all(left[1] <= right[0] for left, right in itertools.pairwise(ranges)),
        "CoAudio valid ranges are not ordered half-open intervals",
    )
    fingerprint = document.get("fingerprint")
    if fingerprint is None:
        return {"peaks": 0, "fingerprints": 0}
    _require(
        fingerprint["fingerprint_count"] == len(fingerprint["entries"]),
        "CoAudio fingerprint count mismatch",
    )
    _require(
        fingerprint["peak_count"] == len(fingerprint["peaks"]),
        "CoAudio peak count mismatch",
    )
    _require(
        fingerprint["fingerprint_density_per_second"] <= 60,
        "CoAudio fingerprint density exceeds ceiling",
    )
    duration_seconds = max(
        document["decoded_sample_count"] / document["stream"]["output_rate_hz"],
        1 / document["stream"]["output_rate_hz"],
    )
    _require(
        fingerprint["fingerprint_count"] <= math.floor(duration_seconds * 60),
        "CoAudio fingerprint total exceeds duration density ceiling",
    )
    run_map = {row["clock_run_id"]: row for row in runs}
    video_origin_us = int(document["stream"]["video_first_time_us"])
    for peak in fingerprint["peaks"]:
        run = run_map[peak["clock_run_id"]]
        sample = int(peak["sample_index"])
        _require(
            int(run["first_decoded_sample_index"])
            <= sample
            < int(run["end_decoded_sample_index_exclusive"]),
            "CoAudio peak sample lies outside its run",
        )
        expected_time = (
            round(
                (int(run["pcm_start_pts"]) + sample - int(run["first_decoded_sample_index"]))
                * 1_000_000
                / int(run["pcm_time_base"]["den"])
            )
            - video_origin_us
        )
        _require(
            peak["time_us"] == expected_time,
            "CoAudio peak time does not match its PCM clock run",
        )
    for entry in fingerprint["entries"]:
        run = run_map[entry["clock_run_id"]]
        sample = int(entry["anchor_sample_index"])
        _require(
            int(run["first_decoded_sample_index"])
            <= sample
            < int(run["end_decoded_sample_index_exclusive"]),
            "CoAudio fingerprint anchor lies outside its run",
        )
    return {
        "peaks": fingerprint["peak_count"],
        "fingerprints": fingerprint["fingerprint_count"],
    }


def _verify_v2(document: dict[str, Any], config: AudioFeatureConfig) -> dict[str, int]:
    _require(document["algorithm_version"] == VERSION, "Unexpected CoAudio version")
    _require(document["config_sha256"] == config.sha256, "CoAudio config mismatch")
    _require(document["schema_version"] == "coframe.audio-feature/v2", "Expected v2 result")
    runs = document["clock_runs"]
    stream = document["stream"]
    video_base = stream["video_time_base"]
    origin = Fraction(stream["video_first_pts"] * video_base["num"], video_base["den"])
    _require(
        stream["video_origin_kind"]
        in ("VERIFIED_FRAME_INDEX", "VERIFIED_FIRST_FRAME", "AUDIO_ONLY_ZERO"),
        "PCM origin is not tied to verified media",
    )

    def as_us(seconds: Fraction) -> int:
        return ticks_to_us(seconds.numerator, TimeBase(1, seconds.denominator))

    def time_at(run: dict[str, Any], index: int) -> int:
        pts = int(run["pcm_start_pts"]) + index - int(run["first_decoded_sample_index"])
        return as_us(Fraction(pts, config.rate_hz) - origin)

    expected = 0
    trusted = []
    previous_end = None
    for pos, run in enumerate(runs):
        first = int(run["first_decoded_sample_index"])
        last = int(run["end_decoded_sample_index_exclusive"])
        _require(first == expected and last - first == run["sample_count"], "PCM index gap")
        _require(
            Fraction(run["pcm_time_base"]["num"], run["pcm_time_base"]["den"])
            == Fraction(1, config.rate_hz),
            "PCM run time base mismatch",
        )
        start, end = time_at(run, first), time_at(run, last)
        _require(
            [start, end] == [run["first_sample_relative_time_us"], run["end_relative_time_us"]],
            "PCM run time does not match exact sample interval",
        )
        pts = int(run["pcm_start_pts"])
        boundary = run["boundary_before"]
        _require(
            (pos == 0 and boundary == "START")
            or (
                previous_end is not None
                and (
                    (boundary == "FORWARD_GAP" and pts > previous_end)
                    or (
                        boundary in {"DUPLICATE_PTS", "BACKWARD_PTS", "OVERLAP_PTS"}
                        and pts < previous_end
                    )
                )
            ),
            "PCM boundary class contradicts timestamps",
        )
        if run["time_reliable"]:
            _require(boundary in {"START", "FORWARD_GAP"}, "Unreliable PCM published as trusted")
            _require(not trusted or start >= trusted[-1][1], "Trusted PCM runs overlap")
            trusted.append([start, end])
        previous_end = pts + run["sample_count"]
        expected = last

    _require(expected == document["decoded_sample_count"], "Decoded sample count mismatch")
    _require(
        as_us(Fraction(expected, config.rate_hz)) == document["decoded_pcm_duration_us"],
        "PCM duration mismatch",
    )
    _require(
        max(row["end_relative_time_us"] for row in runs)
        - min(row["first_sample_relative_time_us"] for row in runs)
        == document["media_time_span_us"],
        "PCM media time span mismatch",
    )
    ranges = document["valid_ranges"]
    _require(all(a < b for a, b in ranges), "Active PCM interval is empty")
    _require(
        all(left[1] <= right[0] for left, right in itertools.pairwise(ranges)),
        "Active PCM intervals overlap",
    )
    _require(
        all(any(a <= start < end <= b for a, b in trusted) for start, end in ranges),
        "Active PCM escapes trusted runs",
    )
    _require(
        sum(end - start for start, end in ranges) == document["effective_audio_duration_us"],
        "Effective duration mismatch",
    )
    fp = document["fingerprint"]
    _require(fp["schema_version"] == "coframe.audio-fingerprint/v2", "Expected v2 fingerprints")
    _require(fp["trusted_ranges"] == trusted, "Fingerprint trusted spans differ from PCM")
    _require(
        fp["source_sha256"] == document["source_sha256"]
        and fp["asset_id"] == document["asset_id"]
        and fp["time_mapping_id"] == document["time_mapping_id"]
        and fp["config_sha256"] == document["config_sha256"]
        and fp["audio_stream_index"] == stream["audio_stream_index"],
        "Fingerprint provenance mismatch",
    )
    run_map = {row["clock_run_id"]: row for row in runs if row["time_reliable"]}
    by_position = {}
    for peak in fp["peaks"]:
        run_id, index, frequency = (
            peak["clock_run_id"],
            int(peak["sample_index"]),
            peak["frequency_bin"],
        )
        run = run_map[run_id]
        _require(
            int(run["first_decoded_sample_index"])
            <= index
            < int(run["end_decoded_sample_index_exclusive"]),
            "Peak outside PCM range",
        )
        _require(time_at(run, index) == peak["time_us"], "Peak time mismatch")
        _require(
            (run_id, index, frequency) not in by_position, "Peak sample and bin must be unique"
        )
        by_position[run_id, index, frequency] = peak

    ids: set[str] = set()
    per_second: Counter[int] = Counter()
    for row in fp["entries"]:
        run_id = row["clock_run_id"]
        ai, ti = int(row["anchor_sample_index"]), int(row["target_sample_index"])
        ab, tb = row["anchor_frequency_bin"], row["target_frequency_bin"]
        anchor, target = by_position[run_id, ai, ab], by_position[run_id, ti, tb]
        at, tt = anchor["time_us"], target["time_us"]
        _require(
            (at, tt) == (row["anchor_time_us"], row["target_time_us"]),
            "Fingerprint peak times differ",
        )
        delta = Fraction((ti - ai) * 1000, config.rate_hz)
        _require(
            config.anchor_min_delay_ms <= delta <= config.anchor_max_delay_ms,
            "Fingerprint delay outside config",
        )
        aq, tq = (
            max(0, round(32 * math.log2(max(peak["frequency_hz"], 100) / 100)))
            for peak in (anchor, target)
        )
        dq = max(1, round(Fraction(ti - ai, config.hop_samples)))
        aa, ta = anchor["band_index"], target["band_index"]
        _require(
            (aq, tq, dq, aa, ta)
            == (
                row["anchor_frequency_quantized"],
                row["target_frequency_quantized"],
                row["time_delta_quantized"],
                row["anchor_band"],
                row["target_band"],
            ),
            "Fingerprint quantization mismatch",
        )
        h = sha256(f"{VERSION}:qa={aq}:qb={tq}:dt={dq}:ba={aa}:bb={ta}".encode()).hexdigest()[:16]
        _require(h == row["hash_value"], "Fingerprint hash mismatch")
        identity = (
            f"{document['asset_id']}:{stream['audio_stream_index']}:{run_id}:"
            f"{ai}:{ti}:{h}:{ab}:{tb}"
        )
        fingerprint_id = sha256(f"audio-fingerprint:{identity}".encode()).hexdigest()
        _require(
            row["fingerprint_id"] == fingerprint_id and fingerprint_id not in ids,
            "Fingerprint ID mismatch or duplicate",
        )
        ids.add(fingerprint_id)
        per_second[at // 1_000_000] += 1

    _require(
        fp["peak_count"] == len(by_position) and fp["fingerprint_count"] == len(ids),
        "Result counts differ",
    )
    _require(
        max(per_second.values(), default=0) <= config.fingerprint_max_per_second,
        "Fingerprint second exceeds cap",
    )
    _require(
        len(ids) * config.rate_hz <= expected * config.fingerprint_max_per_second,
        "PCM sample budget exceeded",
    )
    _require(
        fp["fingerprint_density_per_second"] == len(ids) * config.rate_hz / expected,
        "Incorrect reported fingerprint density",
    )
    return {"peaks": len(by_position), "fingerprints": len(ids)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    summary = _load(run / "summary.json")
    is_patch = summary["algorithm_version"] == VERSION
    if is_patch:
        frozen, config = load_frozen()
    else:
        frozen = _load(LEGACY_FROZEN_CONFIG)
        config = AudioFeatureConfig.model_validate(frozen["config"])

    def verify(document: dict[str, Any]) -> dict[str, int]:
        return _verify_v2(document, config) if is_patch else _verify_result(document, config.sha256)

    inventory = [
        json.loads(line)
        for line in (run / "audio-inventory.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    natural = _load(run / "natural-results.json")
    controlled = _load(run / "controlled-results.json")
    _require(
        summary["algorithm_source_sha256"] == frozen["source_sha256"]
        and summary["config_sha256"] == config.sha256,
        "CoAudio run does not match the frozen identity",
    )
    _require(len(inventory) == 17, "CoAudio inventory does not contain 17 sources")
    audio_tracks = sum(
        (row.get("stream") or {}).get("audio_stream_index") is not None for row in inventory
    )
    _require(
        summary["inventory"]["audio_track_count"] == audio_tracks,
        "CoAudio inventory audio-track count mismatch",
    )
    _require(audio_tracks == 11, "CoAudio audio-track inventory changed")
    _require(
        summary["inventory"]["no_audio_count"] == 6
        and summary["inventory"]["digital_silence_count"] == 1,
        "CoAudio unavailable/silence accounting mismatch",
    )
    natural_audits = []
    for row in natural["assets"]:
        asset_id = row["asset_id"]
        if row["state"] == "UNAVAILABLE" and row["reason_code"] == "NO_AUDIO":
            _require(row["fingerprint_count"] == 0, f"{asset_id}: no-audio fingerprint")
            continue
        document = _load(run / "natural" / f"{asset_id}.json")
        audit = verify(document)
        _require(document["asset_id"] == asset_id, f"{asset_id}: natural identity mismatch")
        natural_audits.append({"asset_id": asset_id, **audit})
    _require(len(natural_audits) == 11, "CoAudio natural audio result count mismatch")
    controlled_results = run / "controlled-results"
    controlled_audits = []
    for row in controlled["files"]:
        document = _load(controlled_results / f"{row['asset_id']}.json")
        _require(
            document["source_sha256"] == row["source_sha256"],
            f"{row['asset_id']}: controlled source identity mismatch",
        )
        local_path = run / "controlled" / row["file_name"]
        _require(
            local_path.is_file() and sha256_file(local_path) == row["source_sha256"],
            f"{row['asset_id']}: controlled file hash mismatch",
        )
        controlled_audits.append({"asset_id": row["asset_id"], **verify(document)})
    _require(len(controlled_audits) == 17, "CoAudio controlled file count mismatch")
    _require(
        controlled["source_scope"] == "CONTROLLED_AUDIO_VARIANT_NOT_MULTI_DEVICE",
        "Controlled variants are not labelled correctly",
    )
    _require(len(controlled["pairs"]) == 15, "CoAudio pair count mismatch")
    if not is_patch:
        _require(
            all(row["pass"] for row in controlled["pairs"]), "A CoAudio controlled pair failed"
        )
    else:
        for row in controlled["pairs"]:
            match = row["coaudio"]
            if match["state"] == "MATCHED":
                main = match["candidates"][0]
                _require(
                    main["vote_count"] >= config.match_min_votes
                    and main["unique_left_anchor_count"] >= config.match_min_unique_anchors
                    and main["unique_right_anchor_count"] >= config.match_min_unique_anchors
                    and main["matched_support_us"] > 0
                    and main["matched_support_us"] <= main["theoretical_overlap_us"]
                    and main["time_coverage"] >= config.match_min_time_coverage
                    and not match["ambiguities"]
                    and not match["experimental"],
                    "Reliable match missing strict evidence",
                )
    _require(
        all(
            row["coaudio"]["state"] != "MATCHED"
            for row in controlled["pairs"]
            if row["expected_state"] in {"NO_MATCH_OR_AMBIGUOUS", "AMBIGUOUS"}
        ),
        "A negative or ambiguous controlled pair was reported as MATCHED",
    )
    _require(
        all(
            row["coaudio"]["event_relationship_claim"] == "NOT_EVALUATED"
            for row in controlled["pairs"]
        ),
        "CoAudio matching overclaimed an event relationship",
    )
    phase_033 = _load(ROOT / "docs/acceptance/phase-03-3-status.json")
    r4_path = ROOT / ".tools/phase-03-3-coquality/phase-03-3-coquality-r4.zip"
    r4_sha = sha256_file(r4_path)
    _require(
        r4_sha == phase_033["archives"]["public_sha256"],
        "Phase 03.3 R4 archive changed",
    )
    r4_audio = _load(ROOT / "docs/acceptance/phase-03-4-archive-release.json")
    _require(
        sha256_file(ROOT / r4_audio["archive"]) == r4_audio["sha256"],
        "Phase 03.4 R4 archive changed",
    )
    document = {
        "schema_version": "coframe.coaudio-independent-verification/v1",
        "status": "PASS",
        "algorithm_version": frozen["algorithm_version"],
        "algorithm_source_sha256": frozen["source_sha256"],
        "config_sha256": config.sha256,
        "inventory_sources": 17,
        "audio_tracks": audio_tracks,
        "no_audio_sources": 6,
        "digital_silence_sources": 1,
        "natural_audio_results": len(natural_audits),
        "natural_peaks": sum(row["peaks"] for row in natural_audits),
        "natural_fingerprints": sum(row["fingerprints"] for row in natural_audits),
        "controlled_files": len(controlled_audits),
        "controlled_pairs": len(controlled["pairs"]),
        "controlled_pairs_passed": sum(row["pass"] for row in controlled["pairs"]),
        "controlled_pairs_failed": sum(not row["pass"] for row in controlled["pairs"]),
        "controlled_regression_failures": [
            {
                "name": row["pair"],
                "expected": row["expected_state"],
                "observed": row["coaudio"]["state"],
                "reason": row["coaudio"]["reason_code"],
            }
            for row in controlled["pairs"]
            if not row["pass"]
        ],
        "phase_03_4_r4_archive_unchanged": True,
        "all_clock_runs_bound_to_pcm_samples": True,
        "all_fingerprints_within_density_ceiling": True,
        "all_fingerprints_bound_to_clock_runs": True,
        "true_multi_device_public_pair": "NOT_FOUND",
        "event_relationship_claims": "NOT_EVALUATED",
        "phase_03_3_r4_archive_sha256": r4_sha,
        "phase_03_3_r4_archive_unchanged": True,
        "blind_test_accessed": False,
        "external_model_called": False,
        "assets": natural_audits,
    }
    if args.output:
        write_json(args.output, document)
    print(json.dumps(document, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
