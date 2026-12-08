"""Authorized, bounded FFmpeg audio probing and exact PCM frame sidebands."""

from __future__ import annotations

import re
import subprocess
import threading
import time
from collections.abc import Generator, Iterator
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from queue import Empty, Full, Queue
from typing import BinaryIO, Literal

import numpy as np

from coaudio import AudioAnalysis, AudioFeatureConfig, AudioStreamMetadata, CoAudio
from coaudio.contracts import RationalTimeBase
from coaudio.features import PcmChunk
from coframe_contracts.time import TimeBase, seconds_to_us, ticks_to_us
from coframe_evaluation.shot_baselines.inputs import InputError
from coframe_evaluation.shot_baselines.supplemental import SupplementalIndex
from coframe_evaluation.shot_dataset.toolchain import (
    MediaToolchain,
    SourceIntegrityError,
    VerifiedSource,
)

LOG_LIMIT = 8192
SIDEBAND_CAPACITY = 8
LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,wav,flac"
ASHOWINFO = re.compile(
    rb"^\[ashowinfo@audio @ [0-9A-Fa-fx]+\] "
    rb"n:\s*(\d+) pts:\s*(-?[0-9]+|NOPTS) .*? "
    rb"fmt:s16 channels:(\d+) chlayout:(\S+) rate:(\d+) nb_samples:(\d+)"
)


class AudioDecodeError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class AudioRights:
    status: str
    reference: str

    def __post_init__(self) -> None:
        if self.status != "ACCEPTED":
            raise AudioDecodeError("AUDIO_NOT_AUTHORIZED")
        if not self.reference.strip():
            raise AudioDecodeError("AUDIO_AUTHORIZATION_REFERENCE_MISSING")


@dataclass(frozen=True, slots=True)
class AudioProbe:
    path: Path
    verified_source: VerifiedSource
    metadata: AudioStreamMetadata | None
    selected_audio_stream_index: int | None
    source_audio_stream_count: int
    container_format: str


@dataclass(frozen=True, slots=True)
class _Sideband:
    frame_index: int
    pts: int
    sample_count: int


def _parse_time_base(value: object) -> tuple[int, int] | None:
    if not isinstance(value, str) or "/" not in value:
        return None
    left, right = value.split("/", 1)
    if not left.lstrip("-").isdigit() or not right.isdigit():
        return None
    numerator, denominator = int(left), int(right)
    return (numerator, denominator) if numerator > 0 and denominator > 0 else None


def _parse_optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except ValueError:
        return None


def _seconds_to_us(value: object) -> int | None:
    if value is None:
        return None
    try:
        return seconds_to_us(str(value))
    except (ArithmeticError, ValueError):
        return None


