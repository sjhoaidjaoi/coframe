"""Exact source frame and PCM adapters around the reviewed local media codecs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import cv2

from coaudio.features import PcmChunk
from coframe_backend.config import PROJECT_ROOT, Settings
from coframe_backend.media.errors import MediaError
from coframe_evaluation.coaudio.decoder import (
    AudioDecodeError,
    AudioProbe,
    AudioRights,
    decode_pcm,
    probe_audio,
)
from coframe_evaluation.shot_baselines.decode import DecodeSettings, DecodeTiming
from coframe_evaluation.shot_baselines.supplemental import (
    SupplementalAsset,
    SupplementalIndex,
    SupplementalSummary,
    decode_supplemental_asset,
)
from coframe_evaluation.shot_dataset.frames import FrameAsset, probe_frame_records
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain
from shot_baselines.contracts import FrameIdentity, FrameSample

FRAME_INDEX_SCHEMA = "coframe.analysis-frame-index/v1"
FRAME_TIME_MAP_VERSION = "phase02-relative-source-pts/v1"


@dataclass(frozen=True, slots=True)
class VideoInput:
    asset_id: str
    source_sha256: str
    source_class: str
    path: Path
    index: SupplementalIndex
    index_bytes: bytes
    frames: tuple[FrameIdentity, ...]

    @property
    def stream_index(self) -> int:
        return self.index.summary.stream_index


@dataclass(frozen=True, slots=True)
class AudioInput:
    probe: AudioProbe
    tools: MediaToolchain


class AnalysisDecoder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.tools = MediaToolchain.load(PROJECT_ROOT)
        cv2.setNumThreads(min(2, settings.media_task_threads))
        cv2.ocl.setUseOpenCL(False)

    def index_video(
        self,
        *,
        path: Path,
        asset_id: str,
        source_sha256: str,
        source_class: str,
        work_directory: Path,
    ) -> VideoInput:
        try:
            records = probe_frame_records(
                FrameAsset(asset_id=asset_id, source_sha256=source_sha256, media_path=path),
                self.tools,
            )
        except Exception as exc:
            raise MediaError(
                code="ANALYSIS_FRAME_INDEX_FAILED",
                message="Exact source frame indexing failed",
            ) from exc
        if not records or len(records) > self.settings.media_max_frame_samples:
            raise MediaError(
                code="ANALYSIS_FRAME_BUDGET",
                message="Frame index is empty or exceeds the configured budget",
            )
        index_path = work_directory / "frame-index.jsonl"
        with index_path.open("xb") as handle:
            for record in records:
                handle.write(record.model_dump_json().encode("ascii"))
                handle.write(b"\n")
        index_bytes = index_path.read_bytes()
        first, last = records[0], records[-1]
        summary = SupplementalSummary(
            asset_id=asset_id,
            source_sha256=source_sha256,
            stream_index=first.stream_index,
            frame_count=len(records),
            first_pts=first.pts,
            last_pts=last.pts,
            time_base_num=first.time_base_num,
            time_base_den=first.time_base_den,
            index_sha256=hashlib.sha256(index_bytes).hexdigest(),
            ffprobe_version=self.tools.ffprobe_version,
        )
        index = SupplementalIndex(index_path, summary)
        try:
            frames = tuple(index.records())
        except Exception as exc:
            raise MediaError(
                code="ANALYSIS_FRAME_INDEX_INVALID",
                message="Exact source frame index could not be verified",
            ) from exc
        return VideoInput(
            asset_id=asset_id,
            source_sha256=source_sha256,
            source_class=source_class,
            path=path,
            index=index,
            index_bytes=index_bytes,
            frames=frames,
        )

    def frames(
        self,
        video: VideoInput,
        *,
        timeout_seconds: int | None = None,
    ) -> Generator[FrameSample, None, None]:
        timing = DecodeTiming()
        settings = DecodeSettings(
            long_edge=480,
            timeout_seconds=min(
                timeout_seconds or self.settings.media_task_timeout_seconds,
                3600,
            ),
            threads=min(2, self.settings.media_task_threads),
        )
        asset = SupplementalAsset(
            asset_id=video.asset_id,
            path=video.path,
            index=video.index,
            synthetic=video.source_class in {"SYNTHETIC", "DERIVED"},
        )
        try:
            yield from decode_supplemental_asset(asset, self.tools, settings, timing)
        except Exception as exc:
            raise MediaError(
                code="ANALYSIS_FRAME_DECODE_FAILED",
                message="Exact source frame decode failed",
            ) from exc

    def audio(
        self,
        video: VideoInput,
        *,
        authorization_reference: str,
    ) -> AudioInput:
        first = video.frames[0]
        try:
            probe = probe_audio(
                video.path,
                asset_id=video.asset_id,
                source_sha256=video.source_sha256,
                tools=self.tools,
                rights=AudioRights("ACCEPTED", authorization_reference),
                video_first_pts=first.pts,
                video_time_base_num=first.time_base_num,
                video_time_base_den=first.time_base_den,
            )
        except AudioDecodeError as exc:
            raise MediaError(
                code=f"ANALYSIS_{exc.code}",
                message="Audio timing metadata could not be verified",
            ) from exc
        return AudioInput(probe=probe, tools=self.tools)

    def pcm(self, audio: AudioInput) -> Generator[PcmChunk, None, None]:
        try:
            yield from decode_pcm(
                audio.probe,
                audio.tools,
                timeout_seconds=self.settings.media_task_timeout_seconds,
            )
        except AudioDecodeError as exc:
            raise MediaError(
                code=f"ANALYSIS_{exc.code}",
                message="Exact source PCM decode failed",
            ) from exc

    @staticmethod
    def frame_index_document(video: VideoInput) -> bytes:
        payload = {
            "schema_version": FRAME_INDEX_SCHEMA,
            "asset_id": video.asset_id,
            "source_sha256": video.source_sha256,
            "source_stream_index": video.stream_index,
            "time_map_version": FRAME_TIME_MAP_VERSION,
            "index_sha256": video.index.summary.index_sha256,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("ascii")
