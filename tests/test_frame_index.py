from __future__ import annotations

import hashlib
import multiprocessing
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import pytest
from pydantic import ValidationError

import coframe_evaluation.shot_dataset.frames as frames_module
from coframe_evaluation.shot_dataset.frames import (
    FrameAsset,
    FrameIndexError,
    FrameIndexStore,
    build_frame_records,
    media_ticks_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import AnnotationRecord, TimeBase
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain

REPO_ROOT = Path(__file__).resolve().parents[1]
FRAME_WIDTH = 64
FRAME_HEIGHT = 64
FRAME_LUMAS = (24, 44, 64, 84, 104, 124, 144, 164)


def _write_y4m(path: Path) -> None:
    y_plane_size = FRAME_WIDTH * FRAME_HEIGHT
    chroma_plane_size = (FRAME_WIDTH // 2) * (FRAME_HEIGHT // 2)
    with path.open("wb") as handle:
        handle.write(
            (f"YUV4MPEG2 W{FRAME_WIDTH} H{FRAME_HEIGHT} F30:1 Ip A1:1 C420jpeg\n").encode("ascii")
        )
        for luma in FRAME_LUMAS:
            handle.write(b"FRAME\n")
            handle.write(bytes([luma]) * y_plane_size)
            handle.write(bytes([128]) * chroma_plane_size * 2)


def _write_ppm(path: Path, luma: int) -> None:
    header = f"P6\n{FRAME_WIDTH} {FRAME_HEIGHT}\n255\n".encode("ascii")
    path.write_bytes(header + bytes([luma]) * FRAME_WIDTH * FRAME_HEIGHT * 3)


def _run_ffmpeg(toolchain: MediaToolchain, arguments: list[str]) -> bytes:
    completed = toolchain.run(arguments, timeout_seconds=120, text=False)
    assert isinstance(completed.stdout, bytes)
    assert completed.returncode == 0, (
        completed.stderr.decode("utf-8", errors="replace")
        if isinstance(completed.stderr, bytes)
        else completed.stderr
    )
    return completed.stdout


def _encode_fixture(
    tmp_path: Path,
    toolchain: MediaToolchain,
    *,
    vfr: bool,
    non_zero_start: bool = False,
) -> Path:
    output = tmp_path / ("vfr.mp4" if vfr else "cfr.mp4")
    if vfr:
        images = []
        for frame_index, luma in enumerate(FRAME_LUMAS):
            image = tmp_path / f"frame-{frame_index}.ppm"
            _write_ppm(image, luma)
            images.append(image)
        concat_path = tmp_path / "frames.ffconcat"
        durations = (0.066666, 0.033333, 0.1, 0.05, 0.083333, 0.033333, 0.116667)
        lines = ["ffconcat version 1.0"]
        for frame_index, duration in enumerate(durations):
            lines.append(f"file '{images[frame_index].name}'")
            lines.append(f"duration {duration}")
        lines.append(f"file '{images[-1].name}'")
        concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        arguments = [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_path),
            "-fps_mode",
            "vfr",
            "-bf",
            "0",
        ]
    else:
        source = tmp_path / "cfr.y4m"
        _write_y4m(source)
        arguments = [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "yuv4mpegpipe",
            "-i",
            str(source),
            "-r",
            "30",
            "-fps_mode",
            "cfr",
            "-bf",
            "3",
        ]
    arguments.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-g",
            "4",
            "-keyint_min",
            "4",
            "-sc_threshold",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-video_track_timescale",
            "90000",
        ]
    )
    if non_zero_start:
        arguments.extend(["-output_ts_offset", "1.250000"])
    arguments.append(str(output))
    _run_ffmpeg(toolchain, arguments)
    return output


def _store_for(
    tmp_path: Path,
    toolchain: MediaToolchain,
    source: Path,
    *,
    asset_id: str,
) -> FrameIndexStore:
    return FrameIndexStore(
        DatasetPaths.from_repo(REPO_ROOT),
        toolchain,
        {
            asset_id: FrameAsset(
                asset_id=asset_id,
                source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                media_path=source,
            )
        },
        index_root=tmp_path / "indexes",
        preview_root=tmp_path / "previews",
    )


def _fresh_cached_store(
    tmp_path: Path,
    toolchain: MediaToolchain,
    source: Path,
    *,
    asset_id: str,
) -> tuple[FrameIndexStore, list[object]]:
    store = _store_for(tmp_path, toolchain, source, asset_id=asset_id)
    records = store.frame_records(asset_id)
    store._cache.clear()
    return store, list(records)


