from __future__ import annotations

import json
import os
import shutil
import subprocess
from contextlib import closing
from hashlib import sha256
from itertools import islice
from pathlib import Path

import numpy as np
import pytest

from coaudio import (
    AudioFeatureConfig,
    AudioFingerprintObject,
    AudioStreamMetadata,
    CoAudio,
    CoAudioCancelled,
    match_fingerprints,
)
from coaudio.baselines import (
    energy_correlation_match,
    fixed_threshold_peak_match,
    spectral_feature_match,
)
from coaudio.contracts import FingerprintEntry, RationalTimeBase
from coaudio.features import PcmChunk
from coframe_evaluation.coaudio.decoder import (
    AudioRights,
    decode_pcm,
    probe_audio,
)
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

RATE = 16000
SOURCE = "a" * 64


def _stream(*, first_pts: int = 0, video_first_us: int = 0) -> AudioStreamMetadata:
    return AudioStreamMetadata(
        asset_id="audio-test",
        source_sha256=SOURCE,
        audio_stream_index=0,
        source_codec="pcm_s16le",
        source_sample_rate_hz=RATE,
        source_channels=1,
        video_first_pts=video_first_us * RATE // 1_000_000,
        video_time_base=RationalTimeBase(num=1, den=RATE),
        video_first_time_us=video_first_us,
        downmix_method="identity-mono/v1",
        authorization_reference="test",
    )


def _signal(seconds: float, *, kind: str = "varied", seed: int = 1) -> np.ndarray:
    count = round(seconds * RATE)
    time = np.arange(count, dtype=np.float64) / RATE
    if kind == "silence":
        values = np.zeros(count, dtype=np.float64)
    elif kind == "noise":
        values = np.random.default_rng(seed).normal(0, 0.08, count)
    elif kind == "periodic":
        envelope = (np.sin(2 * np.pi * 1.0 * time) > 0.4).astype(np.float64)
        values = 0.22 * envelope * np.sin(2 * np.pi * 220 * time)
    else:
        values = (
            0.14 * np.sin(2 * np.pi * (180 + 90 * time) * time)
            + 0.08 * np.sin(2 * np.pi * (530 + 35 * np.sin(2 * np.pi * 0.5 * time)) * time)
            + np.random.default_rng(seed).normal(0, 0.015, count)
        )
    return np.clip(values * 32767, -32768, 32767).astype(np.int16)


def _chunks(
    samples: np.ndarray,
    *,
    start_pts: int = 0,
    decoded_sample_index: int = 0,
    chunk_sizes: tuple[int, ...] = (371, 743, 509),
) -> list[PcmChunk]:
    output: list[PcmChunk] = []
    cursor = 0
    decoded = decoded_sample_index
    pts = start_pts
    position = 0
    while cursor < samples.size:
        size = min(chunk_sizes[position % len(chunk_sizes)], samples.size - cursor)
        output.append(
            PcmChunk(
                samples=samples[cursor : cursor + size],
                start_pts=pts,
                time_base_num=1,
                time_base_den=RATE,
                decoded_sample_index=decoded,
            )
        )
        cursor += size
        decoded += size
        pts += size
        position += 1
    return output


def _analyze(seconds: float, *, kind: str = "varied") -> object:
    return CoAudio().run(
        _chunks(_signal(seconds, kind=kind)),
        _stream(),
        AudioFeatureConfig(),
    )


def test_no_audio_and_unauthorized_audio_are_explicit() -> None:
    result = CoAudio.no_audio(
        asset_id="audio-test", source_sha256=SOURCE, config=AudioFeatureConfig()
    )
    assert result.state == "UNAVAILABLE"
    assert result.reason_code == "NO_AUDIO"
    assert result.fingerprint is None
    with pytest.raises(RuntimeError, match="AUDIO_NOT_AUTHORIZED"):
        AudioRights("DENIED", "")