def probe_audio(
    path: Path,
    *,
    asset_id: str,
    source_sha256: str,
    tools: MediaToolchain,
    rights: AudioRights,
    video_first_pts: int,
    video_time_base_num: int,
    video_time_base_den: int,
    video_index: SupplementalIndex | None = None,
    selected_audio_stream_index: int | None = None,
    timeout_seconds: int = 120,
) -> AudioProbe:
    if rights.status != "ACCEPTED":
        raise AudioDecodeError("AUDIO_NOT_AUTHORIZED")
    try:
        verified = VerifiedSource.verify(path, source_sha256)
    except SourceIntegrityError as exc:
        raise AudioDecodeError(exc.code) from exc
    document = tools.probe_json(
        path,
        ["-show_streams", "-show_format"],
        timeout_seconds=timeout_seconds,
    )
    streams = document.get("streams")
    format_info = document.get("format")
    if not isinstance(streams, list) or not isinstance(format_info, dict):
        raise AudioDecodeError("AUDIO_PROBE_INVALID")
    format_name = str(format_info.get("format_name", ""))
    allowed = {"mov", "mp4", "matroska", "webm", "ogg", "wav", "flac"}
    if not (set(format_name.split(",")) & allowed):
        raise AudioDecodeError("UNSUPPORTED_AUDIO_CONTAINER")
    audio_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "audio"
    ]
    if selected_audio_stream_index is None:
        selected = audio_streams[0] if audio_streams else None
    else:
        selected = next(
            (
                stream
                for stream in audio_streams
                if _parse_optional_int(stream.get("index")) == selected_audio_stream_index
            ),
            None,
        )
        if selected is None:
            raise AudioDecodeError("AUDIO_STREAM_NOT_FOUND")
    if selected is None:
        return AudioProbe(
            path=path,
            verified_source=verified,
            metadata=None,
            selected_audio_stream_index=None,
            source_audio_stream_count=0,
            container_format=format_name,
        )
    supplied_origin = Fraction(video_first_pts * video_time_base_num, video_time_base_den)
    origin_kind: Literal["VERIFIED_FRAME_INDEX", "VERIFIED_FIRST_FRAME", "AUDIO_ONLY_ZERO"]
    index_sha256 = None
    video_stream = next(
        (row for row in streams if isinstance(row, dict) and row.get("codec_type") == "video"),
        None,
    )
    if video_index is not None:
        try:
            with closing(video_index.records()) as frames:
                first_frame = next(frames)
        except (InputError, OSError, ValueError, StopIteration) as exc:
            raise AudioDecodeError("AUDIO_VIDEO_INDEX_INVALID") from exc
        actual_origin = Fraction(
            first_frame.pts * first_frame.time_base_num, first_frame.time_base_den
        )
        indexed_stream = next(
            (
                row
                for row in streams
                if isinstance(row, dict)
                and _parse_optional_int(row.get("index")) == first_frame.source_stream_index
                and row.get("codec_type") == "video"
            ),
            None,
        )
        if (
            first_frame.asset_id != asset_id
            or first_frame.source_sha256 != source_sha256
            or actual_origin != supplied_origin
            or indexed_stream is None
            or _parse_time_base(indexed_stream.get("time_base"))
            != (first_frame.time_base_num, first_frame.time_base_den)
        ):
            raise AudioDecodeError("AUDIO_VIDEO_INDEX_ORIGIN_MISMATCH")
        origin_kind = "VERIFIED_FRAME_INDEX"
        index_sha256 = video_index.summary.index_sha256
    elif video_stream is not None:
        video_index_number = _parse_optional_int(video_stream.get("index"))
        actual_base = _parse_time_base(video_stream.get("time_base"))
        first_frames = tools.probe_json(
            path,
            [
                "-select_streams",
                str(video_index_number),
                "-read_intervals",
                "%+#64",
                "-show_frames",
                "-show_entries",
                "frame=pts",
            ],
            timeout_seconds=timeout_seconds,
        ).get("frames")
        first_pts = (
            _parse_optional_int(first_frames[0].get("pts"))
            if isinstance(first_frames, list) and first_frames and isinstance(first_frames[0], dict)
            else None
        )
        if (
            first_pts is None
            or actual_base is None
            or Fraction(first_pts * actual_base[0], actual_base[1]) != supplied_origin
        ):
            raise AudioDecodeError("AUDIO_VIDEO_FIRST_FRAME_ORIGIN_MISMATCH")
        origin_kind = "VERIFIED_FIRST_FRAME"
    else:
        if supplied_origin:
            raise AudioDecodeError("AUDIO_ONLY_ORIGIN_MUST_BE_ZERO")
        origin_kind = "AUDIO_ONLY_ZERO"
    stream_index = _parse_optional_int(selected.get("index"))
    sample_rate = _parse_optional_int(selected.get("sample_rate"))
    channels = _parse_optional_int(selected.get("channels"))
    codec = str(selected.get("codec_name") or "")
    time_base = _parse_time_base(selected.get("time_base"))
    if (
        stream_index is None
        or stream_index < 0
        or sample_rate is None
        or sample_rate <= 0
        or channels is None
        or channels not in (1, 2)
        or not codec
    ):
        raise AudioDecodeError("AUDIO_STREAM_UNSUPPORTED")
    packets = tools.probe_json(
        path,
        [
            "-select_streams",
            f"a:{audio_streams.index(selected)}",
            "-show_packets",
            "-read_intervals",
            "%+#1",
        ],
        timeout_seconds=timeout_seconds,
    )
    packet_rows = packets.get("packets")
    first_packet = (
        packet_rows[0]
        if isinstance(packet_rows, list) and packet_rows and isinstance(packet_rows[0], dict)
        else {}
    )
    first_pts = _parse_optional_int(first_packet.get("pts"))
    first_dts = _parse_optional_int(first_packet.get("dts"))
    packet_time_base = _parse_time_base(first_packet.get("time_base"))
    stream_start_pts = _parse_optional_int(selected.get("start_pts"))
    stream_start_time_us = _seconds_to_us(selected.get("start_time"))
    container_start_time_us = _seconds_to_us(format_info.get("start_time"))
    priming: Literal["NOT_APPLICABLE", "OBSERVED", "NOT_OBSERVED"] = "NOT_APPLICABLE"
    if codec.startswith("aac"):
        priming = (
            "OBSERVED"
            if (first_pts is not None and first_pts < 0)
            or (first_dts is not None and first_dts < 0)
            else "NOT_OBSERVED"
        )
    edit_list: Literal["NOT_INSPECTED", "CONTAINER_REPORTED", "NOT_OBSERVED"] = (
        "CONTAINER_REPORTED"
        if (stream_start_pts not in (None, 0))
        or (stream_start_time_us not in (None, 0))
        or (container_start_time_us not in (None, 0))
        else "NOT_OBSERVED"
    )
    metadata = AudioStreamMetadata(
        asset_id=asset_id,
        source_sha256=source_sha256,
        audio_stream_index=stream_index,
        source_codec=codec,
        source_sample_rate_hz=sample_rate,
        source_channels=channels,
        source_channel_layout=(
            str(selected["channel_layout"]) if selected.get("channel_layout") else None
        ),
        source_stream_start_pts=stream_start_pts,
        source_stream_time_base=(
            RationalTimeBase(num=time_base[0], den=time_base[1]) if time_base else None
        ),
        source_stream_start_time_us=stream_start_time_us,
        source_duration_us=_seconds_to_us(selected.get("duration")),
        first_audio_packet_pts=first_pts,
        first_audio_packet_dts=first_dts,
        audio_packet_time_base=(
            RationalTimeBase(num=packet_time_base[0], den=packet_time_base[1])
            if packet_time_base
            else None
        ),
        container_start_time_us=container_start_time_us,
        video_first_pts=video_first_pts,
        video_time_base=RationalTimeBase(
            num=video_time_base_num,
            den=video_time_base_den,
        ),
        video_first_time_us=ticks_to_us(
            video_first_pts, TimeBase(video_time_base_num, video_time_base_den)
        ),
        video_origin_kind=origin_kind,
        video_index_sha256=index_sha256,
        downmix_method="identity-mono/v1" if channels == 1 else "equal-weight-stereo/v1",
        aac_priming_evidence=priming,
        edit_list_evidence=edit_list,
        authorization_reference=rights.reference,
    )
    return AudioProbe(
        path=path,
        verified_source=verified,
        metadata=metadata,
        selected_audio_stream_index=stream_index,
        source_audio_stream_count=len(audio_streams),
        container_format=format_name,
    )


