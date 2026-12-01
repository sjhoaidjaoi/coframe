"""Read-only media metadata, timing, and full-decode audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ALLOWED_SAMPLE_CLASSES = {"AUTHORIZED_REAL", "SYNTHETIC", "DERIVED"}


class AuditError(RuntimeError):
    """Raised when an audit prerequisite or input is invalid."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_rate(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value)
    if "/" not in text:
        return safe_float(text)
    numerator, denominator = text.split("/", 1)
    num = safe_float(numerator)
    den = safe_float(denominator)
    if num is None or den in (None, 0):
        return None
    return num / den


def pixel_depth(pixel_format: str | None, bits_per_raw_sample: Any) -> int | None:
    explicit = safe_int(bits_per_raw_sample)
    if explicit and explicit > 0:
        return explicit
    if not pixel_format:
        return None
    match = re.search(r"p(?:10|12|14|16)(?:le|be)?$", pixel_format)
    if match:
        return int(match.group(0)[1:3])
    return 8


def classify_hdr(
    transfer: str | None,
    primaries: str | None,
    bit_depth: int | None,
) -> tuple[str, str]:
    transfer_value = (transfer or "").lower()
    primaries_value = (primaries or "").lower()
    if transfer_value in {"smpte2084", "arib-std-b67"}:
        return "HDR", f"transfer={transfer_value}"
    if transfer_value in {
        "bt709",
        "smpte170m",
        "bt470bg",
        "bt470m",
        "smpte240m",
        "iec61966-2-1",
    }:
        if primaries_value == "bt2020":
            return "UNKNOWN", "SDR transfer with BT.2020 primaries needs further review"
        detail = (
            f"transfer={transfer_value}, primaries={primaries_value or 'UNKNOWN'}, "
            f"bit_depth={bit_depth or 'UNKNOWN'}"
        )
        return "SDR", detail
    return (
        "UNKNOWN",
        f"transfer={transfer or 'UNKNOWN'}, primaries={primaries or 'UNKNOWN'}, "
        f"bit_depth={bit_depth or 'UNKNOWN'}",
    )


def normalize_rotation(raw: Any) -> float:
    value = safe_float(raw) or 0.0
    value = value % 360
    if value > 180:
        value -= 360
    return round(value, 3)


def classify_cadence(intervals: list[float]) -> dict[str, Any]:
    if len(intervals) < 2:
        return {
            "cadence": "UNKNOWN",
            "raw_cadence": "UNKNOWN",
            "median_frame_interval": None,
            "min_frame_interval": None,
            "max_frame_interval": None,
            "interval_range": None,
            "leading_timestamp_anomaly": False,
            "effective_median_frame_interval": None,
            "effective_interval_tolerance": None,
            "effective_interval_anomalies": [],
        }

    median_interval = statistics.median(intervals)
    interval_range = max(intervals) - min(intervals)
    raw_tolerance = max(0.002, median_interval * 0.02)
    raw_cadence = "VFR" if interval_range > raw_tolerance else "CFR"
    leading_anomaly = (
        len(intervals) >= 3
        and intervals[0] < median_interval * 0.1
        and abs(intervals[1] - median_interval) <= raw_tolerance
    )
    effective_intervals = intervals[1:] if leading_anomaly else intervals
    effective_median = statistics.median(effective_intervals)
    effective_tolerance = max(0.005, effective_median * 0.15)
    effective_anomalies = [
        {
            "interval_index": index + (1 if leading_anomaly else 0),
            "interval": interval,
        }
        for index, interval in enumerate(effective_intervals)
        if abs(interval - effective_median) > effective_tolerance
    ]
    cadence = "VFR" if effective_anomalies else "CFR"
    return {
        "cadence": cadence,
        "raw_cadence": raw_cadence,
        "median_frame_interval": median_interval,
        "min_frame_interval": min(intervals),
        "max_frame_interval": max(intervals),
        "interval_range": interval_range,
        "leading_timestamp_anomaly": leading_anomaly,
        "effective_median_frame_interval": effective_median,
        "effective_interval_tolerance": effective_tolerance,
        "effective_interval_anomalies": effective_anomalies,
    }


