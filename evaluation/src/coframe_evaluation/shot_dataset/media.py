"""FFprobe, timing, full-decode, hash, and duplicate analysis."""

from __future__ import annotations

import hashlib
import math
import re
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_dataset.jsonio import (
    read_json,
    write_json,
    write_jsonl,
)
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    DatasetManifest,
    DuplicateReport,
    ExactDuplicateGroup,
    FrameTiming,
    HashRecord,
    NearDuplicateCandidate,
    ProbeRecord,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import (
    PUBLIC_EXISTING_ROOT,
    SELF_AUTHORIZED_ROOT,
    DatasetPaths,
)
from coframe_evaluation.shot_dataset.toolchain import (
    MediaToolchain,
    SourceIntegrityError,
    VerifiedSource,
)


class MediaAuditError(RuntimeError):
    """Raised when a source fails a required media-integrity check."""


class MediaTimestampError(MediaAuditError):
    def __init__(self, code: str, asset_id: str, timing: FrameTiming) -> None:
        self.code = code
        self.timing = timing
        super().__init__(
            f"{code} for {asset_id} (displayed_frames={timing.frame_count}, "
            f"missing_pts={timing.missing_pts_count}, invalid_pts={timing.invalid_pts_count}, "
            f"duplicate_pts={timing.duplicate_pts_count}, "
            f"non_monotonic_pts={timing.non_monotonic_count})"
        )


def _md5_file(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (int, float, str)):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_fraction(value: str) -> TimeBase:
    numerator_text, denominator_text = value.split("/", 1)
    numerator = int(numerator_text)
    denominator = int(denominator_text)
    if numerator <= 0 or denominator <= 0:
        raise MediaAuditError(f"Invalid rational time base: {value}")
    return TimeBase(num=numerator, den=denominator)


def _rotation(video: dict[str, Any]) -> float:
    raw = video.get("tags", {}).get("rotate")
    for side_data in video.get("side_data_list", []) or []:
        candidate = _safe_float(side_data.get("rotation"))
        if candidate is not None:
            raw = candidate
            break
    value = (_safe_float(raw) or 0.0) % 360
    if value > 180:
        value -= 360
    return round(value, 3)


def resolve_asset_path(
    repo_root: Path,
    asset: DatasetAsset,
) -> Path:
    roots = {
        "SELF_AUTHORIZED_ROOT": repo_root / SELF_AUTHORIZED_ROOT,
        "PUBLIC_EXISTING_ROOT": repo_root / PUBLIC_EXISTING_ROOT,
        "DATASET_PUBLIC": (repo_root / ".tools/phase-03-1-0-dataset/raw/public"),
        "DATASET_SYNTHETIC": (repo_root / ".tools/phase-03-1-0-dataset/synthetic"),
    }
    root = roots[asset.source_selector].resolve()
    candidate = (root / asset.relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise MediaAuditError("Asset path escapes its selected media root")
    if not candidate.is_file():
        raise MediaAuditError(f"Asset is missing: {asset.asset_id}")
    return candidate


def _pts_value(value: object) -> int | None:
    if value in (None, "", "N/A"):
        return None
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value):
        return int(value)
    raise ValueError("Expected integer PTS")


def _timing(frames: list[object]) -> FrameTiming:
    raw_pts: list[int] = []
    original_pts: list[int] = []
    missing = invalid = 0
    for frame in frames:
        if not isinstance(frame, dict):
            invalid += 1
            continue
        missing_field = invalid_field = False
        for key, timestamps in (("pts", original_pts), ("best_effort_timestamp", raw_pts)):
            try:
                pts = _pts_value(frame.get(key))
            except ValueError:
                invalid_field = True
                continue
            if pts is None:
                missing_field = True
            else:
                timestamps.append(pts)
        missing += missing_field
        invalid += invalid_field

    if missing or invalid:
        return FrameTiming(
            cadence="UNKNOWN",
            frame_count=len(frames),
            missing_pts_count=missing,
            invalid_pts_count=invalid,
            first_pts=None,
            last_pts=None,
            median_interval_ticks=None,
            min_interval_ticks=None,
            max_interval_ticks=None,
            duplicate_pts_count=0,
            non_monotonic_count=0,
            first_frame_pts_seconds=None,
            last_frame_pts_seconds=None,
        )
    intervals = [right - left for left, right in pairwise(raw_pts)]
    positive = [value for value in intervals if value > 0]
    non_monotonic = sum(
        1
        for left, right in zip(pairwise(raw_pts), pairwise(original_pts), strict=True)
        if left[1] <= left[0] or right[1] <= right[0]
    )
    duplicate_count = len(raw_pts) - min(len(set(raw_pts)), len(set(original_pts)))
    if len(positive) < 2 or non_monotonic or duplicate_count:
        cadence = "UNKNOWN"
    else:
        median = statistics.median(positive)
        tolerance = max(3.0, median * 0.15)
        anomalies = sum(1 for value in positive if abs(value - median) > tolerance)
        cadence = "VFR" if anomalies > 0 else "CFR"
    return FrameTiming(
        cadence=cadence,  # type: ignore[arg-type]
        frame_count=len(frames),
        missing_pts_count=0,
        invalid_pts_count=0,
        first_pts=raw_pts[0] if raw_pts else None,
        last_pts=raw_pts[-1] if raw_pts else None,
        median_interval_ticks=statistics.median(positive) if positive else None,
        min_interval_ticks=min(positive) if positive else None,
        max_interval_ticks=max(positive) if positive else None,
        duplicate_pts_count=duplicate_count,
        non_monotonic_count=non_monotonic,
        first_frame_pts_seconds=(
            _safe_float(frames[0].get("best_effort_timestamp_time"))
            if frames and isinstance(frames[0], dict)
            else None
        ),
        last_frame_pts_seconds=(
            _safe_float(frames[-1].get("best_effort_timestamp_time"))
            if frames and isinstance(frames[-1], dict)
            else None
        ),
    )