def _log_lines(pipe: BinaryIO) -> Iterator[bytes]:
    while line := pipe.readline(LOG_LIMIT):
        if len(line) == LOG_LIMIT and not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = pipe.readline(LOG_LIMIT)
        else:
            yield line


def _sidebands(
    pipe: BinaryIO,
    queue: Queue[_Sideband | AudioDecodeError | None],
    stop: threading.Event,
) -> None:
    def put(value: _Sideband | AudioDecodeError | None) -> None:
        while not stop.is_set():
            try:
                queue.put(value, timeout=0.05)
            except Full:
                continue
            return

    try:
        for line in _log_lines(pipe):
            match = ASHOWINFO.match(line)
            if match is None:
                continue
            frame_index, pts, channels, _layout, rate, samples = match.groups()
            if pts == b"NOPTS":
                raise ValueError("CoAudio sideband has no PTS")
            if (
                int(channels) != 1
                or int(rate) != 16000
                or int(samples) <= 0
                or int(samples) > 65536
            ):
                raise AudioDecodeError("AUDIO_SIDEBAND_FORMAT_MISMATCH")
            put(_Sideband(int(frame_index), int(pts), int(samples)))
    except (OSError, ValueError) as exc:
        error = AudioDecodeError("AUDIO_SIDEBAND_INVALID")
        error.__cause__ = exc
        put(error)
        for _ in _log_lines(pipe):
            if stop.is_set():
                return
    finally:
        put(None)


def _receive(
    queue: Queue[_Sideband | AudioDecodeError | None],
    deadline: float,
) -> _Sideband | None:
    try:
        value = queue.get(timeout=max(0, deadline - time.monotonic()))
    except Empty as exc:
        raise AudioDecodeError("AUDIO_DECODE_TIMEOUT") from exc
    if isinstance(value, AudioDecodeError):
        raise value
    return value


