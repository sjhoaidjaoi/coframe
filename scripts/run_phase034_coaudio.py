"""Run Phase 03.4 CoAudio natural-media inventory and controlled robustness pairs."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import Any

from coaudio import AudioAnalysis, AudioFeatureConfig, CoAudio, match_fingerprints
from coaudio.baselines import (
    energy_correlation_match,
    fixed_threshold_peak_match,
    spectral_feature_match,
)
from coframe_evaluation.coaudio.config import FROZEN_CONFIG, load_frozen
from coframe_evaluation.coaudio.decoder import (
    AudioRights,
    decode_pcm,
    probe_audio,
)
from coframe_evaluation.cokey.dataset import CokeyAsset, authorized_assets
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json, write_jsonl
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

OUTPUT = ROOT / ".tools/phase-03-4-coaudio/run"
LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,wav,flac"


def working_set() -> int | None:
    executable = shutil.which("powershell") or shutil.which("pwsh")
    if executable is None:
        return None
    completed = subprocess.run(  # noqa: S603
        [
            executable,
            "-NoProfile",
            "-Command",
            f"[int64](Get-Process -Id {os.getpid()}).WorkingSet64",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return int(completed.stdout.strip())


def _rights(asset: CokeyAsset) -> AudioRights:
    return AudioRights(
        "ACCEPTED",
        (
            f"file-level-license:{asset.license}:"
            "embedded-audio-track-treated-as-part-of-audiovisual-work"
        ),
    )


def _analyze_asset(
    asset: CokeyAsset,
    tools: MediaToolchain,
    config: AudioFeatureConfig,
) -> tuple[AudioAnalysis | None, dict[str, Any]]:
    summary = asset.asset.index.summary
    probe = probe_audio(
        asset.asset.path,
        asset_id=asset.asset.asset_id,
        source_sha256=summary.source_sha256,
        tools=tools,
        rights=_rights(asset),
        video_first_pts=summary.first_pts,
        video_time_base_num=summary.time_base_num,
        video_time_base_den=summary.time_base_den,
        video_index=asset.asset.index,
        timeout_seconds=120,
    )
    if probe.metadata is None:
        return None, {
            "state": "UNAVAILABLE",
            "reason_code": "NO_AUDIO",
            "audio_stream_index": None,
        }
    with closing(decode_pcm(probe, tools, timeout_seconds=600)) as chunks:
        analysis = CoAudio().run(chunks, probe.metadata, config)
    return analysis, probe.metadata.model_dump(mode="json")


def _generated_analysis(
    path: Path,
    *,
    asset_id: str,
    reference: str,
    tools: MediaToolchain,
    config: AudioFeatureConfig,
) -> AudioAnalysis:
    probe = probe_audio(
        path,
        asset_id=asset_id,
        source_sha256=sha256_file(path),
        tools=tools,
        rights=AudioRights("ACCEPTED", reference),
        video_first_pts=0,
        video_time_base_num=1,
        video_time_base_den=1000,
        timeout_seconds=120,
    )
    if probe.metadata is None:
        raise ValueError(f"Controlled audio has no track: {asset_id}")
    with closing(decode_pcm(probe, tools, timeout_seconds=300)) as chunks:
        return CoAudio().run(chunks, probe.metadata, config)


def _run_ffmpeg(
    tools: MediaToolchain,
    arguments: list[str],
    *,
    timeout_seconds: int = 120,
) -> None:
    completed = tools.run(
        [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            f"{LOCAL_FORMATS},lavfi",
            *arguments,
        ],
        timeout_seconds=timeout_seconds,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Controlled audio generation failed: {completed.stderr[-2000:]}")


def _build_controlled_source(
    asset: CokeyAsset,
    output: Path,
    tools: MediaToolchain,
) -> Path:
    base = output / "base-30s-48k-stereo.wav"
    _run_ffmpeg(
        tools,
        [
            "-ss",
            "2",
            "-t",
            "30",
            "-i",
            str(asset.asset.path),
            "-map",
            "0:1",
            "-vn",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(base),
        ],
    )
    variants: dict[str, list[str]] = {
        "gain-12db.wav": ["-i", str(base), "-af", "volume=-12dB", "-ar", "48000"],
        "offset-plus-3250ms.wav": [
            "-i",
            str(base),
            "-af",
            "adelay=3250|3250",
            "-ar",
            "48000",
        ],
        "eq-band-change.wav": [
            "-i",
            str(base),
            "-af",
            "highpass=f=180,lowpass=f=3500,equalizer=f=1000:t=q:w=1:g=4",
            "-ar",
            "48000",
        ],
        "reverb.wav": [
            "-i",
            str(base),
            "-af",
            "aecho=0.8:0.9:60|120:0.35|0.2",
            "-ar",
            "48000",
        ],
        "speed-1.003.wav": ["-i", str(base), "-af", "atempo=1.003", "-ar", "48000"],
        "resampled-22050-mono.wav": [
            "-i",
            str(base),
            "-ar",
            "22050",
            "-ac",
            "1",
        ],
        "lossy-aac-96k.m4a": [
            "-i",
            str(base),
            "-c:a",
            "aac",
            "-b:a",
            "96k",
        ],
    }
    for name, arguments in variants.items():
        _run_ffmpeg(tools, [*arguments, str(output / name)])
    _run_ffmpeg(
        tools,
        [
            "-i",
            str(base),
            "-af",
            "atrim=start=5,asetpts=PTS-STARTPTS",
            str(output / "trimmed-minus-5000ms.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-i",
            str(base),
            "-filter_complex",
            (
                "[0:a]atrim=start=0:end=10,asetpts=PTS-STARTPTS[a];"
                "[0:a]atrim=start=11,asetpts=PTS-STARTPTS[b];"
                "[a][b]concat=n=2:v=0:a=1[out]"
            ),
            "-map",
            "[out]",
            str(output / "missing-one-second.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-i",
            str(base),
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:amplitude=0.02:sample_rate=48000:duration=30:seed=11",
            "-filter_complex",
            "[1:a]volume=0.20[n];[0:a][n]amix=inputs=2:duration=first:normalize=0[out]",
            "-map",
            "[out]",
            str(output / "additive-pink-noise.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-t",
            "10",
            str(output / "digital-silence.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=white:amplitude=0.05:sample_rate=48000:duration=30:seed=42",
            str(output / "unrelated-noise.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=48000:duration=30",
            "-af",
            "tremolo=f=2:d=0.85",
            str(output / "periodic-mechanical.wav"),
        ],
    )
    _run_ffmpeg(
        tools,
        [
            "-i",
            str(output / "periodic-mechanical.wav"),
            "-af",
            "adelay=500|500",
            str(output / "periodic-mechanical-shift.wav"),
        ],
    )
    for name, start in (("same-bgm-event-a.wav", "0"), ("same-bgm-event-b.wav", "12")):
        _run_ffmpeg(
            tools,
            [
                "-i",
                str(base),
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=220:sample_rate=48000:duration=12",
                "-filter_complex",
                (
                    f"[0:a]atrim=start={start}:end={int(start) + 12},"
                    "asetpts=PTS-STARTPTS[foreground];"
                    "[1:a]volume=0.12[background];"
                    "[foreground][background]amix=inputs=2:duration=first:normalize=0[out]"
                ),
                "-map",
                "[out]",
                str(output / name),
            ],
        )
    return base


def run(output: Path) -> dict[str, Any]:
    frozen, config = load_frozen()
    tools = MediaToolchain.load(ROOT)
    memory_start = working_set()
    started = time.perf_counter()
    natural_dir = output / "natural"
    controlled_dir = output / "controlled"
    controlled_results_dir = output / "controlled-results"
    natural_dir.mkdir(parents=True)
    controlled_dir.mkdir()
    controlled_results_dir.mkdir()
    assets = authorized_assets()
    inventory: list[dict[str, Any]] = []
    natural_rows: list[dict[str, Any]] = []
    natural_analyses: dict[str, AudioAnalysis] = {}
    for position, asset in enumerate(assets, start=1):
        analysis, metadata = _analyze_asset(asset, tools, config)
        row: dict[str, Any] = {
            "asset_id": asset.asset.asset_id,
            "source_group": asset.source_group,
            "license": asset.license,
            "source_page": asset.source_page,
            "source_sha256": asset.asset.index.summary.source_sha256,
            "audio_track_license_basis": (
                "FILE_LEVEL_AUDIOVISUAL_LICENSE; NO SEPARATE AUDIO CREDIT FOUND IN FROZEN MANIFEST"
            ),
            "stream": metadata,
        }
        if analysis is None:
            row.update(
                {
                    "state": "UNAVAILABLE",
                    "reason_code": "NO_AUDIO",
                    "fingerprint_count": 0,
                    "silence_ratio": None,
                    "rms_dbfs_median": None,
                }
            )
        else:
            natural_analyses[asset.asset.asset_id] = analysis
            result = analysis.result
            row.update(
                {
                    "state": result.state,
                    "reason_code": result.reason_code,
                    "decoded_sample_count": result.decoded_sample_count,
                    "analysis_frames": result.analysis_frames,
                    "effective_audio_duration_us": result.effective_audio_duration_us,
                    "fingerprint_count": (
                        result.fingerprint.fingerprint_count if result.fingerprint else 0
                    ),
                    "fingerprint_density_per_second": (
                        result.fingerprint.fingerprint_density_per_second
                        if result.fingerprint
                        else 0
                    ),
                    "silence_ratio": result.quality.silence_ratio if result.quality else None,
                    "rms_dbfs_median": (result.quality.rms_dbfs_median if result.quality else None),
                    "processed_seconds": result.processed_seconds,
                    "peak_memory_bytes_estimate": result.peak_memory_bytes_estimate,
                    "first_real_decoded_sample_pts": result.first_real_decoded_sample_pts,
                    "first_real_decoded_sample_relative_time_us": (
                        result.first_real_decoded_sample_relative_time_us
                    ),
                    "clock_run_count": len(result.clock_runs),
                }
            )
            write_json(natural_dir / f"{asset.asset.asset_id}.json", result.model_dump(mode="json"))
        inventory.append(row)
        natural_rows.append(row)
        print(
            f"{position}/{len(assets)} {asset.asset.asset_id}: {row['state']} {row['reason_code']}",
            flush=True,
        )

    maasai = next(asset for asset in assets if asset.asset.asset_id == "pub-commons-maasai-market")
    _build_controlled_source(maasai, controlled_dir, tools)
    controlled_files = sorted(controlled_dir.glob("*"))
    controlled_analyses: dict[str, AudioAnalysis] = {}
    controlled_rows: list[dict[str, Any]] = []
    for path in controlled_files:
        analysis = _generated_analysis(
            path,
            asset_id=path.stem,
            reference=(
                f"CONTROLLED_AUDIO_VARIANT from {maasai.asset.asset_id}; "
                f"source license {maasai.license}"
            ),
            tools=tools,
            config=config,
        )
        controlled_analyses[path.name] = analysis
        result = analysis.result
        write_json(
            controlled_results_dir / f"{path.stem}.json",
            result.model_dump(mode="json"),
        )
        controlled_rows.append(
            {
                "asset_id": path.stem,
                "file_name": path.name,
                "source_sha256": sha256_file(path),
                "scope": "CONTROLLED_AUDIO_VARIANT",
                "state": result.state,
                "reason_code": result.reason_code,
                "source_codec": result.stream.source_codec if result.stream else None,
                "source_sample_rate_hz": (
                    result.stream.source_sample_rate_hz if result.stream else None
                ),
                "source_channels": result.stream.source_channels if result.stream else None,
                "first_real_decoded_sample_pts": result.first_real_decoded_sample_pts,
                "first_real_decoded_sample_relative_time_us": (
                    result.first_real_decoded_sample_relative_time_us
                ),
                "decoded_sample_count": result.decoded_sample_count,
                "fingerprint_count": (
                    result.fingerprint.fingerprint_count if result.fingerprint else 0
                ),
                "fingerprint_density_per_second": (
                    result.fingerprint.fingerprint_density_per_second if result.fingerprint else 0
                ),
                "clock_run_count": len(result.clock_runs),
                "silence_ratio": result.quality.silence_ratio if result.quality else None,
                "processed_seconds": result.processed_seconds,
                "peak_memory_bytes_estimate": result.peak_memory_bytes_estimate,
            }
        )

    pair_specs: list[tuple[str, str, str, str, int | None, int]] = [
        ("same-input", "base-30s-48k-stereo.wav", "base-30s-48k-stereo.wav", "MATCHED", 0, 50_000),
        ("gain", "base-30s-48k-stereo.wav", "gain-12db.wav", "MATCHED", 0, 100_000),
        (
            "offset",
            "base-30s-48k-stereo.wav",
            "offset-plus-3250ms.wav",
            "MATCHED",
            3_250_000,
            100_000,
        ),
        ("eq", "base-30s-48k-stereo.wav", "eq-band-change.wav", "MATCHED", 0, 100_000),
        ("reverb", "base-30s-48k-stereo.wav", "reverb.wav", "MATCHED", 0, 150_000),
        ("speed", "base-30s-48k-stereo.wav", "speed-1.003.wav", "MATCHED", 0, 250_000),
        (
            "trimmed",
            "base-30s-48k-stereo.wav",
            "trimmed-minus-5000ms.wav",
            "MATCHED",
            -5_000_000,
            150_000,
        ),
        ("resampled", "base-30s-48k-stereo.wav", "resampled-22050-mono.wav", "MATCHED", 0, 100_000),
        ("lossy-aac", "base-30s-48k-stereo.wav", "lossy-aac-96k.m4a", "MATCHED", 0, 150_000),
        ("noise", "base-30s-48k-stereo.wav", "additive-pink-noise.wav", "MATCHED", 0, 150_000),
        (
            "missing",
            "base-30s-48k-stereo.wav",
            "missing-one-second.wav",
            "AMBIGUOUS_OR_MATCHED",
            None,
            0,
        ),
        ("silence", "base-30s-48k-stereo.wav", "digital-silence.wav", "NO_FINGERPRINT", None, 0),
        (
            "negative",
            "base-30s-48k-stereo.wav",
            "unrelated-noise.wav",
            "NO_MATCH_OR_AMBIGUOUS",
            None,
            0,
        ),
        (
            "periodic",
            "periodic-mechanical.wav",
            "periodic-mechanical-shift.wav",
            "AMBIGUOUS",
            None,
            0,
        ),
        ("same-bgm", "same-bgm-event-a.wav", "same-bgm-event-b.wav", "AMBIGUOUS", None, 0),
    ]
    pair_rows: list[dict[str, Any]] = []
    for name, left_name, right_name, expected_state, expected_offset, tolerance in pair_specs:
        left = controlled_analyses[left_name]
        right = controlled_analyses[right_name]
        if left.result.fingerprint is None or right.result.fingerprint is None:
            raise ValueError(f"Controlled pair {name} lacks fingerprint object")
        metric = match_fingerprints(left.result.fingerprint, right.result.fingerprint, config)
        energy = energy_correlation_match(left, right)
        spectral = spectral_feature_match(left, right)
        fixed = fixed_threshold_peak_match(
            left.result.fingerprint,
            right.result.fingerprint,
        )
        error = (
            abs(metric.selected_offset_us - expected_offset)
            if metric.selected_offset_us is not None and expected_offset is not None
            else None
        )
        expected_ok = (
            metric.state == expected_state
            or (
                expected_state == "AMBIGUOUS_OR_MATCHED"
                and metric.state in {"AMBIGUOUS", "MATCHED"}
            )
            or (
                expected_state == "NO_MATCH_OR_AMBIGUOUS"
                and metric.state in {"NO_MATCH", "AMBIGUOUS"}
            )
        )
        offset_ok = error is None or error <= tolerance
        base_count = max(left.result.fingerprint.fingerprint_count, 1)
        pair_rows.append(
            {
                "pair": name,
                "left": left_name,
                "right": right_name,
                "expected_state": expected_state,
                "expected_offset_us": expected_offset,
                "tolerance_us": tolerance,
                "coaudio": metric.model_dump(mode="json"),
                "offset_absolute_error_us": error,
                "state_pass": expected_ok,
                "offset_pass": offset_ok,
                "pass": expected_ok and offset_ok,
                "fingerprint_survival_ratio": (
                    right.result.fingerprint.fingerprint_count / base_count
                ),
                "baselines": {
                    "energy": asdict(energy),
                    "spectral": asdict(spectral),
                    "fixed_threshold_peaks": asdict(fixed),
                },
                "event_relationship_claim": "NOT_EVALUATED",
            }
        )

    natural_cross_source: list[dict[str, Any]] = []
    usable = [
        row
        for row in natural_analyses.values()
        if row.result.fingerprint is not None and row.result.fingerprint.fingerprint_count
    ]
    for index, right in enumerate(usable[:6]):
        left = usable[(index + 1) % len(usable)]
        metric = match_fingerprints(left.result.fingerprint, right.result.fingerprint, config)
        natural_cross_source.append(
            {
                "left_asset_id": left.result.asset_id,
                "right_asset_id": right.result.asset_id,
                "state": metric.state,
                "selected_offset_us": metric.selected_offset_us,
                "reason_code": metric.reason_code,
                "event_relationship_claim": metric.event_relationship_claim,
            }
        )

    memory_end = working_set()
    elapsed = time.perf_counter() - started
    applicable_pairs = [row for row in pair_rows if row["expected_offset_us"] is not None]
    correct_offsets = [row for row in applicable_pairs if row["offset_pass"]]
    negative_rows = [
        row
        for row in pair_rows
        if row["expected_state"] in {"NO_MATCH_OR_AMBIGUOUS", "AMBIGUOUS", "NO_FINGERPRINT"}
    ]
    write_jsonl(output / "audio-inventory.jsonl", inventory)
    write_json(
        output / "natural-results.json",
        {"schema_version": "coframe.coaudio-natural/v1", "assets": natural_rows},
    )
    write_json(
        output / "controlled-results.json",
        {
            "schema_version": "coframe.coaudio-controlled/v1",
            "source_asset_id": maasai.asset.asset_id,
            "source_scope": "CONTROLLED_AUDIO_VARIANT_NOT_MULTI_DEVICE",
            "files": controlled_rows,
            "pairs": pair_rows,
        },
    )
    summary = {
        "schema_version": "coframe.coaudio-run/v1",
        "algorithm_version": frozen["algorithm_version"],
        "algorithm_source_sha256": frozen["source_sha256"],
        "config_sha256": config.sha256,
        "inventory": {
            "asset_count": len(inventory),
            "audio_track_count": sum(
                (row.get("stream") or {}).get("audio_stream_index") is not None for row in inventory
            ),
            "no_audio_count": sum(row["reason_code"] == "NO_AUDIO" for row in inventory),
            "digital_silence_count": sum(row["reason_code"] == "SILENCE" for row in inventory),
            "usable_fingerprint_sources": sum(
                int(row.get("fingerprint_count") or 0) > 0 for row in inventory
            ),
        },
        "natural": {
            "fingerprints": sum(int(row.get("fingerprint_count") or 0) for row in inventory),
            "analysis_seconds": sum(float(row.get("processed_seconds") or 0) for row in inventory),
            "cross_source_negative_pairs": natural_cross_source,
            "true_multi_device_public_pair": "NOT_FOUND",
        },
        "controlled": {
            "file_count": len(controlled_rows),
            "pair_count": len(pair_rows),
            "pass_count": sum(row["pass"] for row in pair_rows),
            "fail_count": sum(not row["pass"] for row in pair_rows),
            "correct_offset_candidate_ratio": (
                len(correct_offsets) / len(applicable_pairs) if applicable_pairs else None
            ),
            "negative_or_ambiguity_pairs": len(negative_rows),
            "negative_pairs_with_unsupported_match_claim": sum(
                row["coaudio"]["state"] == "MATCHED"
                and row["expected_state"] in {"NO_MATCH_OR_AMBIGUOUS", "AMBIGUOUS"}
                for row in negative_rows
            ),
        },
        "resources": {
            "wall_seconds": elapsed,
            "process_working_set_start_bytes": memory_start,
            "process_working_set_end_bytes": memory_end,
            "bounded_pcm_and_stft": True,
            "external_model_called": False,
        },
        "scope": (
            "LICENSED_PUBLIC_REAL_AUDIO_ENGINEERING_SAMPLE; "
            "CONTROLLED_VARIANTS_SEPARATE_FROM_NATURAL_GENERALIZATION"
        ),
        "blind_test_accessed": False,
        "public_archive_excludes_raw_audio": True,
    }
    write_json(output / "summary.json", summary)
    write_json(
        output / "freeze-identity.json",
        {
            "algorithm_version": frozen["algorithm_version"],
            "config": config.model_dump(mode="json"),
            "config_sha256": config.sha256,
            "frozen_config_sha256": sha256_file(FROZEN_CONFIG),
            "source_files": frozen["source_files"],
            "source_sha256": frozen["source_sha256"],
        },
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"Output directory already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    print(run(output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