def _refresh_index_hash(store: FrameIndexStore, asset_id: str) -> None:
    manifest_path = store.index_root / "manifest.json"
    index_path = store.index_root / f"{asset_id}.jsonl"
    manifest = read_json(manifest_path)
    manifest["entries"][asset_id]["index_sha256"] = hashlib.sha256(
        index_path.read_bytes()
    ).hexdigest()
    write_json(manifest_path, manifest)


def _mutate_index(
    store: FrameIndexStore,
    asset_id: str,
    mutate: object,
) -> None:
    index_path = store.index_root / f"{asset_id}.jsonl"
    rows = read_jsonl(index_path)
    assert callable(mutate)
    mutate(rows)
    write_jsonl(index_path, rows)
    _refresh_index_hash(store, asset_id)


def _count_probe_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    original = frames_module.probe_frame_records

    def counted(asset: FrameAsset, toolchain: MediaToolchain):
        calls.append(asset.asset_id)
        return original(asset, toolchain)

    monkeypatch.setattr(frames_module, "probe_frame_records", counted)
    return calls


def _reference_frame(
    toolchain: MediaToolchain,
    source: Path,
    frame_index: int,
) -> bytes:
    return _run_ffmpeg(
        toolchain,
        [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-vf",
            (f"select=eq(n\\,{frame_index}),scale=1280:1280:force_original_aspect_ratio=decrease"),
            "-frames:v",
            "1",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "png",
            "-f",
            "image2pipe",
            "pipe:1",
        ],
    )