def _decode_command(tools: MediaToolchain, path: Path, metadata: AudioStreamMetadata) -> list[str]:
    pan = "mono|c0=c0" if metadata.source_channels == 1 else "mono|c0=0.5*c0+0.5*c1"
    audio_filter = (
        "aresample=16000:async=0,"
        f"pan={pan},"
        "aformat=sample_fmts=s16:channel_layouts=mono,"
        "asettb=expr=1/16000,"
        "ashowinfo@audio"
    )
    return [
        str(tools.ffmpeg),
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-loglevel",
        "info",
        "-xerror",
        "-max_alloc",
        "268435456",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        LOCAL_FORMATS,
        "-copyts",
        "-filter_threads",
        "2",
        "-threads",
        "2",
        "-i",
        str(path),
        "-map",
        f"0:{metadata.audio_stream_index}",
        "-vn",
        "-sn",
        "-dn",
        "-af",
        audio_filter,
        "-c:a",
        "pcm_s16le",
        "-f",
        "s16le",
        "pipe:1",
    ]


def decode_pcm(
    probe: AudioProbe,
    tools: MediaToolchain,
    *,
    timeout_seconds: int = 3600,
) -> Generator[PcmChunk, None, None]:
    metadata = probe.metadata
    if metadata is None:
        return
    deadline = time.monotonic() + timeout_seconds
    command = _decode_command(tools, probe.path, metadata)
    with subprocess.Popen(  # noqa: S603
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        stdout, stderr = process.stdout, process.stderr
        assert stdout is not None and stderr is not None
        stop = threading.Event()
        expired = threading.Event()
        queue: Queue[_Sideband | AudioDecodeError | None] = Queue(SIDEBAND_CAPACITY)

        def expire() -> None:
            expired.set()
            process.kill()

        reader = threading.Thread(target=_sidebands, args=(stderr, queue, stop))
        watchdog = threading.Timer(max(0, deadline - time.monotonic()), expire)
        reader.start()
        watchdog.start()
        decoded_samples = 0
        frame_index = 0
        try:
            while (side := _receive(queue, deadline)) is not None:
                if expired.is_set():
                    raise AudioDecodeError("AUDIO_DECODE_TIMEOUT")
                if side.frame_index != frame_index:
                    raise AudioDecodeError("AUDIO_FRAME_INDEX_DISCONTINUITY")
                frame_index += 1
                byte_count = side.sample_count * 2
                raw = stdout.read(byte_count)
                if len(raw) != byte_count:
                    raise AudioDecodeError("AUDIO_PCM_PIPE_TRUNCATED")
                samples = np.frombuffer(raw, dtype="<i2").astype(np.int16, copy=True)
                yield PcmChunk(
                    samples=samples,
                    start_pts=side.pts,
                    time_base_num=1,
                    time_base_den=16000,
                    decoded_sample_index=decoded_samples,
                )
                decoded_samples += side.sample_count
            if stdout.read(1):
                raise AudioDecodeError("AUDIO_PCM_PIPE_HAS_EXTRA_DATA")
            if expired.is_set():
                raise AudioDecodeError("AUDIO_DECODE_TIMEOUT")
            if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                raise AudioDecodeError("FFMPEG_AUDIO_NONZERO_EXIT")
        finally:
            stop.set()
            watchdog.cancel()
            process.kill()
            process.wait()
            watchdog.join()
            reader.join()
            try:
                probe.verified_source.reverify()
            except SourceIntegrityError as exc:
                raise AudioDecodeError(exc.code) from exc


def analyze_authorized_audio(
    *,
    asset_id: str,
    source_sha256: str,
    path: Path,
    tools: MediaToolchain,
    rights: AudioRights,
    video_first_pts: int,
    video_time_base_num: int,
    video_time_base_den: int,
    config: AudioFeatureConfig,
    video_index: SupplementalIndex | None = None,
    selected_audio_stream_index: int | None = None,
    timeout_seconds: int = 3600,
) -> AudioAnalysis | None:
    probe = probe_audio(
        path,
        asset_id=asset_id,
        source_sha256=source_sha256,
        tools=tools,
        rights=rights,
        video_first_pts=video_first_pts,
        video_time_base_num=video_time_base_num,
        video_time_base_den=video_time_base_den,
        video_index=video_index,
        selected_audio_stream_index=selected_audio_stream_index,
    )
    if probe.metadata is None:
        return None
    with closing(decode_pcm(probe, tools, timeout_seconds=timeout_seconds)) as chunks:
        return CoAudio().run(chunks, probe.metadata, config)


__all__ = [
    "AudioDecodeError",
    "AudioProbe",
    "AudioRights",
    "analyze_authorized_audio",
    "decode_pcm",
    "probe_audio",
]