def probe_asset(
    path: Path,
    asset: DatasetAsset,
    toolchain: MediaToolchain,
) -> ProbeRecord:
    try:
        source = VerifiedSource.verify(path, asset.sha256)
    except SourceIntegrityError as exc:
        raise MediaAuditError(f"{exc.code} for {asset.asset_id}") from exc
    if path.stat().st_size != asset.file_size:
        raise MediaAuditError(f"Asset size differs from manifest: {asset.asset_id}")
    base = toolchain.probe_json(
        path,
        ["-show_format", "-show_streams"],
        timeout_seconds=120,
    )
    frames = toolchain.probe_json(
        path,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=pts,best_effort_timestamp,best_effort_timestamp_time",
            "-show_frames",
        ],
        timeout_seconds=180,
    )
    streams = base.get("streams")
    if not isinstance(streams, list):
        raise MediaAuditError(f"No streams returned for {asset.asset_id}")
    video_streams = [
        item for item in streams if isinstance(item, dict) and item.get("codec_type") == "video"
    ]
    audio_streams = [
        item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"
    ]
    if not video_streams:
        raise MediaAuditError(f"No video stream for {asset.asset_id}")
    video = video_streams[0]
    frame_rows = frames.get("frames")
    if not isinstance(frame_rows, list):
        raise MediaAuditError(f"No frame rows returned for {asset.asset_id}")
    timing = _timing(frame_rows)
    if (
        not frame_rows
        or timing.invalid_pts_count
        or timing.non_monotonic_count
        or timing.duplicate_pts_count
    ):
        raise MediaTimestampError("INVALID_PTS", asset.asset_id, timing)
    if timing.missing_pts_count:
        raise MediaTimestampError("MISSING_PTS", asset.asset_id, timing)
    time_base = _parse_fraction(str(video.get("time_base") or ""))
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    if width <= 0 or height <= 0:
        raise MediaAuditError(f"Invalid video dimensions for {asset.asset_id}")
    rotation = _rotation(video)
    display_width, display_height = (
        (height, width) if abs(rotation) % 180 == 90 else (width, height)
    )
    format_info = base.get("format")
    if not isinstance(format_info, dict):
        raise MediaAuditError(f"No format metadata for {asset.asset_id}")
    duration_seconds = _safe_float(format_info.get("duration"))
    duration_us = None if duration_seconds is None else round(duration_seconds * 1_000_000)

    video_decode = toolchain.run(
        [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-f",
            "null",
            "-",
        ],
        timeout_seconds=900,
    )
    audio_results = []
    for index in range(len(audio_streams)):
        result = toolchain.run(
            [
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(path),
                "-map",
                f"0:a:{index}",
                "-f",
                "null",
                "-",
            ],
            timeout_seconds=900,
        )
        audio_results.append(result.returncode == 0)
    try:
        source.reverify()
    except SourceIntegrityError as exc:
        raise MediaAuditError(f"{exc.code} for {asset.asset_id}") from exc
    audio_status = (
        "NOT_APPLICABLE" if not audio_results else "PASS" if all(audio_results) else "FAIL"
    )
    record = ProbeRecord(
        schema_version="coframe.shot-probe/v2",
        asset_id=asset.asset_id,
        sample_class=asset.sample_class,
        relative_path=asset.relative_path,
        size_bytes=path.stat().st_size,
        sha256=asset.sha256,
        container=str(format_info.get("format_name") or "UNKNOWN"),
        duration_us=duration_us,
        video_codec=str(video.get("codec_name") or "UNKNOWN"),
        width=width,
        height=height,
        display_width=display_width,
        display_height=display_height,
        rotation_degrees=rotation,
        sar=str(video.get("sample_aspect_ratio") or "1:1"),
        time_base=time_base,
        frame_rate=str(video.get("avg_frame_rate") or "0/0"),
        audio_stream_count=len(audio_streams),
        audio_codecs=[str(item.get("codec_name") or "UNKNOWN") for item in audio_streams],
        timing=timing,
        video_full_decode=video_decode.returncode == 0,
        audio_full_decode=audio_status,  # type: ignore[arg-type]
        hash_unchanged=True,
        ffmpeg_version=toolchain.ffmpeg_version,
        ffprobe_version=toolchain.ffprobe_version,
    )
    if not record.video_full_decode or record.audio_full_decode == "FAIL":
        raise MediaAuditError(f"Full decode failed for {asset.asset_id}")
    return record


