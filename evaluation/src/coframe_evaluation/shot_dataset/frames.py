"""Authoritative displayed-frame indexing and exact frame previews."""

from __future__ import annotations

import bisect
import hashlib
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

from coframe_evaluation.shot_dataset.jsonio import (
    cache_file_lock,
    read_json,
    read_jsonl,
    write_bytes_atomic,
    write_json,
    write_jsonl,
)
from coframe_evaluation.shot_dataset.media import resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    FrameIndexRecord,
    FrameIndexSummary,
    TimeBase,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import (
    MediaToolchain,
    SourceIntegrityError,
    VerifiedSource,
    sha256_file,
)

FRAME_INDEX_VERSION = "coframe.frame-index/v1"
FRAME_INDEX_MANIFEST_VERSION = "coframe.frame-index-manifest/v1"
FRAME_PREVIEW_VERSION = "coframe.frame-preview/v1"
MAX_PREVIEW_BYTES = 16 * 1024 * 1024
INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1

__all__ = [
    "FRAME_INDEX_VERSION",
    "FrameAsset",
    "FrameIndexError",
    "FrameIndexRecord",
    "FrameIndexStore",
    "FramePreview",
    "benchmark_frame_navigation",
    "build_all_frame_indexes",
    "build_frame_records",
    "format_media_time_us",
    "frame_store_for_assets",
    "media_ticks_to_us",
    "parse_seconds_to_us",
    "probe_frame_records",
]