def test_pure_silence_and_all_zero_have_no_fingerprint() -> None:
    for samples in (
        _signal(2, kind="silence"),
        np.zeros(2 * RATE, dtype=np.int16),
    ):
        result = (
            CoAudio()
            .run(
                _chunks(samples),
                _stream(),
                AudioFeatureConfig(),
            )
            .result
        )
        assert result.state == "UNKNOWN"
        assert result.reason_code == "SILENCE"
        assert result.quality is not None
        assert result.quality.silence_ratio == 1
        assert result.fingerprint is not None
        assert result.fingerprint.fingerprint_count == 0


def test_extremely_short_audio_is_padded_without_cross_run_evidence() -> None:
    samples = _signal(0.02)
    result = (
        CoAudio()
        .run(
            [PcmChunk(samples, 0, 1, RATE, 0)],
            _stream(),
            AudioFeatureConfig(),
        )
        .result
    )
    assert result.analysis_frames == 1
    assert result.decoded_sample_count == samples.size
    assert result.clock_runs[0].sample_count == samples.size
    assert result.fingerprint is not None
    assert result.fingerprint.fingerprint_count == 0


def test_negative_relative_audio_time_is_preserved() -> None:
    result = (
        CoAudio()
        .run(
            _chunks(_signal(1), start_pts=320),
            _stream(first_pts=0, video_first_us=1_000_000),
            AudioFeatureConfig(),
        )
        .result
    )
    assert result.first_real_decoded_sample_relative_time_us == -980_000
    assert result.clock_runs[0].first_sample_relative_time_us == -980_000


def test_pcm_gap_starts_new_run_and_never_pairs_across_it() -> None:
    first = _chunks(_signal(1), start_pts=0, decoded_sample_index=0)[:5]
    second = _chunks(
        _signal(1, seed=2),
        start_pts=32000,
        decoded_sample_index=sum(chunk.sample_count for chunk in first),
    )[:5]
    result = CoAudio().run(
        [*first, *second],
        _stream(),
        AudioFeatureConfig(),
    )
    assert len(result.result.clock_runs) == 2
    assert result.result.clock_runs[1].discontinuity_before
    assert result.result.clock_runs[1].boundary_before == "FORWARD_GAP"
    assert all(row.time_reliable for row in result.result.clock_runs)
    assert result.result.media_time_span_us > result.result.decoded_pcm_duration_us
    assert result.result.fingerprint is not None
    run_ids = {row.clock_run_id for row in result.result.clock_runs}
    for row in result.result.fingerprint.entries:
        assert row.clock_run_id in run_ids


def test_repeated_or_nonmonotonic_pts_do_not_create_a_continuous_run() -> None:
    samples = _signal(1)
    chunks = _chunks(samples)[:3]
    repeated = PcmChunk(
        samples=samples[:300],
        start_pts=chunks[-1].end_pts,
        time_base_num=1,
        time_base_den=RATE,
        decoded_sample_index=chunks[-1].decoded_sample_index + chunks[-1].sample_count,
    )
    duplicate = PcmChunk(
        samples=samples[300:600],
        start_pts=repeated.end_pts - 1,
        time_base_num=1,
        time_base_den=RATE,
        decoded_sample_index=repeated.decoded_sample_index + repeated.sample_count,
    )
    result = (
        CoAudio()
        .run(
            [*chunks, repeated, duplicate],
            _stream(),
            AudioFeatureConfig(),
        )
        .result
    )
    assert len(result.clock_runs) == 2
    assert result.clock_runs[1].pcm_start_pts == str(duplicate.start_pts)
    assert result.clock_runs[1].boundary_before == "OVERLAP_PTS"
    assert not any(row.time_reliable for row in result.clock_runs)
    assert not result.valid_ranges


@pytest.mark.parametrize(
    ("second_pts", "classification"), [(640, "DUPLICATE_PTS"), (639, "BACKWARD_PTS")]
)
def test_conflicting_pcm_run_is_excluded(second_pts: int, classification: str) -> None:
    first = _chunks(_signal(0.1), start_pts=640, chunk_sizes=(1600,))
    second = _chunks(_signal(0.1), start_pts=second_pts, decoded_sample_index=1600)
    result = CoAudio().run([*first, *second], _stream(), AudioFeatureConfig()).result
    assert result.clock_runs[1].boundary_before == classification
    assert result.fingerprint is not None and not result.fingerprint.entries
    assert not result.valid_ranges