def _dhash_samples(
    path: Path,
    duration_us: int | None,
    toolchain: MediaToolchain,
) -> list[int]:
    duration_seconds = max(1.0, (duration_us or 6_000_000) / 1_000_000)
    interval = max(0.5, duration_seconds / 12)
    completed = toolchain.run(
        [
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            f"fps=1/{interval:.6f},scale=9:8:flags=area,format=gray",
            "-frames:v",
            "12",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "pipe:1",
        ],
        timeout_seconds=120,
        text=False,
    )
    if completed.returncode != 0 or not isinstance(completed.stdout, bytes):
        return []
    raw = completed.stdout[: 12 * 72]
    hashes: list[int] = []
    for frame_index in range(len(raw) // 72):
        frame = raw[frame_index * 72 : (frame_index + 1) * 72]
        value = 0
        for row in range(8):
            row_values = frame[row * 9 : (row + 1) * 9]
            for column in range(8):
                value = (value << 1) | int(row_values[column] < row_values[column + 1])
        hashes.append(value)
    return hashes


def _hamming(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def _near_duplicates(
    assets: list[DatasetAsset],
    probes: dict[str, ProbeRecord],
    toolchain: MediaToolchain,
    repo_root: Path,
) -> list[NearDuplicateCandidate]:
    hashes = {
        asset.asset_id: _dhash_samples(
            resolve_asset_path(repo_root, asset),
            probes[asset.asset_id].duration_us,
            toolchain,
        )
        for asset in assets
    }
    candidates: list[NearDuplicateCandidate] = []
    for left_index, left in enumerate(assets):
        for right in assets[left_index + 1 :]:
            left_hashes = hashes[left.asset_id]
            right_hashes = hashes[right.asset_id]
            sample_count = min(len(left_hashes), len(right_hashes))
            if not sample_count:
                continue
            distance = min(
                _hamming(left_hashes[index], right_hashes[index]) for index in range(sample_count)
            )
            if distance <= 2:
                same_group = left.source_work_id == right.source_work_id
                candidates.append(
                    NearDuplicateCandidate(
                        asset_ids=[left.asset_id, right.asset_id],
                        same_source_group=same_group,
                        minimum_hamming_distance=distance,
                        sample_count=sample_count,
                        disposition=("SAME_SOURCE_CONFIRMED" if same_group else "REVIEW_ONLY"),
                    )
                )
    return sorted(
        candidates,
        key=lambda item: (
            item.same_source_group,
            item.minimum_hamming_distance,
            item.asset_ids,
        ),
    )


def audit_media(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
    *,
    compute_perceptual_candidates: bool = True,
) -> dict[str, object]:
    paths.ensure()
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    assets = [asset for asset in manifest.assets if asset.sample_class != "SYNTHETIC"]
    probes: dict[str, ProbeRecord] = {}
    hashes: list[HashRecord] = []
    failures: list[dict[str, object]] = []
    for asset in assets:
        try:
            path = resolve_asset_path(paths.repo_root, asset)
            record = probe_asset(path, asset, toolchain)
            probes[asset.asset_id] = record
            hashes.append(
                HashRecord(
                    asset_id=asset.asset_id,
                    sha256=record.sha256,
                    md5=_md5_file(path),
                    size_bytes=record.size_bytes,
                )
            )
        except MediaTimestampError as exc:
            failures.append(
                {
                    "asset_id": asset.asset_id,
                    "code": exc.code,
                    "error": str(exc),
                    "timing": exc.timing.model_dump(mode="json"),
                }
            )
        except MediaAuditError as exc:
            failures.append({"asset_id": asset.asset_id, "error": str(exc)})

    by_hash: dict[str, list[DatasetAsset]] = defaultdict(list)
    for asset in assets:
        by_hash[asset.sha256].append(asset)
    exact_groups = [
        ExactDuplicateGroup(
            sha256=digest,
            asset_ids=sorted(item.asset_id for item in group),
            size_bytes=group[0].file_size,
        )
        for digest, group in sorted(by_hash.items())
        if len(group) > 1
    ]
    successful_assets = [asset for asset in assets if asset.asset_id in probes]
    near = (
        _near_duplicates(successful_assets, probes, toolchain, paths.repo_root)
        if compute_perceptual_candidates
        else []
    )
    duplicate_report = DuplicateReport(
        schema_version="coframe.shot-duplicate-report/v1",
        generated_at_utc=datetime.now(UTC),
        exact_groups=exact_groups,
        near_duplicate_candidates=near,
        exact_duplicate_assets_removed=sum(len(group.asset_ids) - 1 for group in exact_groups),
        perceptual_similarity_never_marks_same_original=True,
    )
    probe_rows = [record.model_dump(mode="json") for record in probes.values()]
    hash_rows = [record.model_dump(mode="json") for record in hashes]
    write_jsonl(paths.metadata / "probe_results.jsonl", probe_rows)
    write_jsonl(paths.metadata / "hashes.jsonl", hash_rows)
    write_json(
        paths.metadata / "duplicate_report.json",
        duplicate_report.model_dump(mode="json"),
    )
    validation_report = _media_validation_markdown(probes, failures)
    (paths.metadata / "media_validation_report.md").write_text(
        validation_report,
        encoding="utf-8",
        newline="\n",
    )
    summary = {
        "schema_version": "coframe.shot-media-audit/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "asset_count": len(assets),
        "passed_count": len(probes),
        "failed_count": len(failures),
        "failures": failures,
        "exact_duplicate_groups": len(exact_groups),
        "near_duplicate_candidates": len(near),
        "vfr_assets": sum(1 for item in probes.values() if item.timing.cadence == "VFR"),
        "cfr_assets": sum(1 for item in probes.values() if item.timing.cadence == "CFR"),
        "unknown_cadence_assets": sum(
            1 for item in probes.values() if item.timing.cadence == "UNKNOWN"
        ),
    }
    write_json(paths.metadata / "media_audit_summary.json", summary)
    return summary


def _media_validation_markdown(
    probes: dict[str, ProbeRecord],
    failures: list[dict[str, object]],
) -> str:
    lines = [
        "# Phase 03.1.0 媒体完整性检查",
        "",
        "本文件由锁定 FFmpeg/FFprobe 9.1 的实际探测和完整解码生成。"
        "真实媒体路径、拍摄内容和私人授权引用未写入本文件。",
        "",
        f"- 通过: {len(probes)}",
        f"- 失败: {len(failures)}",
        "",
        "| 资产 | 类型 | 编码 | 显示尺寸 | 旋转 | 时间基 | CFR/VFR | 帧数 | 音频流 |",
        "| --- | --- | --- | --- | ---: | --- | --- | ---: | ---: |",
    ]
    for key in sorted(probes):
        item = probes[key]
        lines.append(
            f"| {item.asset_id} | {item.sample_class} | {item.video_codec} | "
            f"{item.display_width}x{item.display_height} | {item.rotation_degrees:g} | "
            f"{item.time_base.num}/{item.time_base.den} | {item.timing.cadence} | "
            f"{item.timing.frame_count} | {item.audio_stream_count} |"
        )
    if failures:
        lines.extend(["", "## 失败资产", ""])
        for failure in failures:
            lines.append(f"- `{failure['asset_id']}`: {failure['error']}")
    lines.extend(
        [
            "",
            "## 判定规则",
            "",
            "- 文件 SHA-256 必须与登记值一致，探测前后不得变化。",
            "- 视频流和每条音轨均经完整解码；任一失败则资产不得进入数据划分。",
            "- PTS 必须单调且无重复；VFR 保留实际显示帧 PTS，不以平均帧率重建。",
            "- 逐行统计全部显示帧。原始或最佳估计 PTS 缺失记为 MISSING_PTS，"
            "无法解析、空序列或顺序异常记为 INVALID_PTS。",
            "- 完全相同文件仅由 SHA-256 判定。感知相似候选只供复核，不自动认定同一原件。",
            "",
        ]
    )
    return "\n".join(lines)