class FrameIndexError(RuntimeError):
    """Raised when displayed-frame PTS data cannot support exact navigation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class FrameAsset:
    asset_id: str
    source_sha256: str
    media_path: Path


@dataclass(frozen=True, slots=True)
class FramePreview:
    record: FrameIndexRecord
    image_bytes: bytes
    image_sha256: str
    decoded_pts: int
    cache_hit: bool
    render_duration_seconds: float


def _parse_optional_int(value: object) -> int | None:
    if value in (None, "", "N/A"):
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError) as exc:
        raise FrameIndexError("INVALID_PTS_FIELD", "Frame timestamp is not an integer") from exc


def format_media_time_us(value: int) -> str:
    sign = "-" if value < 0 else ""
    absolute = abs(value)
    seconds, microseconds = divmod(absolute, 1_000_000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}.{microseconds:06d}"


def _round_ratio_half_away(numerator: int, denominator: int) -> int:
    quotient, remainder = divmod(abs(numerator), denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return quotient if numerator >= 0 else -quotient


def _ticks_to_us(ticks: int, time_base: TimeBase) -> int:
    value = _round_ratio_half_away(
        ticks * time_base.num * 1_000_000,
        time_base.den,
    )
    if value < INT64_MIN or value > INT64_MAX:
        raise FrameIndexError("TIME_OVERFLOW", "Frame timestamp exceeds signed int64 microseconds")
    return value


def media_ticks_to_us(ticks: int, time_base: TimeBase) -> int:
    return _ticks_to_us(ticks, time_base)


def parse_seconds_to_us(value: str) -> int:
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise FrameIndexError("INVALID_RELATIVE_TIME", "Relative time is not a decimal") from exc
    if not parsed.is_finite():
        raise FrameIndexError("INVALID_RELATIVE_TIME", "Relative time must be finite")
    result = int(parsed * 1_000_000)
    if result < INT64_MIN or result > INT64_MAX:
        raise FrameIndexError("TIME_OVERFLOW", "Relative time exceeds signed int64 microseconds")
    return result


def frame_record_from_probe_row(
    *,
    asset_id: str,
    source_sha256: str,
    stream_index: int,
    frame_index: int,
    time_base: TimeBase,
    first_pts: int,
    row: dict[str, Any],
) -> FrameIndexRecord:
    pts = _parse_optional_int(row.get("pts"))
    best_effort = _parse_optional_int(row.get("best_effort_timestamp"))
    if pts is None:
        raise FrameIndexError(
            "MISSING_ORIGINAL_PTS",
            f"frame_index={frame_index} has no original integer PTS",
        )
    presentation_us = _ticks_to_us(pts, time_base)
    relative_us = _ticks_to_us(pts - first_pts, time_base)
    duration_pts = _parse_optional_int(row.get("duration"))
    if duration_pts is None:
        duration_pts = _parse_optional_int(row.get("pkt_duration"))
    duration_us = (
        None if duration_pts is None or duration_pts < 0 else _ticks_to_us(duration_pts, time_base)
    )
    return FrameIndexRecord(
        schema_version="coframe.frame-index/v1",
        asset_id=asset_id,
        source_sha256=source_sha256,
        stream_index=stream_index,
        frame_index=frame_index,
        pts=pts,
        best_effort_timestamp=best_effort,
        time_base_num=time_base.num,
        time_base_den=time_base.den,
        presentation_time=format_media_time_us(presentation_us),
        presentation_time_us=presentation_us,
        relative_time=format_media_time_us(relative_us),
        relative_time_us=relative_us,
        duration_pts=duration_pts,
        duration_us=duration_us,
        key_frame=bool(row.get("key_frame") == 1),
        picture_type=(
            str(row["pict_type"]) if row.get("pict_type") not in {None, "", "N/A"} else None
        ),
        timestamp_provenance="SOURCE_PTS",
    )


def build_frame_records(
    *,
    asset_id: str,
    source_sha256: str,
    stream_index: int,
    time_base: TimeBase,
    rows: list[dict[str, Any]],
) -> list[FrameIndexRecord]:
    if not rows:
        raise FrameIndexError("NO_DECODED_FRAMES", "FFprobe returned no displayed video frames")
    parsed_pts: list[int] = []
    for frame_index, row in enumerate(rows):
        pts = _parse_optional_int(row.get("pts"))
        if pts is None:
            raise FrameIndexError(
                "MISSING_ORIGINAL_PTS",
                f"frame_index={frame_index} has no original integer PTS",
            )
        parsed_pts.append(pts)
    if len(set(parsed_pts)) != len(parsed_pts):
        raise FrameIndexError("DUPLICATE_PTS", "Displayed frame PTS contains duplicates")
    if any(right <= left for left, right in pairwise(parsed_pts)):
        raise FrameIndexError("NON_MONOTONIC_PTS", "Displayed frame PTS is not strictly increasing")
    first_pts = parsed_pts[0]
    return [
        frame_record_from_probe_row(
            asset_id=asset_id,
            source_sha256=source_sha256,
            stream_index=stream_index,
            frame_index=frame_index,
            time_base=time_base,
            first_pts=first_pts,
            row=row,
        )
        for frame_index, row in enumerate(rows)
    ]


def probe_frame_records(
    asset: FrameAsset,
    toolchain: MediaToolchain,
) -> list[FrameIndexRecord]:
    base = toolchain.probe_json(
        asset.media_path,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=index,time_base",
        ],
        timeout_seconds=60,
    )
    streams = base.get("streams")
    if not isinstance(streams, list) or not streams or not isinstance(streams[0], dict):
        raise FrameIndexError("NO_VIDEO_STREAM", "No displayed video stream is available")
    stream = streams[0]
    stream_index = stream.get("index")
    if not isinstance(stream_index, int):
        raise FrameIndexError("INVALID_STREAM_INDEX", "Video stream index is unavailable")
    time_base_text = str(stream.get("time_base") or "")
    match = re.fullmatch(r"(\d+)/(\d+)", time_base_text)
    if match is None:
        raise FrameIndexError("INVALID_TIME_BASE", "Video time base is missing or invalid")
    time_base = TimeBase(num=int(match.group(1)), den=int(match.group(2)))
    frame_data = toolchain.probe_json(
        asset.media_path,
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            (
                "frame=pts,best_effort_timestamp,best_effort_timestamp_time,"
                "duration,pkt_duration,key_frame,pict_type"
            ),
            "-show_frames",
        ],
        timeout_seconds=300,
    )
    rows = frame_data.get("frames")
    if not isinstance(rows, list):
        raise FrameIndexError("INVALID_FRAME_PROBE", "FFprobe frame output is malformed")
    if any(not isinstance(row, dict) for row in rows):
        raise FrameIndexError("INVALID_FRAME_PROBE", "FFprobe frame row is malformed")
    return build_frame_records(
        asset_id=asset.asset_id,
        source_sha256=asset.source_sha256,
        stream_index=stream_index,
        time_base=time_base,
        rows=rows,
    )


class FrameIndexStore:
    """Lazy, persistent frame index and exact preview provider."""

    def __init__(
        self,
        dataset_paths: DatasetPaths,
        toolchain: MediaToolchain,
        assets: dict[str, FrameAsset],
        *,
        index_root: Path | None = None,
        preview_root: Path | None = None,
        frozen_index_hashes: dict[str, str] | None = None,
    ) -> None:
        self.paths = dataset_paths
        self.toolchain = toolchain
        self.assets = assets
        self.index_root = index_root or dataset_paths.frame_indexes
        self.preview_root = preview_root or dataset_paths.frame_previews
        self.frozen_index_hashes = frozen_index_hashes
        self._cache: dict[str, list[FrameIndexRecord]] = {}
        self._lock = threading.RLock()

    def frame_records(self, asset_id: str) -> list[FrameIndexRecord]:
        asset = self._asset(asset_id)
        with self._lock, self._verified_source(asset) as source:
            return self._frame_records(asset, source)

    @staticmethod
    @contextmanager
    def _verified_source(asset: FrameAsset) -> Iterator[VerifiedSource]:
        try:
            source = VerifiedSource.verify(asset.media_path, asset.source_sha256)
            yield source
            source.check_identity()
        except SourceIntegrityError as exc:
            raise FrameIndexError(
                exc.code, f"Source integrity check failed for {asset.asset_id}"
            ) from exc

    def _frame_records(self, asset: FrameAsset, source: VerifiedSource) -> list[FrameIndexRecord]:
        asset_id = asset.asset_id
        path = self.index_root / f"{asset_id}.jsonl"
        if self.frozen_index_hashes is not None:
            return self._frozen_frame_records(asset, path)
        cached = self._cache.get(asset_id)
        if cached is not None:
            return cached
        with cache_file_lock(self.index_root / ".cache.lock"):
            source.check_identity()
            if path.is_file():
                cached_records = self._validated_cached_records(asset, path)
                if cached_records is not None:
                    self._cache[asset_id] = cached_records
                    return cached_records
            try:
                rebuilt_records = probe_frame_records(asset, self.toolchain)
            finally:
                source.reverify()
            write_jsonl(path, [record.model_dump(mode="json") for record in rebuilt_records])
            self._update_manifest(asset_id, path, rebuilt_records)
            validated_records = self._validated_cached_records(asset, path)
            if validated_records is None:
                raise FrameIndexError(
                    "CACHE_REBUILD_INVALID",
                    f"Regenerated frame index for {asset_id} failed complete validation",
                )
            self._cache[asset_id] = validated_records
            return validated_records

    def _frozen_frame_records(self, asset: FrameAsset, path: Path) -> list[FrameIndexRecord]:
        expected = (self.frozen_index_hashes or {}).get(asset.asset_id)
        try:
            if expected is not None and sha256_file(path) == expected:
                cached = self._cache.get(asset.asset_id)
                if cached is not None:
                    return cached
                records = self._validated_cached_records(asset, path, expected_sha256=expected)
                if records is not None and sha256_file(path) == expected:
                    self._cache[asset.asset_id] = records
                    return records
        except OSError as exc:
            raise FrameIndexError(
                "FROZEN_FRAME_INDEX_INVALID", f"Frozen frame index unavailable for {asset.asset_id}"
            ) from exc
        raise FrameIndexError(
            "FROZEN_FRAME_INDEX_INVALID",
            f"Frozen frame index failed validation for {asset.asset_id}",
        )

    def get(self, asset_id: str, frame_index: int) -> FrameIndexRecord:
        return self._get_record(self.frame_records(asset_id), frame_index)

    @staticmethod
    def _get_record(records: list[FrameIndexRecord], frame_index: int) -> FrameIndexRecord:
        if frame_index < 0 or frame_index >= len(records):
            raise FrameIndexError(
                "FRAME_INDEX_OUT_OF_RANGE",
                f"frame_index must be in [0,{len(records) - 1}]",
            )
        return records[frame_index]

    def nearest(self, asset_id: str, relative_time_us: int) -> FrameIndexRecord:
        return self._nearest_record(self.frame_records(asset_id), relative_time_us)

    @staticmethod
    def _nearest_record(records: list[FrameIndexRecord], relative_time_us: int) -> FrameIndexRecord:
        times = [record.relative_time_us for record in records]
        position = bisect.bisect_left(times, relative_time_us)
        if position <= 0:
            return records[0]
        if position >= len(records):
            return records[-1]
        before = records[position - 1]
        after = records[position]
        if abs(relative_time_us - before.relative_time_us) <= abs(
            after.relative_time_us - relative_time_us
        ):
            return before
        return after

    def summary(self, asset_id: str) -> dict[str, object]:
        records = self.frame_records(asset_id)
        first = records[0]
        last = records[-1]
        return {
            "asset_id": asset_id,
            "source_sha256": first.source_sha256,
            "stream_index": first.stream_index,
            "frame_count": len(records),
            "first_pts": first.pts,
            "last_pts": last.pts,
            "time_base_num": first.time_base_num,
            "time_base_den": first.time_base_den,
            "first_presentation_time": first.presentation_time,
            "last_presentation_time": last.presentation_time,
            "first_relative_time_us": first.relative_time_us,
            "last_relative_time_us": last.relative_time_us,
            "frame_identity_version": FRAME_INDEX_VERSION,
        }

    def preview(self, asset_id: str, frame_index: int) -> FramePreview:
        asset = self._asset(asset_id)
        with self._lock, self._verified_source(asset) as source:
            records = self._frame_records(asset, source)
            record = self._get_record(records, frame_index)
            return self._preview_locked(asset, source, record, records)

    def preview_at(self, asset_id: str, relative_time_us: int) -> FramePreview:
        asset = self._asset(asset_id)
        with self._lock, self._verified_source(asset) as source:
            records = self._frame_records(asset, source)
            record = self._nearest_record(records, relative_time_us)
            return self._preview_locked(asset, source, record, records)

    def _preview_locked(
        self,
        asset: FrameAsset,
        source: VerifiedSource,
        record: FrameIndexRecord,
        records: list[FrameIndexRecord],
    ) -> FramePreview:
        asset_id = asset.asset_id
        frame_index = record.frame_index
        preview_path = self.preview_root / asset_id / f"{frame_index:08d}.png"
        with cache_file_lock(preview_path.parent / ".cache.lock"):
            source.check_identity()
            return self._read_or_render_preview(preview_path, source, record, records)

    def _read_or_render_preview(
        self,
        preview_path: Path,
        source: VerifiedSource,
        record: FrameIndexRecord,
        records: list[FrameIndexRecord],
    ) -> FramePreview:
        metadata_path = preview_path.with_suffix(".json")
        cached = self._cached_preview(preview_path, metadata_path, record)
        if cached is not None:
            return cached
        try:
            image_bytes, decoded_pts, duration = self._render(source.path, record, records)
        finally:
            source.reverify()
        write_bytes_atomic(preview_path, [image_bytes])
        image_sha256 = hashlib.sha256(image_bytes).hexdigest()
        write_json(
            metadata_path,
            {
                "schema_version": FRAME_PREVIEW_VERSION,
                "asset_id": record.asset_id,
                "source_sha256": record.source_sha256,
                "frame_index": record.frame_index,
                "source_pts": record.pts,
                "decoded_pts": decoded_pts,
                "time_base_num": record.time_base_num,
                "time_base_den": record.time_base_den,
                "image_sha256": image_sha256,
                "generated_at_utc": datetime.now(UTC).isoformat(),
            },
        )
        return FramePreview(
            record=record,
            image_bytes=image_bytes,
            image_sha256=image_sha256,
            decoded_pts=decoded_pts,
            cache_hit=False,
            render_duration_seconds=duration,
        )

    def _asset(self, asset_id: str) -> FrameAsset:
        asset = self.assets.get(asset_id)
        if asset is None:
            raise FrameIndexError("ASSET_NOT_FOUND", "Asset is not in the annotation work packet")
        return asset

    @staticmethod
    def _cached_preview(
        preview_path: Path,
        metadata_path: Path,
        record: FrameIndexRecord,
    ) -> FramePreview | None:
        try:
            metadata = read_json(metadata_path)
            with preview_path.open("rb") as handle:
                image_bytes = handle.read(MAX_PREVIEW_BYTES + 1)
        except (OSError, ValueError):
            return None
        image_sha256 = hashlib.sha256(image_bytes).hexdigest()
        if (
            isinstance(metadata, dict)
            and len(image_bytes) <= MAX_PREVIEW_BYTES
            and image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
            and metadata.get("schema_version") == FRAME_PREVIEW_VERSION
            and metadata.get("asset_id") == record.asset_id
            and metadata.get("source_sha256") == record.source_sha256
            and metadata.get("frame_index") == record.frame_index
            and metadata.get("source_pts") == record.pts
            and metadata.get("decoded_pts") == record.pts
            and metadata.get("time_base_num") == record.time_base_num
            and metadata.get("time_base_den") == record.time_base_den
            and metadata.get("image_sha256") == image_sha256
        ):
            return FramePreview(record, image_bytes, image_sha256, record.pts, True, 0.0)
        return None

    def _validated_cached_records(
        self,
        asset: FrameAsset,
        index_path: Path,
        *,
        expected_sha256: str | None = None,
    ) -> list[FrameIndexRecord] | None:
        manifest_path = self.index_root / "manifest.json"
        if not manifest_path.is_file():
            return None
        try:
            manifest = read_json(manifest_path)
            if (
                not isinstance(manifest, dict)
                or manifest.get("schema_version") != FRAME_INDEX_MANIFEST_VERSION
            ):
                return None
            entries = manifest.get("entries")
            if not isinstance(entries, dict):
                return None
            raw_summary = entries.get(asset.asset_id)
            if not isinstance(raw_summary, dict):
                return None
            summary = FrameIndexSummary.model_validate(raw_summary)
            if summary.asset_id != asset.asset_id:
                return None
            if summary.source_sha256 != asset.source_sha256:
                return None
            if expected_sha256 is not None and summary.index_sha256 != expected_sha256:
                return None
            if summary.index_sha256 != sha256_file(index_path):
                return None
            rows = read_jsonl(index_path)
            records = [FrameIndexRecord.model_validate(row) for row in rows]
        except (OSError, TypeError, ValueError):
            return None
        if not records:
            return None
        first_pts = records[0].pts
        previous_pts: int | None = None
        for expected_index, record in enumerate(records):
            if record.asset_id != asset.asset_id:
                return None
            if record.source_sha256 != asset.source_sha256:
                return None
            if record.stream_index != summary.stream_index:
                return None
            if (
                record.time_base_num != summary.time_base_num
                or record.time_base_den != summary.time_base_den
            ):
                return None
            if record.frame_index != expected_index:
                return None
            if previous_pts is not None and record.pts <= previous_pts:
                return None
            if record.timestamp_provenance != "SOURCE_PTS":
                return None
            time_base = TimeBase(num=record.time_base_num, den=record.time_base_den)
            expected_presentation_us = media_ticks_to_us(record.pts, time_base)
            expected_relative_us = media_ticks_to_us(record.pts - first_pts, time_base)
            if record.presentation_time_us != expected_presentation_us:
                return None
            if record.presentation_time != format_media_time_us(expected_presentation_us):
                return None
            if record.relative_time_us != expected_relative_us:
                return None
            if record.relative_time != format_media_time_us(expected_relative_us):
                return None
            if record.duration_pts is not None:
                expected_duration_us = (
                    media_ticks_to_us(record.duration_pts, time_base)
                    if record.duration_pts >= 0
                    else None
                )
                if record.duration_us != expected_duration_us:
                    return None
            previous_pts = record.pts
        first = records[0]
        last = records[-1]
        if summary.frame_count != len(records):
            return None
        if summary.first_pts != first.pts or summary.last_pts != last.pts:
            return None
        if summary.stream_index != first.stream_index:
            return None
        if (
            summary.time_base_num != first.time_base_num
            or summary.time_base_den != first.time_base_den
        ):
            return None
        return records

    def _render(
        self,
        media_path: Path,
        record: FrameIndexRecord,
        records: list[FrameIndexRecord],
    ) -> tuple[bytes, int, float]:
        prior_keyframes = [item for item in records[: record.frame_index + 1] if item.key_frame]
        seek_pts = prior_keyframes[-1].pts if prior_keyframes else records[0].pts
        seek_seconds = Fraction(
            (seek_pts - records[0].pts) * record.time_base_num,
            record.time_base_den,
        )
        started = time.perf_counter()
        attempts: list[str | None] = [
            f"{float(seek_seconds):.9f}",
            None,
        ]
        last_error = ""
        for seek_value in attempts:
            arguments = ["-hide_banner", "-nostdin", "-v", "info"]
            if seek_value is not None:
                arguments.extend(["-ss", seek_value])
            arguments.extend(
                [
                    "-i",
                    str(media_path),
                    "-copyts",
                    "-map",
                    "0:v:0",
                    "-vf",
                    (
                        f"select=eq(pts\\,{record.pts}),showinfo,"
                        "scale=1280:1280:force_original_aspect_ratio=decrease"
                    ),
                    "-frames:v",
                    "1",
                    "-fps_mode",
                    "passthrough",
                    "-c:v",
                    "png",
                    "-f",
                    "image2pipe",
                    "pipe:1",
                ]
            )
            try:
                completed = self.toolchain.run(
                    arguments,
                    timeout_seconds=120,
                    text=False,
                )
            except Exception as exc:
                last_error = str(exc)
                continue
            stdout = completed.stdout if isinstance(completed.stdout, bytes) else b""
            stderr = (
                completed.stderr.decode("utf-8", errors="replace")
                if isinstance(completed.stderr, bytes)
                else str(completed.stderr)
            )
            if completed.returncode != 0 or not stdout.startswith(b"\x89PNG\r\n\x1a\n"):
                last_error = "FFmpeg did not produce a PNG frame"
                continue
            if len(stdout) > MAX_PREVIEW_BYTES:
                last_error = "Rendered frame exceeds preview size limit"
                continue
            matches = re.findall(r"\] n:\s*\d+ pts:\s*(-?\d+)", stderr)
            if not matches or int(matches[-1]) != record.pts:
                last_error = "Decoded frame PTS does not match indexed source PTS"
                continue
            duration = time.perf_counter() - started
            return stdout, int(matches[-1]), duration
        raise FrameIndexError("FRAME_RENDER_FAILED", f"Exact frame render failed: {last_error}")

    def _update_manifest(
        self,
        asset_id: str,
        index_path: Path,
        records: list[FrameIndexRecord],
    ) -> None:
        manifest_path = self.index_root / "manifest.json"
        generated_at = datetime.now(UTC)
        manifest: dict[str, Any]
        if manifest_path.is_file():
            try:
                loaded_manifest = read_json(manifest_path)
            except (OSError, ValueError):
                loaded_manifest = None
            if (
                isinstance(loaded_manifest, dict)
                and loaded_manifest.get("schema_version") == FRAME_INDEX_MANIFEST_VERSION
                and isinstance(loaded_manifest.get("entries"), dict)
            ):
                valid_entries: dict[str, object] = {}
                for other_asset_id, raw_entry in loaded_manifest["entries"].items():
                    if other_asset_id == asset_id:
                        continue
                    try:
                        FrameIndexSummary.model_validate(raw_entry)
                    except (TypeError, ValueError):
                        continue
                    valid_entries[str(other_asset_id)] = raw_entry
                manifest = {
                    "schema_version": FRAME_INDEX_MANIFEST_VERSION,
                    "generated_at_utc": generated_at.isoformat(),
                    "entries": valid_entries,
                }
            else:
                manifest = {
                    "schema_version": FRAME_INDEX_MANIFEST_VERSION,
                    "generated_at_utc": generated_at.isoformat(),
                    "entries": {},
                }
        else:
            manifest = {
                "schema_version": FRAME_INDEX_MANIFEST_VERSION,
                "generated_at_utc": generated_at.isoformat(),
                "entries": {},
            }
        first = records[0]
        last = records[-1]
        manifest["generated_at_utc"] = generated_at.isoformat()
        manifest["entries"][asset_id] = FrameIndexSummary(
            schema_version="coframe.frame-index-summary/v1",
            asset_id=asset_id,
            source_sha256=first.source_sha256,
            stream_index=first.stream_index,
            frame_count=len(records),
            first_pts=first.pts,
            last_pts=last.pts,
            time_base_num=first.time_base_num,
            time_base_den=first.time_base_den,
            index_sha256=sha256_file(index_path),
            generated_at_utc=generated_at,
            ffprobe_version=self.toolchain.ffprobe_version,
        ).model_dump(mode="json")
        write_json(manifest_path, manifest)


def build_all_frame_indexes(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
    *,
    asset_ids: set[str] | None = None,
) -> dict[str, object]:
    store = frame_store_for_assets(paths, toolchain, asset_ids=asset_ids)
    summaries = [store.summary(asset_id) for asset_id in sorted(store.assets)]
    return {
        "schema_version": "coframe.frame-index-build/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "asset_count": len(summaries),
        "summaries": summaries,
    }


def frame_store_for_assets(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
    *,
    asset_ids: set[str] | None = None,
) -> FrameIndexStore:
    manifest = read_json(paths.manifest)
    assets = {asset["asset_id"]: asset for asset in manifest["assets"]}
    frame_assets = {
        item["asset_id"]: FrameAsset(
            asset_id=item["asset_id"],
            source_sha256=str(assets[item["asset_id"]]["sha256"]),
            media_path=resolve_asset_path(
                paths.repo_root,
                DatasetAsset.model_validate(assets[item["asset_id"]]),
            ),
        )
        for item in assets.values()
        if asset_ids is None or item["asset_id"] in asset_ids
    }
    return FrameIndexStore(paths, toolchain, frame_assets)


def benchmark_frame_navigation(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
    asset_ids: list[str],
) -> dict[str, object]:
    store = frame_store_for_assets(paths, toolchain, asset_ids=set(asset_ids))
    results = []
    for asset_id in asset_ids:
        index_started = time.perf_counter()
        summary = store.summary(asset_id)
        index_load_seconds = time.perf_counter() - index_started
        raw_frame_count = summary["frame_count"]
        if not isinstance(raw_frame_count, int):
            raise FrameIndexError("INVALID_FRAME_SUMMARY", "Frame count summary is not an integer")
        frame_count = raw_frame_count
        positions = sorted(
            {
                min(frame_count - 1, max(0, round(frame_count * ratio)))
                for ratio in (0.2, 0.47, 0.82)
            }
        )
        samples = []
        for frame_index in positions:
            cold_started = time.perf_counter()
            cold = store.preview(asset_id, frame_index)
            cold_elapsed = time.perf_counter() - cold_started
            warm_started = time.perf_counter()
            warm = store.preview(asset_id, frame_index)
            warm_elapsed = time.perf_counter() - warm_started
            samples.append(
                {
                    "frame_index": frame_index,
                    "pts": cold.record.pts,
                    "time_base": (f"{cold.record.time_base_num}/{cold.record.time_base_den}"),
                    "cold_preview_seconds": cold_elapsed,
                    "warm_preview_seconds": warm_elapsed,
                    "cold_cache_hit": cold.cache_hit,
                    "warm_cache_hit": warm.cache_hit,
                    "decoded_pts": cold.decoded_pts,
                }
            )
        results.append(
            {
                "asset_id": asset_id,
                "frame_count": frame_count,
                "index_load_seconds": index_load_seconds,
                "samples": samples,
            }
        )
    return {
        "schema_version": "coframe.frame-navigation-benchmark/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "assets": results,
    }
