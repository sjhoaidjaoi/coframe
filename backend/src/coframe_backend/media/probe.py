"""FFprobe JSON parsing and media metadata normalization."""

from __future__ import annotations

import json
import re
import statistics
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal, cast

from coframe_backend.config import Settings
from coframe_backend.media.errors import MediaError
from coframe_backend.media.runner import MediaToolRunner, ToolExecution
from coframe_contracts.media import (
    AudioStreamProbe,
    CadenceStatus,
    CadenceSummary,
    HdrStatus,
    MediaFileProbe,
    MediaProbeResult,
    MediaRational,
    MediaTimeBase,
    PacketTimingSummary,
    VideoStreamProbe,
)
from coframe_contracts.time import TimeBase, TimeConversionError, seconds_to_us, ticks_to_us

SUPPORTED_VIDEO_CODECS = {"h264", "hevc"}
SUPPORTED_AUDIO_CODECS = {"aac", "mp3"}
MAX_MEDIA_PIXELS = 7680 * 4320
MAX_STREAM_COUNT = 32


def _parse_int(value: Any) -> int | None:
    if value in (None, "", "N/A"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_seconds(value: Any, *, field: str) -> int | None:
    if value in (None, "", "N/A"):
        return None
    try:
        return seconds_to_us(value)
    except TimeConversionError as exc:
        raise MediaError(
            code="INVALID_MEDIA_TIME",
            message=f"Media field {field} contains an invalid timestamp",
        ) from exc


def _parse_ratio(value: str | None) -> MediaRational | None:
    if not value or value in {"0:1", "N/A"}:
        return None
    parts = re.split(r"[:/]", value, maxsplit=1)
    if len(parts) != 2:
        return None
    numerator = _parse_int(parts[0])
    denominator = _parse_int(parts[1])
    if numerator is None or denominator is None or numerator <= 0 or denominator <= 0:
        return None
    return MediaRational(numerator=numerator, denominator=denominator)


def _parse_time_base(value: str | None) -> MediaTimeBase | None:
    ratio = _parse_ratio(value)
    if ratio is None:
        return None
    return MediaTimeBase(numerator=ratio.numerator, denominator=ratio.denominator)


def _normalize_rotation(value: Any) -> int:
    try:
        rotation = int(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    rotation %= 360
    if rotation > 180:
        rotation -= 360
    return rotation


def _bit_depth(pixel_format: str | None, bits_per_raw_sample: Any) -> int | None:
    explicit = _parse_int(bits_per_raw_sample)
    if explicit is not None and explicit > 0:
        return explicit
    if not pixel_format:
        return None
    match = re.search(r"p(10|12|14|16)(?:le|be)?$", pixel_format)
    return int(match.group(1)) if match else 8


def _hdr_status(
    transfer: str | None,
    primaries: str | None,
) -> HdrStatus:
    transfer_value = (transfer or "").lower()
    primaries_value = (primaries or "").lower()
    if transfer_value in {"smpte2084", "arib-std-b67"}:
        return "HDR"
    if transfer_value in {
        "bt709",
        "smpte170m",
        "bt470bg",
        "bt470m",
        "smpte240m",
        "iec61966-2-1",
    }:
        return "UNKNOWN" if primaries_value == "bt2020" else "SDR"
    return "UNKNOWN"


def _container_class(
    format_tags: dict[str, Any],
) -> tuple[Literal["MP4", "MOV"], str | None]:
    brand = str(format_tags.get("major_brand") or "")
    brand_parts = [item.strip().lower() for item in re.split(r"[;,]", brand) if item.strip()]
    recognized = next(
        (item for item in brand_parts if item in {"qt", "isom", "mp42", "avc1", "hvc1"}),
        brand_parts[0] if brand_parts else None,
    )
    if recognized == "qt":
        return "MOV", recognized
    if recognized in {"isom", "mp42", "avc1", "hvc1"}:
        return "MP4", recognized
    raise MediaError(
        code="UNSUPPORTED_CONTAINER",
        message="Only MP4 and MOV containers with recognized brands are accepted",
    )


def _validate_magic(path: Path) -> None:
    with path.open("rb") as handle:
        header = handle.read(16)
    if len(header) < 12 or header[4:8] not in {b"ftyp", b"moov", b"wide", b"free"}:
        raise MediaError(
            code="INVALID_MEDIA_CONTAINER",
            message="Input does not have a recognized MP4/MOV file signature",
        )


def _cadence(frame_data: dict[str, Any], max_samples: int, time_base_us: int) -> CadenceSummary:
    frames = frame_data.get("frames")
    if not isinstance(frames, list):
        raise MediaError(code="PROBE_INVALID_JSON", message="FFprobe frame output is malformed")
    sampled_full = len(frames) <= max_samples
    usable_frames = frames[:max_samples]
    timestamps_us: list[int] = []
    for frame in usable_frames:
        if not isinstance(frame, dict):
            continue
        try:
            timestamp = seconds_to_us(frame.get("best_effort_timestamp_time"))
        except TimeConversionError:
            timestamp = None
        if timestamp is not None:
            timestamps_us.append(timestamp)
    timestamps_us.sort()
    intervals = [
        timestamps_us[index + 1] - timestamps_us[index]
        for index in range(len(timestamps_us) - 1)
        if timestamps_us[index + 1] > timestamps_us[index]
    ]
    if len(timestamps_us) < 3 or len(intervals) < 2:
        return CadenceSummary(
            status="UNKNOWN",
            sampled_full_sequence=sampled_full,
            frame_count=len(timestamps_us),
            first_pts=timestamps_us[0] if timestamps_us else None,
            last_pts=timestamps_us[-1] if timestamps_us else None,
            median_interval_us=None,
            min_interval_us=None,
            max_interval_us=None,
            anomalous_interval_count=0,
            detail="insufficient frame timestamps",
        )

    median_interval = statistics.median(intervals)
    tolerance = max(2 * time_base_us, round(median_interval * 0.02))
    raw_interval_range = max(intervals) - min(intervals)
    leading_anomaly = (
        len(intervals) >= 3
        and intervals[0] < median_interval * 0.1
        and abs(intervals[1] - median_interval) <= tolerance
    )
    effective_intervals = intervals[1:] if leading_anomaly else intervals
    anomalies = [
        interval for interval in effective_intervals if abs(interval - median_interval) > tolerance
    ]
    status: CadenceStatus
    if not sampled_full:
        status = "UNKNOWN"
        detail = "frame sample limit reached; full-sequence cadence not claimed"
    elif anomalies:
        status = "VFR"
        detail = "non-uniform frame timestamps detected"
    elif leading_anomaly:
        status = "CFR_NOMINAL_WITH_STARTUP_ANOMALY"
        detail = "regular cadence after a leading timestamp anomaly"
    elif raw_interval_range <= tolerance:
        status = "CFR"
        detail = "frame intervals are within time-base tolerance"
    else:
        status = "UNKNOWN"
        detail = "cadence does not meet strict or nominal rules"

    return CadenceSummary(
        status=status,
        sampled_full_sequence=sampled_full,
        frame_count=len(timestamps_us),
        first_pts=timestamps_us[0],
        last_pts=timestamps_us[-1],
        median_interval_us=round(median_interval),
        min_interval_us=min(intervals),
        max_interval_us=max(intervals),
        anomalous_interval_count=len(anomalies),
        detail=detail,
    )


def _read_json(execution: ToolExecution) -> dict[str, Any]:
    if execution.timed_out:
        raise MediaError(
            code="MEDIA_PROBE_TIMEOUT",
            message="FFprobe timed out",
            status_code=504,
        )
    if execution.exit_code != 0:
        raise MediaError(code="MEDIA_PROBE_FAILED", message="FFprobe rejected the input media")
    if execution.stdout_truncated or execution.stderr_truncated:
        raise MediaError(
            code="MEDIA_PROBE_OUTPUT_LIMIT",
            message="FFprobe output exceeded the configured limit",
        )
    try:
        value = json.loads(execution.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError(
            code="PROBE_INVALID_JSON",
            message="FFprobe returned invalid JSON",
        ) from exc
    if not isinstance(value, dict):
        raise MediaError(code="PROBE_INVALID_JSON", message="FFprobe JSON root is invalid")
    return value


class MediaProbe:
    """Create a bounded, normalized media probe result."""

    def __init__(self, runner: MediaToolRunner, settings: Settings) -> None:
        self.runner = runner
        self.settings = settings

    def probe(self, path: Path, *, sha256: str, size_bytes: int) -> MediaProbeResult:
        _validate_magic(path)
        base = _read_json(self.runner.probe_metadata(path))
        format_info = base.get("format")
        streams = base.get("streams")
        if not isinstance(format_info, dict) or not isinstance(streams, list):
            raise MediaError(
                code="PROBE_INVALID_JSON",
                message="FFprobe format/stream data is missing",
            )
        if len(streams) > MAX_STREAM_COUNT:
            raise MediaError(code="MEDIA_TOO_COMPLEX", message="Media stream count exceeds limit")

        raw_tags = format_info.get("tags")
        format_tags = cast(dict[str, Any], raw_tags) if isinstance(raw_tags, dict) else {}
        container_class, brand = _container_class(format_tags)
        duration_us = _parse_seconds(format_info.get("duration"), field="format.duration")
        start_time_us = _parse_seconds(
            format_info.get("start_time"),
            field="format.start_time",
        )
        if duration_us is None:
            raise MediaError(code="MEDIA_DURATION_UNKNOWN", message="Media duration is unavailable")
        if duration_us > self.settings.media_max_duration_us:
            raise MediaError(code="MEDIA_DURATION_LIMIT", message="Media duration exceeds limit")

        video_entries = [
            (ordinal, stream)
            for ordinal, stream in enumerate(
                item
                for item in streams
                if isinstance(item, dict) and item.get("codec_type") == "video"
            )
        ]
        selected = next(
            (
                (ordinal, stream)
                for ordinal, stream in video_entries
                if not bool((stream.get("disposition") or {}).get("attached_pic"))
            ),
            None,
        )
        if selected is None:
            raise MediaError(code="NO_VIDEO_STREAM", message="Media has no editable video stream")
        selected_ordinal, selected_stream = selected
        if selected_stream.get("codec_name") not in SUPPORTED_VIDEO_CODECS:
            raise MediaError(code="UNSUPPORTED_VIDEO_CODEC", message="Video codec is unsupported")

        width = _parse_int(selected_stream.get("width"))
        height = _parse_int(selected_stream.get("height"))
        if width is None or height is None or width <= 0 or height <= 0:
            raise MediaError(
                code="INVALID_VIDEO_DIMENSIONS",
                message="Video dimensions are invalid",
            )
        if width * height > MAX_MEDIA_PIXELS:
            raise MediaError(
                code="MEDIA_TOO_COMPLEX",
                message="Video pixel dimensions exceed limit",
            )

        time_base = _parse_time_base(selected_stream.get("time_base"))
        if time_base is None:
            raise MediaError(
                code="INVALID_TIME_BASE",
                message="Video time base is missing or invalid",
            )
        frame_execution = self.runner.probe_frames(path, selected_ordinal)
        frame_data = _read_json(frame_execution)
        packet_data = _read_json(self.runner.probe_packets(path, selected_ordinal))
        time_base_seconds = TimeBase(time_base.numerator, time_base.denominator)
        time_base_us = max(1, ticks_to_us(1, time_base_seconds))
        cadence = _cadence(
            frame_data,
            self.settings.media_max_frame_samples,
            time_base_us,
        )
        packet_timing = self._packet_timing(packet_data)

        video_streams = [
            self._video_stream(
                stream,
                cadence if ordinal == selected_ordinal else None,
                packet_timing if ordinal == selected_ordinal else None,
            )
            for ordinal, stream in video_entries
        ]
        audio_streams = [
            self._audio_stream(stream)
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "audio"
        ]
        for audio in audio_streams:
            if audio.codec_name not in SUPPORTED_AUDIO_CODECS:
                raise MediaError(
                    code="UNSUPPORTED_AUDIO_CODEC",
                    message="Audio codec is unsupported",
                )

        selected_index = _parse_int(selected_stream.get("index"))
        if selected_index is None:
            raise MediaError(
                code="PROBE_INVALID_JSON",
                message="Selected video stream has no index",
            )
        warnings: list[str] = []
        if not audio_streams:
            warnings.append("NO_AUDIO_STREAM")
        for stream in video_streams:
            if stream.attached_picture:
                warnings.append("ATTACHED_PICTURE_IGNORED")
                break
        if cadence.status == "CFR_NOMINAL_WITH_STARTUP_ANOMALY":
            warnings.append("LEADING_FRAME_TIMESTAMP_ANOMALY")
        if cadence.status == "UNKNOWN":
            warnings.append("CADENCE_UNKNOWN")

        return MediaProbeResult(
            file=MediaFileProbe(
                sha256=sha256,
                size_bytes=size_bytes,
                container_format=container_class,
                container_brand=brand,
                duration_us=duration_us,
                start_time_us=start_time_us,
                stream_count=len(streams),
                probed_at=datetime.now(UTC),
                probe_version=f"ffprobe-{self.runner.toolchain_version}",
            ),
            video_streams=video_streams,
            audio_streams=audio_streams,
            selected_video_stream_index=selected_index,
            warnings=warnings,
        )

    def _video_stream(
        self,
        stream: dict[str, Any],
        cadence: CadenceSummary | None,
        packet_timing: PacketTimingSummary | None,
    ) -> VideoStreamProbe:
        index = _parse_int(stream.get("index"))
        codec_name = str(stream.get("codec_name") or "UNKNOWN")
        width = _parse_int(stream.get("width"))
        height = _parse_int(stream.get("height"))
        if index is None or width is None or height is None or width <= 0 or height <= 0:
            raise MediaError(
                code="PROBE_INVALID_JSON",
                message="Video stream metadata is incomplete",
            )
        side_data = stream.get("side_data_list")
        display_matrix = []
        if isinstance(side_data, list):
            display_matrix = [
                item
                for item in side_data
                if isinstance(item, dict) and item.get("side_data_type") == "Display Matrix"
            ]
        rotation = 0
        if isinstance(side_data, list):
            for item in side_data:
                if isinstance(item, dict) and item.get("rotation") is not None:
                    rotation = _normalize_rotation(item["rotation"])
                    break
        if rotation == 0 and isinstance(stream.get("tags"), dict):
            rotation = _normalize_rotation(stream["tags"].get("rotate"))
        if abs(rotation) % 180 == 90:
            display_width, display_height = height, width
        else:
            display_width, display_height = width, height

        time_base = _parse_time_base(stream.get("time_base"))
        duration_us = _parse_seconds(stream.get("duration"), field="video.duration")
        if duration_us is None:
            duration_us = _parse_seconds(
                (stream.get("tags") or {}).get("DURATION"),
                field="video.tags.DURATION",
            )
        declared_frame_count = _parse_int(stream.get("nb_frames"))
        sampled_frame_count = (
            cadence.frame_count if cadence is not None and cadence.sampled_full_sequence else None
        )
        frame_count = declared_frame_count or sampled_frame_count
        attached_picture = bool((stream.get("disposition") or {}).get("attached_pic"))
        unknown_cadence = CadenceSummary(
            status="UNKNOWN",
            sampled_full_sequence=False,
            frame_count=frame_count or 0,
            first_pts=None,
            last_pts=None,
            median_interval_us=None,
            min_interval_us=None,
            max_interval_us=None,
            anomalous_interval_count=0,
            detail="cadence analyzed only for selected primary video stream",
        )
        return VideoStreamProbe(
            stream_index=index,
            attached_picture=attached_picture,
            codec_name=codec_name,
            codec_profile=stream.get("profile"),
            coded_width=width,
            coded_height=height,
            display_width=display_width,
            display_height=display_height,
            sample_aspect_ratio=_parse_ratio(stream.get("sample_aspect_ratio")),
            display_aspect_ratio=_parse_ratio(stream.get("display_aspect_ratio")),
            rotation_degrees=rotation,
            display_matrix=display_matrix,
            pixel_format=stream.get("pix_fmt"),
            bit_depth=_bit_depth(stream.get("pix_fmt"), stream.get("bits_per_raw_sample")),
            average_frame_rate=_parse_ratio(stream.get("avg_frame_rate")),
            nominal_frame_rate=_parse_ratio(stream.get("r_frame_rate")),
            time_base=time_base,
            start_pts=_parse_int(stream.get("start_pts")),
            start_time_us=_parse_seconds(
                stream.get("start_time"),
                field="video.start_time",
            ),
            duration_us=duration_us,
            frame_count=frame_count,
            packet_timing=packet_timing,
            color_space=stream.get("color_space") or None,
            color_transfer=stream.get("color_transfer") or None,
            color_primaries=stream.get("color_primaries") or None,
            color_range=stream.get("color_range") or None,
            hdr_status=_hdr_status(
                stream.get("color_transfer"),
                stream.get("color_primaries"),
            ),
            cadence=cadence or unknown_cadence,
        )

    def _audio_stream(self, stream: dict[str, Any]) -> AudioStreamProbe:
        index = _parse_int(stream.get("index"))
        if index is None:
            raise MediaError(code="PROBE_INVALID_JSON", message="Audio stream has no index")
        return AudioStreamProbe(
            stream_index=index,
            codec_name=str(stream.get("codec_name") or "UNKNOWN"),
            sample_rate_hz=_parse_int(stream.get("sample_rate")),
            channels=_parse_int(stream.get("channels")),
            channel_layout=stream.get("channel_layout") or None,
            time_base=_parse_time_base(stream.get("time_base")),
            start_pts=_parse_int(stream.get("start_pts")),
            start_time_us=_parse_seconds(
                stream.get("start_time"),
                field="audio.start_time",
            ),
            duration_us=_parse_seconds(
                stream.get("duration"),
                field="audio.duration",
            ),
        )

    @staticmethod
    def _packet_timing(packet_data: dict[str, Any]) -> PacketTimingSummary:
        packets = packet_data.get("packets")
        if not isinstance(packets, list):
            raise MediaError(
                code="PROBE_INVALID_JSON",
                message="FFprobe packet output is malformed",
            )
        parsed: list[
            tuple[
                int | None,
                int | None,
                int | None,
                int | None,
                int | None,
                int | None,
            ]
        ] = []
        for packet in packets:
            if not isinstance(packet, dict):
                continue
            parsed.append(
                (
                    _parse_int(packet.get("pts")),
                    _parse_int(packet.get("dts")),
                    _parse_seconds(packet.get("pts_time"), field="packet.pts_time"),
                    _parse_seconds(packet.get("dts_time"), field="packet.dts_time"),
                    _parse_int(packet.get("duration")),
                    _parse_seconds(
                        packet.get("duration_time"),
                        field="packet.duration_time",
                    ),
                )
            )
        first = parsed[0] if parsed else (None, None, None, None, None, None)
        last = parsed[-1] if parsed else (None, None, None, None, None, None)
        return PacketTimingSummary(
            packet_count=len(parsed),
            first_pts=first[0],
            first_dts=first[1],
            first_pts_us=first[2],
            first_dts_us=first[3],
            last_pts=last[0],
            last_dts=last[1],
            last_pts_us=last[2],
            last_dts_us=last[3],
        )