def _decode_png_rgb(toolchain: MediaToolchain, image: bytes) -> bytes:
    completed = subprocess.run(
        [
            str(toolchain.ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "png_pipe",
            "-i",
            "pipe:0",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        input=image,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0
    return completed.stdout


def test_cfr_step_forward_and_backward_matches_actual_frames(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-cfr")
    records = store.frame_records("fixture-cfr")
    assert len(records) == len(FRAME_LUMAS)
    assert all(right.pts > left.pts for left, right in pairwise(records))
    intervals = {
        right.presentation_time_us - left.presentation_time_us for left, right in pairwise(records)
    }
    assert max(intervals) - min(intervals) <= 1
    for frame_index in (0, 1, 2, 1, 0, 7):
        preview = store.preview("fixture-cfr", frame_index)
        assert preview.decoded_pts == records[frame_index].pts
        assert preview.image_bytes == _reference_frame(toolchain, source, frame_index)


def test_vfr_non_uniform_pts_uses_display_sequence(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-vfr")
    records = store.frame_records("fixture-vfr")
    assert len(records) == len(FRAME_LUMAS)
    intervals = {
        right.presentation_time_us - left.presentation_time_us for left, right in pairwise(records)
    }
    assert len(intervals) > 1
    for frame_index in range(len(records)):
        preview = store.preview("fixture-vfr", frame_index)
        assert preview.record.frame_index == frame_index
        assert preview.decoded_pts == records[frame_index].pts
        assert preview.image_bytes == _reference_frame(toolchain, source, frame_index)


def test_non_zero_start_pts_keeps_original_and_relative_times(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(
        tmp_path,
        toolchain,
        vfr=True,
        non_zero_start=True,
    )
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-offset")
    records = store.frame_records("fixture-offset")
    assert records[0].pts > 0
    assert records[0].relative_time_us == 0
    assert records[-1].pts > records[0].pts
    nearest = store.nearest("fixture-offset", records[3].relative_time_us)
    assert nearest.frame_index == 3
    assert store.preview("fixture-offset", 3).decoded_pts == records[3].pts


def test_b_frame_reordering_keeps_displayed_frame_identity(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-bframes")
    records = store.frame_records("fixture-bframes")
    assert any(record.picture_type == "B" for record in records)
    assert [record.frame_index for record in records] == list(range(len(records)))
    assert all(record.pts == record.best_effort_timestamp for record in records)
    for frame_index in (0, 1, 3, 5, 7):
        assert store.preview("fixture-bframes", frame_index).image_bytes == _reference_frame(
            toolchain, source, frame_index
        )


def _raw_frame_index_inputs() -> dict[str, object]:
    return {
        "asset_id": "fixture",
        "source_sha256": "a" * 64,
        "stream_index": 0,
        "time_base": TimeBase(num=1, den=30),
    }


def test_missing_pts_is_rejected() -> None:
    with pytest.raises(FrameIndexError, match="original integer PTS"):
        build_frame_records(
            **_raw_frame_index_inputs(),
            rows=[{"pts": 0}, {"pts": None}],
        )


def test_duplicate_pts_is_rejected() -> None:
    with pytest.raises(FrameIndexError, match="duplicates"):
        build_frame_records(
            **_raw_frame_index_inputs(),
            rows=[{"pts": 0}, {"pts": 0}],
        )


def test_non_monotonic_pts_is_rejected() -> None:
    with pytest.raises(FrameIndexError, match="strictly increasing"):
        build_frame_records(
            **_raw_frame_index_inputs(),
            rows=[{"pts": 30}, {"pts": 15}],
        )


def test_missing_manifest_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, expected = _fresh_cached_store(
        tmp_path, toolchain, source, asset_id="cache-missing-manifest"
    )
    (store.index_root / "manifest.json").unlink()
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-missing-manifest")
    assert calls == ["cache-missing-manifest"]
    assert [record.pts for record in rebuilt] == [record.pts for record in expected]
    assert (store.index_root / "manifest.json").is_file()


def test_corrupt_manifest_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-corrupt-manifest")
    (store.index_root / "manifest.json").write_text('{"entries": ', encoding="utf-8")
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-corrupt-manifest")
    assert calls == ["cache-corrupt-manifest"]
    assert len(rebuilt) == len(FRAME_LUMAS)
    assert read_json(store.index_root / "manifest.json")["schema_version"] == (
        "coframe.frame-index-manifest/v1"
    )


def test_wrong_index_sha256_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-wrong-index-hash")
    manifest_path = store.index_root / "manifest.json"
    manifest = read_json(manifest_path)
    manifest["entries"]["cache-wrong-index-hash"]["index_sha256"] = "0" * 64
    write_json(manifest_path, manifest)
    calls = _count_probe_calls(monkeypatch)
    store.frame_records("cache-wrong-index-hash")
    assert calls == ["cache-wrong-index-hash"]


def test_corrupt_jsonl_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-corrupt-jsonl")
    (store.index_root / "cache-corrupt-jsonl.jsonl").write_text(
        '{"pts": 0}\nBROKEN\n',
        encoding="utf-8",
    )
    calls = _count_probe_calls(monkeypatch)
    store.frame_records("cache-corrupt-jsonl")
    assert calls == ["cache-corrupt-jsonl"]


def test_cached_asset_id_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-wrong-asset")
    _mutate_index(
        store,
        "cache-wrong-asset",
        lambda rows: rows[0].__setitem__("asset_id", "different-asset"),
    )
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-wrong-asset")
    assert calls == ["cache-wrong-asset"]
    assert all(record.asset_id == "cache-wrong-asset" for record in rebuilt)


def test_cached_source_sha256_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-wrong-source")
    _mutate_index(
        store,
        "cache-wrong-source",
        lambda rows: rows[0].__setitem__("source_sha256", "b" * 64),
    )
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-wrong-source")
    assert calls == ["cache-wrong-source"]
    assert rebuilt[0].source_sha256 != "b" * 64


def test_cached_discontinuous_frame_index_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-gap")
    _mutate_index(store, "cache-gap", lambda rows: rows[1].__setitem__("frame_index", 3))
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-gap")
    assert calls == ["cache-gap"]
    assert [record.frame_index for record in rebuilt] == list(range(len(FRAME_LUMAS)))


def test_cached_duplicate_pts_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-duplicate-pts")

    def duplicate_pts(rows: list[dict[str, object]]) -> None:
        rows[1]["pts"] = rows[0]["pts"]

    _mutate_index(store, "cache-duplicate-pts", duplicate_pts)
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-duplicate-pts")
    assert calls == ["cache-duplicate-pts"]
    assert all(right.pts > left.pts for left, right in pairwise(rebuilt))


def test_cached_non_monotonic_pts_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-reverse-pts")

    def reverse_pts(rows: list[dict[str, object]]) -> None:
        rows[1]["pts"] = -1

    _mutate_index(store, "cache-reverse-pts", reverse_pts)
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-reverse-pts")
    assert calls == ["cache-reverse-pts"]
    assert all(right.pts > left.pts for left, right in pairwise(rebuilt))


def test_cached_time_base_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-time-base")
    _mutate_index(
        store, "cache-time-base", lambda rows: rows[1].__setitem__("time_base_den", 90001)
    )
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-time-base")
    assert calls == ["cache-time-base"]
    assert {record.time_base_den for record in rebuilt} == {90000}


def test_cached_presentation_time_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-presentation")

    def corrupt_presentation(rows: list[dict[str, object]]) -> None:
        rows[1]["presentation_time_us"] = int(rows[1]["presentation_time_us"]) + 1

    _mutate_index(store, "cache-presentation", corrupt_presentation)
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-presentation")
    assert calls == ["cache-presentation"]
    expected_us = media_ticks_to_us(
        rebuilt[1].pts,
        TimeBase(num=rebuilt[1].time_base_num, den=rebuilt[1].time_base_den),
    )
    assert rebuilt[1].presentation_time_us == expected_us


def test_cached_relative_time_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-relative")

    def corrupt_relative(rows: list[dict[str, object]]) -> None:
        rows[1]["relative_time_us"] = int(rows[1]["relative_time_us"]) + 1

    _mutate_index(store, "cache-relative", corrupt_relative)
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-relative")
    assert calls == ["cache-relative"]
    expected_us = media_ticks_to_us(
        rebuilt[1].pts - rebuilt[0].pts,
        TimeBase(num=rebuilt[1].time_base_num, den=rebuilt[1].time_base_den),
    )
    assert rebuilt[1].relative_time_us == expected_us


def test_manifest_summary_mismatch_rebuilds_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store, _ = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-summary")
    manifest_path = store.index_root / "manifest.json"
    manifest = read_json(manifest_path)
    manifest["entries"]["cache-summary"]["frame_count"] += 1
    write_json(manifest_path, manifest)
    calls = _count_probe_calls(monkeypatch)
    rebuilt = store.frame_records("cache-summary")
    assert calls == ["cache-summary"]
    assert len(rebuilt) == len(FRAME_LUMAS)


def test_valid_cache_hit_does_not_reprobe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store, expected = _fresh_cached_store(tmp_path, toolchain, source, asset_id="cache-valid")
    calls = _count_probe_calls(monkeypatch)
    loaded = store.frame_records("cache-valid")
    assert calls == []
    assert [record.model_dump() for record in loaded] == [
        record.model_dump() for record in expected
    ]


def test_frozen_index_rejects_changed_cache_without_rebuilding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    asset_id = "fixture"
    store, expected = _fresh_cached_store(tmp_path, toolchain, source, asset_id=asset_id)
    index = store.index_root / f"{asset_id}.jsonl"
    manifest = store.index_root / "manifest.json"
    frozen = FrameIndexStore(
        store.paths,
        toolchain,
        store.assets,
        index_root=store.index_root,
        frozen_index_hashes={asset_id: hashlib.sha256(index.read_bytes()).hexdigest()},
    )
    calls = _count_probe_calls(monkeypatch)
    assert frozen.frame_records(asset_id) == expected
    index.write_bytes(index.read_bytes() + b"\n")
    changed_index, frozen_manifest = index.read_bytes(), manifest.read_bytes()
    with pytest.raises(FrameIndexError, match="Frozen frame index failed validation"):
        frozen.frame_records(asset_id)
    assert index.read_bytes() == changed_index
    assert manifest.read_bytes() == frozen_manifest
    assert not calls


def test_tampered_preview_metadata_is_regenerated(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="preview-tampered")
    first = store.preview("preview-tampered", 2)
    metadata_path = store.preview_root / "preview-tampered" / "00000002.json"
    metadata = read_json(metadata_path)
    metadata["image_sha256"] = "0" * 64
    write_json(metadata_path, metadata)
    rebuilt = store.preview("preview-tampered", 2)
    assert first.cache_hit is False
    assert rebuilt.cache_hit is False
    assert rebuilt.image_sha256 == first.image_sha256


def test_preview_time_base_mismatch_is_regenerated(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="preview-time-base")
    store.preview("preview-time-base", 3)
    metadata_path = store.preview_root / "preview-time-base" / "00000003.json"
    metadata = read_json(metadata_path)
    metadata["time_base_den"] += 1
    write_json(metadata_path, metadata)
    rebuilt = store.preview("preview-time-base", 3)
    assert rebuilt.cache_hit is False
    corrected = read_json(metadata_path)
    assert corrected["time_base_den"] == rebuilt.record.time_base_den
    assert corrected["schema_version"] == "coframe.frame-preview/v1"


def test_jsonl_frame_identity_round_trip_is_lossless(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-jsonl")
    frame = store.get("fixture-jsonl", 3)
    now = datetime(2026, 12, 3, tzinfo=UTC)
    record = AnnotationRecord(
        annotation_id="frame-jsonl-roundtrip",
        asset_id="fixture-jsonl",
        source_work_id="fixture-source",
        annotation_version="shot-annotation/v1.1",
        frame_identity_version="coframe.frame-index/v1",
        annotator_id="ANNOTATOR_A",
        annotation_role="PRIMARY",
        annotation_status="COMPLETE",
        boundary_type="HARD_CUT",
        frame_index=frame.frame_index,
        pts=frame.pts,
        presentation_time_us=frame.presentation_time_us,
        presentation_time=frame.presentation_time,
        boundary_pts=frame.pts,
        time_base_num=frame.time_base_num,
        time_base_den=frame.time_base_den,
        confidence=None,
        annotator_certainty="CERTAIN",
        evidence_notes="Synthetic frame identity round trip.",
        created_at_utc=now,
        updated_at_utc=now,
    )
    path = tmp_path / "annotations.jsonl"
    write_jsonl(path, [record.model_dump(mode="json")])
    loaded = AnnotationRecord.model_validate(read_jsonl(path)[0])
    assert loaded.frame_index == frame.frame_index
    assert loaded.pts == frame.pts
    assert loaded.boundary_pts == frame.pts
    assert loaded.time_base_num == frame.time_base_num
    assert loaded.time_base_den == frame.time_base_den
    assert loaded.presentation_time_us == frame.presentation_time_us


def test_adjacent_frames_remain_distinct(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-fast")
    zero = store.preview("fixture-fast", 0)
    one = store.preview("fixture-fast", 1)
    assert zero.decoded_pts < one.decoded_pts
    assert zero.image_sha256 != one.image_sha256


def test_continuous_fast_navigation_tracks_each_frame(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=True)
    store = _store_for(tmp_path, toolchain, source, asset_id="fixture-fast")
    sequence = [0, 1, 2, 3, 4, 5, 6, 7, 6, 5, 4, 3, 2, 1, 0]
    seen = []
    for frame_index in sequence:
        preview = store.preview("fixture-fast", frame_index)
        seen.append((preview.record.frame_index, preview.record.pts, preview.image_sha256))
        assert preview.record.frame_index == frame_index
    assert len({item[2] for item in seen}) == len(FRAME_LUMAS)
    for left, right in pairwise(store.frame_records("fixture-fast")):
        assert right.relative_time_us - left.relative_time_us >= 1


def test_v11_annotation_rejects_frame_identity_mismatch() -> None:
    now = datetime(2026, 12, 3, tzinfo=UTC)
    with pytest.raises(ValidationError, match="exact frame identity"):
        AnnotationRecord(
            annotation_id="missing-frame",
            asset_id="fixture",
            source_work_id="source",
            annotation_version="shot-annotation/v1.1",
            frame_identity_version="coframe.frame-index/v1",
            annotator_id="ANNOTATOR_A",
            annotation_role="PRIMARY",
            annotation_status="COMPLETE",
            boundary_type="HARD_CUT",
            boundary_pts=30,
            time_base_num=1,
            time_base_den=30,
            evidence_notes="Missing exact frame.",
            created_at_utc=now,
            updated_at_utc=now,
        )


def test_v1_annotation_remains_readable() -> None:
    now = datetime(2026, 12, 3, tzinfo=UTC)
    record = AnnotationRecord.model_validate(
        {
            "schema_version": "coframe.shot-annotation/v1",
            "annotation_id": "legacy-v1",
            "asset_id": "fixture",
            "source_work_id": "source",
            "annotation_version": "shot-annotation/v1",
            "annotator_id": "ANNOTATOR_A",
            "annotation_role": "PRIMARY",
            "annotation_status": "COMPLETE",
            "boundary_type": "HARD_CUT",
            "boundary_pts": 30,
            "start_pts": None,
            "end_pts": None,
            "time_base_num": 1,
            "time_base_den": 30,
            "confidence": None,
            "annotator_certainty": "CERTAIN",
            "evidence_notes": "Legacy compatible row.",
            "created_at_utc": now.isoformat(),
            "updated_at_utc": now.isoformat(),
        }
    )
    assert record.annotation_version == "shot-annotation/v1"
    assert record.frame_index is None


@pytest.mark.parametrize("warm", ["cold", "disk", "memory"])
def test_replaced_video_rejected_with_unchanged_manifest(tmp_path: Path, warm: str) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store = _store_for(tmp_path, toolchain, source, asset_id="replaced")
    if warm != "cold":
        store.preview("replaced", 0)
    if warm == "disk":
        store._cache.clear()
    replacement = _encode_fixture(tmp_path, toolchain, vfr=True)
    replacement.replace(source)
    with pytest.raises(FrameIndexError, match="Source integrity") as raised:
        store.frame_records("replaced")
    assert raised.value.code == "SOURCE_SHA256_MISMATCH"
    with pytest.raises(FrameIndexError, match="Source integrity"):
        store.preview("replaced", 0)


@pytest.mark.parametrize("warm", ["disk", "memory"])
def test_same_size_and_mtime_replacement_rejected(tmp_path: Path, warm: str) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store = _store_for(tmp_path, toolchain, source, asset_id="same-size")
    store.frame_records("same-size")
    if warm == "disk":
        store._cache.clear()
    original = source.stat()
    data = bytearray(source.read_bytes())
    data[-1] ^= 1
    source.write_bytes(data)
    os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert source.stat().st_size == original.st_size
    assert source.stat().st_mtime_ns == original.st_mtime_ns
    with pytest.raises(FrameIndexError, match="Source integrity") as raised:
        store.get("same-size", 0)
    assert raised.value.code == "SOURCE_SHA256_MISMATCH"


def test_source_change_during_cache_rebuild_is_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    source = _encode_fixture(tmp_path, toolchain, vfr=False)
    store = _store_for(tmp_path, toolchain, source, asset_id="rebuild")
    records = store.frame_records("rebuild")
    index = store.index_root / "rebuild.jsonl"
    index.write_text("{}", encoding="utf-8")
    manifest = store.index_root / "manifest.json"
    original_manifest = manifest.read_bytes()
    store._cache.clear()
    replacement = _encode_fixture(tmp_path, toolchain, vfr=True)

    def replace_during_probe(*_args: object) -> list[object]:
        replacement.replace(source)
        return list(records)

    monkeypatch.setattr(frames_module, "probe_frame_records", replace_during_probe)
    with pytest.raises(FrameIndexError, match="Source integrity") as raised:
        store.frame_records("rebuild")
    assert raised.value.code == "SOURCE_CHANGED"
    assert index.read_text(encoding="utf-8") == "{}"
    assert manifest.read_bytes() == original_manifest
    assert "rebuild" not in store._cache


def _parallel_preview(
    tmp_path: Path, toolchain: MediaToolchain, source: Path, asset_id: str, start: object
) -> tuple[str, str]:
    start.wait(timeout=30)  # type: ignore[attr-defined]
    store = _store_for(tmp_path, toolchain, source, asset_id=asset_id)
    return asset_id, store.preview(asset_id, 2).image_sha256


def test_concurrent_processes_publish_complete_indexes_and_preview(tmp_path: Path) -> None:
    toolchain = MediaToolchain.load(REPO_ROOT)
    cfr = _encode_fixture(tmp_path, toolchain, vfr=False)
    vfr = _encode_fixture(tmp_path, toolchain, vfr=True)
    context = multiprocessing.get_context("spawn")
    with context.Manager() as manager, ProcessPoolExecutor(3, mp_context=context) as pool:
        start = manager.Barrier(3)
        results = [
            pool.submit(_parallel_preview, tmp_path, toolchain, source, asset_id, start)
            for asset_id, source in [("cfr", cfr), ("vfr", vfr), ("vfr", vfr)]
        ]
        cfr_result, vfr_result, concurrent_vfr_result = [
            result.result(timeout=90) for result in results
        ]
    assert vfr_result == concurrent_vfr_result
    manifest = read_json(tmp_path / "indexes/manifest.json")
    assert set(manifest["entries"]) == {"cfr", "vfr"}
    for result, source in ((cfr_result, cfr), (vfr_result, vfr)):
        asset_id, image_sha256 = result
        store = _store_for(tmp_path, toolchain, source, asset_id=asset_id)
        assert store.summary(asset_id)["frame_count"] == len(FRAME_LUMAS)
        preview = store.preview(asset_id, 2)
        assert preview.cache_hit and preview.image_sha256 == image_sha256
    assert list(tmp_path.rglob("*.part")) == []