def run_command(arguments: list[str], timeout: int = 120) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        exit_code: int | None = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        exit_code = None
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        timed_out = True
    return {
        "arguments": arguments,
        "exit_code": exit_code,
        "duration_ms": round((time.perf_counter() - started) * 1000),
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": timed_out,
    }


def validate_manifest(manifest_path: Path, media_root: Path) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise AuditError("Manifest schema_version must be 1")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise AuditError("Manifest must contain a non-empty assets array")

    seen_paths: set[str] = set()
    root = media_root.resolve()
    for asset in assets:
        relative = asset.get("path")
        if not isinstance(relative, str) or not relative:
            raise AuditError("Every manifest asset requires a non-empty path")
        if relative in seen_paths:
            raise AuditError(f"Duplicate manifest path: {relative}")
        seen_paths.add(relative)
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise AuditError(f"Manifest path escapes media root: {relative}") from exc
        if not candidate.is_file():
            raise AuditError(f"Manifest media file is missing: {relative}")
        if asset.get("sample_class") not in ALLOWED_SAMPLE_CLASSES:
            raise AuditError(f"Invalid sample_class for {relative}")
        if asset.get("authorized_internal_use") is not True:
            raise AuditError(f"Only internally authorized samples may be processed: {relative}")
    return manifest


def probe_json(
    tool_record: list[dict[str, Any]],
    name: str,
    ffprobe: str,
    path: Path,
    extra_args: list[str],
    media_root: Path,
) -> dict[str, Any]:
    arguments = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        *extra_args,
        str(path),
    ]
    outcome = run_command(arguments)
    tool_record.append(
        {
            "name": name,
            "arguments": [item.replace(str(media_root), "<media-root>") for item in arguments],
            "exit_code": outcome["exit_code"],
            "duration_ms": outcome["duration_ms"],
            "timed_out": outcome["timed_out"],
            "stderr": outcome["stderr"].replace(str(media_root), "<media-root>").strip(),
        }
    )
    if outcome["timed_out"] or outcome["exit_code"] != 0:
        raise AuditError(f"{name} failed for {path.name}")
    return json.loads(outcome["stdout"])