def test_global_sample_index_cannot_restart_at_gap() -> None:
    first = _chunks(_signal(0.1))
    second = _chunks(_signal(0.1), start_pts=32000)
    with pytest.raises(ValueError, match="global decoded sample index"):
        CoAudio().run([*first, *second], _stream(), AudioFeatureConfig())


def test_pcm_rational_origin_is_subtracted_before_rounding() -> None:
    stream = _stream().model_copy(
        update={
            "video_first_pts": 1,
            "video_time_base": RationalTimeBase(num=1, den=2_000_000),
            "video_first_time_us": 1,
        }
    )
    result = CoAudio().run(_chunks(_signal(0.1)), stream, AudioFeatureConfig()).result
    assert result.clock_runs[0].first_sample_relative_time_us == -1
    shifted = CoAudio().run(_chunks(_signal(0.1), start_pts=1), stream, AudioFeatureConfig()).result
    assert shifted.clock_runs[0].first_sample_relative_time_us == 62
    with pytest.raises(ValueError, match="video origin"):
        CoAudio().run(
            _chunks(_signal(0.1)),
            stream.model_copy(update={"video_first_time_us": 0}),
            AudioFeatureConfig(),
        )


def test_negative_anchor_buckets_and_pcm_sample_budget() -> None:
    first = _chunks(_signal(3, seed=8), start_pts=0)
    second = _chunks(_signal(0.5, seed=10), start_pts=16_000 * 20, decoded_sample_index=48_000)
    result = (
        CoAudio()
        .run([*first, *second], _stream(video_first_us=4_000_000), AudioFeatureConfig())
        .result
    )
    fingerprint = result.fingerprint
    assert fingerprint is not None
    buckets = {entry.anchor_time_us // 1_000_000 for entry in fingerprint.entries}
    assert len({second for second in buckets if second < 0}) >= 2
    assert all(
        sum(entry.anchor_time_us // 1_000_000 == second for entry in fingerprint.entries) <= 60
        for second in buckets
    )
    assert result.media_time_span_us == 20_500_000
    assert fingerprint.fingerprint_count <= 210
    assert fingerprint.fingerprint_density_per_second == fingerprint.fingerprint_count / 3.5


def _fingerprint_fixture(
    name: str,
    config: AudioFeatureConfig,
    rows: list[tuple[int, int]],
    *,
    duration_us: int = 2_000_000,
) -> AudioFingerprintObject:
    run_id = sha256(name.encode()).hexdigest()
    entries = tuple(
        FingerprintEntry(
            fingerprint_id=sha256(f"{name}:{index}".encode()).hexdigest(),
            hash_value=f"{hash_value:016x}",
            clock_run_id=run_id,
            anchor_sample_index=str(time_us * RATE // 1_000_000),
            anchor_time_us=time_us,
            target_sample_index=str(time_us * RATE // 1_000_000 + 3200),
            target_time_us=time_us + 200_000,
            anchor_frequency_bin=0,
            target_frequency_bin=1,
            anchor_frequency_quantized=0,
            target_frequency_quantized=1,
            time_delta_quantized=12,
            anchor_band=0,
            target_band=0,
            reliability_score=1.0,
        )
        for index, (time_us, hash_value) in enumerate(rows)
    )
    return AudioFingerprintObject(
        fingerprint_object_id=run_id,
        config_sha256=config.sha256,
        asset_id=name,
        source_sha256=run_id,
        audio_stream_index=0,
        time_mapping_id=run_id,
        state="AVAILABLE",
        entries=entries,
        peak_count=0,
        fingerprint_count=len(entries),
        fingerprint_density_per_second=0,
        duplicate_suppressed_count=0,
        periodic_hash_ratio=0,
        trusted_ranges=((0, duration_us),),
    )


def test_match_requires_minimum_independent_votes() -> None:
    config = AudioFeatureConfig()
    pairs = [(50_000 + index * 100_000, index) for index in range(7)]
    match = match_fingerprints(
        _fingerprint_fixture("left", config, pairs),
        _fingerprint_fixture("right", config, pairs),
        config,
    )
    assert match.state == "AMBIGUOUS"
    assert match.reason_code == "TOO_FEW_INDEPENDENT_VOTES"
    assert match.candidates[0].vote_count == 7 and match.selected_offset_us is None


@pytest.mark.parametrize("duplicate_hash", [False, True])
def test_fingerprint_pairs_do_not_multiply_one_anchor(duplicate_hash: bool) -> None:
    config = AudioFeatureConfig()
    left = [(100_000, 0 if duplicate_hash else index) for index in range(12)]
    right = [(100_000 + index * 500, 0 if duplicate_hash else index) for index in range(12)]
    for a, b in ((left, right), (right, left)):
        match = match_fingerprints(
            _fingerprint_fixture("left", config, a),
            _fingerprint_fixture("right", config, b),
            config,
        )
        main = match.candidates[0]
        assert main.unique_left_anchor_count == main.unique_right_anchor_count == 1
        assert main.vote_count == 1 and match.state == "AMBIGUOUS"


def test_local_match_support_does_not_inherit_theoretical_overlap() -> None:
    config = AudioFeatureConfig()
    pairs = [(100_000 + index * 2000, index) for index in range(10)]
    match = match_fingerprints(
        _fingerprint_fixture("left", config, pairs, duration_us=60_000_000),
        _fingerprint_fixture("right", config, pairs, duration_us=60_000_000),
        config,
    )
    main = match.candidates[0]
    assert main.theoretical_overlap_us == 60_000_000
    assert main.matched_support_us == 82_000
    assert match.state == "AMBIGUOUS" and match.reason_code == "LOW_TIME_COVERAGE"


@pytest.mark.parametrize("experimental", [False, True])
def test_exhausted_comparison_budget_never_returns_match(experimental: bool) -> None:
    config = AudioFeatureConfig(
        maximum_hash_comparisons=1000, ambiguity_rejection_enabled=not experimental
    )
    pairs = [(100_000 + index * 2000, 1) for index in range(34)]
    left = _fingerprint_fixture("left", config, pairs)
    right = _fingerprint_fixture("right", config, pairs)
    match = match_fingerprints(left, right, config)
    assert match.comparisons == 1000
    assert match.reason_code == "HASH_COMPARISON_LIMIT_REACHED"
    assert match.state == ("EXPERIMENTAL" if experimental else "AMBIGUOUS")
    assert match.selected_offset_us is None
    assert match.experimental == experimental

    def cancel() -> None:
        raise CoAudioCancelled("test cancelled")

    with pytest.raises(CoAudioCancelled):
        match_fingerprints(left, right, config, check_cancel=cancel)


def test_fingerprint_is_deterministic_and_density_is_bounded() -> None:
    samples = _signal(12)
    first = CoAudio().run(_chunks(samples), _stream(), AudioFeatureConfig()).result
    second = CoAudio().run(_chunks(samples), _stream(), AudioFeatureConfig()).result
    assert first.fingerprint == second.fingerprint
    assert first.fingerprint is not None
    assert first.fingerprint.fingerprint_density_per_second <= 60
    assert len(first.fingerprint.entries) <= 12 * 60
    assert all(row.hash_value for row in first.fingerprint.entries)


def test_same_content_has_zero_offset_and_unrelated_noise_is_not_matched() -> None:
    base = _signal(5)
    left = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    right = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    match = match_fingerprints(
        left.result.fingerprint, right.result.fingerprint, AudioFeatureConfig()
    )
    assert match.state == "MATCHED"
    assert match.selected_offset_us == 0
    assert match.event_relationship_claim == "NOT_EVALUATED"

    unrelated = CoAudio().run(
        _chunks(_signal(5, kind="noise", seed=44)),
        _stream(),
        AudioFeatureConfig(),
    )
    negative = match_fingerprints(
        left.result.fingerprint,
        unrelated.result.fingerprint,
        AudioFeatureConfig(),
    )
    assert negative.state in {"NO_MATCH", "AMBIGUOUS"}


def test_known_negative_offset_is_estimated_from_local_votes() -> None:
    base = _signal(7)
    left = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    right = CoAudio().run(
        _chunks(base[2 * RATE :]),
        _stream(),
        AudioFeatureConfig(),
    )
    match = match_fingerprints(
        left.result.fingerprint, right.result.fingerprint, AudioFeatureConfig()
    )
    assert match.state == "MATCHED"
    assert match.selected_offset_us is not None
    assert abs(match.selected_offset_us + 2_000_000) <= 100_000


def test_periodic_audio_exposes_ambiguity() -> None:
    periodic = CoAudio().run(
        _chunks(_signal(6, kind="periodic")),
        _stream(),
        AudioFeatureConfig(),
    )
    second = CoAudio().run(
        _chunks(_signal(6, kind="periodic")),
        _stream(),
        AudioFeatureConfig(),
    )
    match = match_fingerprints(
        periodic.result.fingerprint,
        second.result.fingerprint,
        AudioFeatureConfig(),
    )
    assert match.state == "AMBIGUOUS"
    assert "PERIODIC_HASH_REPETITION" in match.ambiguities


def test_short_and_long_overlap_are_reported_without_event_claim() -> None:
    base = _signal(8)
    left = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    right = CoAudio().run(
        _chunks(base[6 * RATE :]),
        _stream(),
        AudioFeatureConfig(),
    )
    match = match_fingerprints(
        left.result.fingerprint, right.result.fingerprint, AudioFeatureConfig()
    )
    assert match.state in {"MATCHED", "AMBIGUOUS"}
    assert match.event_relationship_claim == "NOT_EVALUATED"
    if match.candidates:
        assert match.candidates[0].effective_overlap_us > 0


def test_fingerprint_config_mismatch_is_incompatible() -> None:
    base = _analyze(2)
    assert base.result.fingerprint is not None
    changed = AudioFeatureConfig(peak_prominence_db=9)
    match = match_fingerprints(base.result.fingerprint, base.result.fingerprint, changed)
    assert match.state == "INCOMPATIBLE"


def test_nonfinite_configuration_and_non_integer_pcm_fail_closed() -> None:
    with pytest.raises(ValueError):
        AudioFeatureConfig.model_validate({"peak_prominence_db": float("nan")})
    with pytest.raises(ValueError):
        PcmChunk(np.zeros(10, dtype=np.float32), 0, 1, RATE, 0)


def test_long_stream_keeps_bounded_pcm_buffer() -> None:
    samples = _signal(20)
    one_shot = CoAudio().run(
        [PcmChunk(samples, 0, 1, RATE, 0)],
        _stream(),
        AudioFeatureConfig(),
    )
    streamed = CoAudio().run(
        _chunks(samples, chunk_sizes=(257,)),
        _stream(),
        AudioFeatureConfig(),
    )
    assert one_shot.result.fingerprint == streamed.result.fingerprint
    assert streamed.result.peak_memory_bytes_estimate < 2_000_000


def test_energy_spectral_and_fixed_peak_baselines_are_reproducible() -> None:
    base = _signal(5)
    left = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    right = CoAudio().run(_chunks(base), _stream(), AudioFeatureConfig())
    assert energy_correlation_match(left, right).state == "MATCHED"
    assert spectral_feature_match(left, right).state == "MATCHED"
    assert left.result.fingerprint is not None
    assert right.result.fingerprint is not None
    assert (
        fixed_threshold_peak_match(
            left.result.fingerprint,
            right.result.fingerprint,
        ).state
        == "MATCHED"
    )


def test_real_decoder_probe_selects_audio_track_and_preserves_source_metadata(
    tmp_path: Path,
) -> None:
    ffmpeg = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
    if not ffmpeg.is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    analysis_path = tmp_path / "two-audio-tracks.mkv"
    tools = MediaToolchain.load(ROOT)
    completed = tools.run(
        [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=64x64:rate=10:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:sample_rate=44100:duration=1",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(analysis_path),
        ],
        timeout_seconds=60,
    )
    assert completed.returncode == 0
    digest = sha256_file(analysis_path)
    probe = probe_audio(
        analysis_path,
        asset_id="generated-audio-test",
        source_sha256=digest,
        tools=tools,
        rights=AudioRights("ACCEPTED", "generated-test"),
        video_first_pts=0,
        video_time_base_num=1,
        video_time_base_den=10,
        selected_audio_stream_index=2,
    )
    assert probe.metadata is not None
    assert probe.metadata.audio_stream_index == 2
    assert probe.metadata.source_sample_rate_hz == 44100
    assert probe.metadata.aac_priming_evidence in {"OBSERVED", "NOT_OBSERVED"}
    assert probe.metadata.edit_list_evidence != "NOT_INSPECTED"
    with closing(decode_pcm(probe, tools, timeout_seconds=30)) as chunks:
        first = next(chunks)
    assert first.time_base_den == RATE
    assert first.start_pts >= 0


def test_real_no_audio_and_decode_cancellation_release_ffmpeg() -> None:
    ffmpeg = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
    if not ffmpeg.is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    manifest = json.loads(
        (ROOT / "datasets/shot_detection/supplemental_validation/dataset_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    no_audio = next(
        row for row in manifest["assets"] if row["asset_id"] == "syn03115-hard-cut-mixed"
    )
    tools = MediaToolchain.load(ROOT)
    probe = probe_audio(
        ROOT / no_audio["local_path"],
        asset_id=no_audio["asset_id"],
        source_sha256=no_audio["local_sha256"],
        tools=tools,
        rights=AudioRights("ACCEPTED", "synthetic-control"),
        video_first_pts=no_audio["first_pts"],
        video_time_base_num=no_audio["time_base_num"],
        video_time_base_den=no_audio["time_base_den"],
    )
    assert probe.metadata is None

    hoian = json.loads(
        (ROOT / "datasets/shot_detection/supplemental_validation/dataset_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    row = next(x for x in hoian["assets"] if x["asset_id"] == "pub-commons-hoian-market")
    audio_probe = probe_audio(
        ROOT / row["local_path"],
        asset_id=row["asset_id"],
        source_sha256=row["local_sha256"],
        tools=tools,
        rights=AudioRights("ACCEPTED", "CC0-source-file"),
        video_first_pts=row["first_pts"],
        video_time_base_num=row["time_base_num"],
        video_time_base_den=row["time_base_den"],
    )
    with closing(decode_pcm(audio_probe, tools, timeout_seconds=30)) as chunks:
        assert len(list(islice(chunks, 3))) == 3
    assert _ffmpeg_children() == 0


def test_corrupt_audio_source_fails_closed(tmp_path: Path) -> None:
    ffmpeg = ROOT / ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
    if not ffmpeg.is_file():
        pytest.skip("locked Windows FFmpeg unavailable")
    corrupt = tmp_path / "corrupt.wav"
    corrupt.write_bytes(b"not a wave file")
    digest = sha256(corrupt.read_bytes()).hexdigest()
    with pytest.raises(RuntimeError):
        probe_audio(
            corrupt,
            asset_id="corrupt",
            source_sha256=digest,
            tools=MediaToolchain.load(ROOT),
            rights=AudioRights("ACCEPTED", "test"),
            video_first_pts=0,
            video_time_base_num=1,
            video_time_base_den=1000,
        )


def _ffmpeg_children() -> int:
    powershell = shutil.which("powershell")
    if powershell is None:
        return 0
    completed = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-Command",
            (
                f"@(Get-CimInstance Win32_Process -Filter 'ParentProcessId={os.getpid()}' "
                "| Where-Object Name -eq 'ffmpeg.exe').Count"
            ),
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return int(completed.stdout.strip() or 0)