def audit_file(
    asset_id: str,
    asset_manifest: dict[str, Any],
    path: Path,
    media_root: Path,
    ffmpeg: str,
    ffprobe: str,
) -> dict[str, Any]:
    before_hash = sha256_file(path)
    commands: list[dict[str, Any]] = []
    base = probe_json(
        commands,
        "ffprobe_base",
        ffprobe,
        path,
        ["-show_format", "-show_streams"],
        media_root,
    )
    frame_data = probe_json(
        commands,
        "ffprobe_frames",
        ffprobe,
        path,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time,pkt_duration_time",
            "-show_frames",
        ],
        media_root,
    )
    packet_data = probe_json(
        commands,
        "ffprobe_packets",
        ffprobe,
        path,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pts_time,dts_time,duration_time,flags",
            "-show_packets",
        ],
        media_root,
    )

    video_streams = [
        stream for stream in base.get("streams", []) if stream.get("codec_type") == "video"
    ]
    audio_streams = [
        stream for stream in base.get("streams", []) if stream.get("codec_type") == "audio"
    ]
    if not video_streams:
        raise AuditError(f"No video stream in {path.name}")
    video = video_streams[0]

    side_data = video.get("side_data_list") or []
    rotation = normalize_rotation(video.get("tags", {}).get("rotate"))
    for item in side_data:
        if safe_float(item.get("rotation")) is not None:
            rotation = normalize_rotation(item.get("rotation"))
            break

    width = safe_int(video.get("width"))
    height = safe_int(video.get("height"))
    if width is None or height is None:
        display_width = None
        display_height = None
        orientation = "UNKNOWN"
    elif abs(rotation) % 180 == 90:
        display_width, display_height = height, width
        orientation = "PORTRAIT"
    else:
        display_width, display_height = width, height
        orientation = "PORTRAIT" if height > width else "LANDSCAPE" if width > height else "SQUARE"

    frame_times = [
        timestamp
        for frame in frame_data.get("frames", [])
        if (timestamp := safe_float(frame.get("best_effort_timestamp_time"))) is not None
    ]
    intervals = [
        round(frame_times[index + 1] - frame_times[index], 6)
        for index in range(len(frame_times) - 1)
        if frame_times[index + 1] > frame_times[index]
    ]
    cadence = classify_cadence(intervals)

    packets = [
        {
            "pts_time": safe_float(packet.get("pts_time")),
            "dts_time": safe_float(packet.get("dts_time")),
            "duration_time": safe_float(packet.get("duration_time")),
            "flags": packet.get("flags"),
        }
        for packet in packet_data.get("packets", [])
        if safe_float(packet.get("pts_time")) is not None
    ]

    bit_depth = pixel_depth(video.get("pix_fmt"), video.get("bits_per_raw_sample"))
    hdr_class, hdr_detail = classify_hdr(
        video.get("color_transfer"),
        video.get("color_primaries"),
        bit_depth,
    )

    def decode_stream(stream_specifier: str, name: str) -> dict[str, Any]:
        arguments = [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            stream_specifier,
            "-f",
            "null",
            "-",
        ]
        outcome = run_command(arguments)
        normalized_arguments = [
            item.replace(str(media_root), "<media-root>") for item in arguments
        ]
        command_result = {
            "name": name,
            "arguments": normalized_arguments,
            "exit_code": outcome["exit_code"],
            "duration_ms": outcome["duration_ms"],
            "timed_out": outcome["timed_out"],
            "stderr": outcome["stderr"].replace(str(media_root), "<media-root>").strip(),
        }
        commands.append(command_result)
        return command_result

    video_decode = decode_stream("0:v:0", "ffmpeg_decode_video")
    audio_decodes = [
        {
            "stream_index": safe_int(stream.get("index")),
            **decode_stream(f"0:a:{index}", f"ffmpeg_decode_audio_{index}"),
        }
        for index, stream in enumerate(audio_streams)
    ]

    after_hash = sha256_file(path)
    format_info = base.get("format", {})
    format_tags = format_info.get("tags", {})
    major_brand = str(format_tags.get("major_brand") or "").lower()
    if "qt" in major_brand.split(";") or path.suffix.lower() == ".mov":
        container_class = "MOV"
    elif path.suffix.lower() == ".mp4" or "mp42" in major_brand or "isom" in major_brand:
        container_class = "MP4"
    else:
        container_class = "UNKNOWN"

    device_id = str(asset_manifest.get("device_id") or "UNKNOWN")
    sample_class = str(asset_manifest["sample_class"])
    return {
        "id": asset_id,
        "relative_path": path.relative_to(media_root).as_posix(),
        "sample_class": sample_class,
        "device_id": device_id,
        "original_status": asset_manifest.get("original_status", "UNKNOWN"),
        "derived_from": asset_manifest.get("derived_from"),
        "authorization": asset_manifest.get("authorization", {}),
        "size_bytes": path.stat().st_size,
        "sha256_before": before_hash,
        "sha256_after": after_hash,
        "hash_unchanged": before_hash == after_hash,
        "format": {
            "format_name": format_info.get("format_name"),
            "format_long_name": format_info.get("format_long_name"),
            "container_class": container_class,
            "major_brand": format_tags.get("major_brand"),
            "compatible_brands": format_tags.get("compatible_brands"),
            "minor_version": format_tags.get("minor_version"),
            "encoder": format_tags.get("encoder"),
            "creation_time": format_tags.get("creation_time"),
            "duration": safe_float(format_info.get("duration")),
            "start_time": safe_float(format_info.get("start_time")),
            "bit_rate": safe_int(format_info.get("bit_rate")),
        },
        "video": {
            "codec_name": video.get("codec_name"),
            "codec_long_name": video.get("codec_long_name"),
            "profile": video.get("profile"),
            "coded_width": width,
            "coded_height": height,
            "display_width": display_width,
            "display_height": display_height,
            "display_orientation": orientation,
            "rotation": rotation,
            "display_matrix": side_data,
            "video_duration": safe_float(video.get("duration")),
            "avg_frame_rate": video.get("avg_frame_rate"),
            "avg_frame_rate_decimal": parse_rate(video.get("avg_frame_rate")),
            "r_frame_rate": video.get("r_frame_rate"),
            "r_frame_rate_decimal": parse_rate(video.get("r_frame_rate")),
            "time_base": video.get("time_base"),
            "start_time": safe_float(video.get("start_time")),
            "start_pts": safe_int(video.get("start_pts")),
            "declared_nb_frames": safe_int(video.get("nb_frames")),
            "pixel_format": video.get("pix_fmt"),
            "bit_depth": bit_depth,
            "color_range": video.get("color_range") or "UNKNOWN",
            "color_space": video.get("color_space") or "UNKNOWN",
            "color_transfer": video.get("color_transfer") or "UNKNOWN",
            "color_primaries": video.get("color_primaries") or "UNKNOWN",
            "hdr_classification": hdr_class,
            "hdr_detail": hdr_detail,
        },
        "audio": [
            {
                "stream_index": safe_int(stream.get("index")),
                "codec_name": stream.get("codec_name"),
                "duration": safe_float(stream.get("duration")),
                "time_base": stream.get("time_base"),
                "start_time": safe_float(stream.get("start_time")),
                "start_pts": safe_int(stream.get("start_pts")),
                "sample_rate": safe_int(stream.get("sample_rate")),
                "channels": safe_int(stream.get("channels")),
                "channel_layout": stream.get("channel_layout") or "UNKNOWN",
            }
            for stream in audio_streams
        ],
        "timing": {
            **cadence,
            "frame_count": len(frame_times),
            "first_frame_pts": frame_times[0] if frame_times else None,
            "last_frame_pts": frame_times[-1] if frame_times else None,
            "unique_frame_intervals": len(set(intervals)),
            "first_packet": packets[0] if packets else None,
            "last_packet": packets[-1] if packets else None,
            "packet_count": len(packets),
        },
        "decode": {
            "video_exit_code": video_decode["exit_code"],
            "video_duration_ms": video_decode["duration_ms"],
            "video_timed_out": video_decode["timed_out"],
            "video_stderr": video_decode["stderr"],
            "video_full_decode_success": video_decode["exit_code"] == 0,
            "audio": audio_decodes,
            "audio_status": (
                "NOT_APPLICABLE"
                if not audio_decodes
                else "PASS"
                if all(item["exit_code"] == 0 for item in audio_decodes)
                else "FAIL"
            ),
        },
        "commands": commands,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read-only CoFrame media acceptance audit")
    parser.add_argument("--media-root", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    media_root = args.media_root.resolve()
    manifest_path = args.manifest.resolve()
    output_path = args.output.resolve()
    if not media_root.is_dir():
        raise AuditError(f"Media root is not a directory: {media_root}")
    if not manifest_path.is_file():
        raise AuditError(f"Manifest is missing: {manifest_path}")
    try:
        output_path.relative_to(media_root)
    except ValueError:
        pass
    else:
        raise AuditError("Output must be outside the read-only media root")
    if output_path.exists():
        raise AuditError(f"Refusing to overwrite an existing audit record: {output_path}")

    repo_root = Path(__file__).resolve().parents[2]
    lock_path = repo_root / "infra" / "toolchains" / "ffmpeg.lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    ffmpeg = str(repo_root / lock["binaries"]["ffmpeg"]["path"])
    ffprobe = str(repo_root / lock["binaries"]["ffprobe"]["path"])
    for binary, expected_key in (
        (ffmpeg, "ffmpeg"),
        (ffprobe, "ffprobe"),
    ):
        expected = str(lock["binaries"][expected_key]["sha256"]).lower()
        actual = sha256_file(Path(binary))
        if actual != expected:
            raise AuditError(f"{expected_key} SHA-256 does not match toolchain lock")

    manifest = validate_manifest(manifest_path, media_root)
    all_physical = sorted(path for path in media_root.rglob("*") if path.is_file())
    manifest_paths = {
        (media_root / asset["path"]).resolve() for asset in manifest["assets"]
    }
    unlisted_files = [path for path in all_physical if path.resolve() not in manifest_paths]
    hashes: dict[str, list[Path]] = defaultdict(list)
    for asset in manifest["assets"]:
        path = (media_root / asset["path"]).resolve()
        hashes[sha256_file(path)].append(path)

    canonical_by_path: dict[Path, tuple[Path, list[Path]]] = {}
    for paths in hashes.values():
        canonical = sorted(
            paths,
            key=lambda item: (item.parent.name.lower() == "extra", item.as_posix().lower()),
        )[0]
        for path in paths:
            canonical_by_path[path] = (canonical, paths)

    processed_hashes: set[str] = set()
    audited = []
    for asset in manifest["assets"]:
        path = (media_root / asset["path"]).resolve()
        sha = sha256_file(path)
        if sha in processed_hashes:
            continue
        processed_hashes.add(sha)
        canonical, aliases = canonical_by_path[path]
        canonical_asset = next(
            item
            for item in manifest["assets"]
            if (media_root / item["path"]).resolve() == canonical
        )
        asset_id = str(canonical_asset.get("id") or f"ASSET-{len(audited) + 1:02d}")
        audited_asset = audit_file(
            asset_id,
            canonical_asset,
            canonical,
            media_root,
            ffmpeg,
            ffprobe,
        )
        audited_asset["duplicate_aliases"] = [
            alias.relative_to(media_root).as_posix()
            for alias in aliases
            if alias != canonical
        ]
        audited.append(audited_asset)

    report = {
        "schema_version": 1,
        "scanned_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_id": manifest.get("dataset_id"),
        "media_root": str(media_root),
        "manifest": str(manifest_path),
        "authorization": manifest.get("authorization"),
        "devices": manifest.get("devices"),
        "toolchain": {
            "ffmpeg_version": lock["version"],
            "ffmpeg_sha256": lock["binaries"]["ffmpeg"]["sha256"],
            "ffprobe_sha256": lock["binaries"]["ffprobe"]["sha256"],
        },
        "inventory": {
            "physical_file_count": len(all_physical),
            "manifest_file_count": len(manifest["assets"]),
            "unique_manifest_hash_count": len(hashes),
            "unlisted_file_count": len(unlisted_files),
            "unlisted_files": [
                path.relative_to(media_root).as_posix() for path in unlisted_files
            ],
            "extensions": dict(
                sorted(Counter(path.suffix.lower() for path in all_physical).items())
            ),
            "total_physical_bytes": sum(path.stat().st_size for path in all_physical),
            "duplicate_groups": [
                {
                    "sha256": digest,
                    "count": len(paths),
                    "files": [path.relative_to(media_root).as_posix() for path in paths],
                }
                for digest, paths in hashes.items()
                if len(paths) > 1
            ],
            "sample_classes": dict(
                sorted(Counter(item["sample_class"] for item in audited).items())
            ),
        },
        "assets": audited,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    passed = all(
        item["decode"]["video_full_decode_success"]
        and item["decode"]["audio_status"] in {"PASS", "NOT_APPLICABLE"}
        and item["hash_unchanged"]
        and not any(command["timed_out"] for command in item["commands"])
        for item in audited
    )
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AuditError as exc:
        print(f"MEDIA_AUDIT_ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
