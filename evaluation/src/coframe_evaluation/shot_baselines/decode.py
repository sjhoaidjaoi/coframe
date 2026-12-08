"""Stream raw BGR and bind each payload to same-decode source and pixel sidebands."""

import re
import subprocess
import threading
import time
import zlib
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from queue import Empty, Full, Queue
from typing import BinaryIO

from coframe_evaluation.shot_dataset.toolchain import (
    MediaToolchain,
    SourceIntegrityError,
    VerifiedSource,
)
from shot_baselines.contracts import FrameMetadata, FrameSample, ImageInfo

from .inputs import AssetInput, InputError
from .preprocess import LOCAL_INPUT, Preprocessing, image_setup, probe_stream, unsupported

LOG_LIMIT = 8192
SIDEBAND_CAPACITY = 4
SHOWINFO = re.compile(rb"^\[showinfo@(source|pixels) @ [0-9A-Fa-fx]+\] (.*)")
FRAME = re.compile(rb"^n:\s*(\d+) pts:\s*(\S+).*? fmt:(\S+).*? sar:(\d+/\d+) s:(\d+)x(\d+) i:(\S)")
CONFIG = re.compile(rb"^config in time_base:\s*(\d+/\d+),")
COLOUR = re.compile(rb"^color_range:(\S+) color_space:(\S+) color_primaries:(\S+) color_trc:(\S+)")
CHECKSUM = re.compile(rb" checksum:([0-9A-F]{8}) ")


def _failed(code: str) -> InputError:
    return InputError(code, "DECODE_FAILED")


@dataclass(frozen=True, slots=True)
class DecodeSettings:
    long_edge: int = 256
    timeout_seconds: int = 120
    threads: int = 1

    def __post_init__(self) -> None:
        if not 1 <= self.long_edge <= 1024 or not 1 <= self.timeout_seconds <= 3600:
            raise ValueError("Invalid long edge or timeout")
        if not 1 <= self.threads <= 4:
            raise ValueError("Decoder threads must be in 1..4")


@dataclass(slots=True)
class DecodeTiming:
    sha256_seconds: float = 0
    probe_and_index_seconds: float = 0
    decode_seconds: float = 0


@dataclass(frozen=True, slots=True)
class Sideband:
    index: int
    pts: int
    time_base: Fraction
    checksum: int


def _log_lines(pipe: BinaryIO) -> Iterator[bytes]:
    while line := pipe.readline(LOG_LIMIT):
        if len(line) == LOG_LIMIT and not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = pipe.readline(LOG_LIMIT)
        else:
            yield line


def _sideband(pipe: BinaryIO, image: ImageInfo) -> Iterator[Sideband]:
    bases: dict[bytes, Fraction] = {}
    source: tuple[int, Fraction] | None = None
    have_colour = False
    expected_colour = tuple(
        value.encode("ascii")
        for value in (
            image.source_colour_range,
            image.source_colour_space,
            image.source_colour_primaries,
            image.source_colour_transfer,
        )
    )
    for line in _log_lines(pipe):
        log = SHOWINFO.match(line)
        if log is None:
            continue
        tag, body = log.groups()
        if config := CONFIG.match(body):
            if tag in bases:
                raise _failed("DECODE_FILTER_RECONFIGURED")
            bases[tag] = Fraction(config[1].decode("ascii"))
            if bases[tag] <= 0:
                raise _failed("DECODE_TIME_BASE_INVALID")
        elif tag == b"source" and (colour := COLOUR.match(body)):
            if source is None or have_colour:
                raise _failed("DECODE_COLOUR_SIDEBAND_ORDER")
            if colour.groups() != expected_colour:
                raise unsupported("FRAME_COLOUR_CHANGED_OR_UNPROVEN")
            have_colour = True
        elif tag == b"source" and any(
            marker in body.lower()
            for marker in (
                b"mastering display",
                b"content light",
                b"dolby vision",
                b"hdr10",
                b"display matrix",
            )
        ):
            raise unsupported("FRAME_DISPLAY_OR_HDR_METADATA_UNSUPPORTED")
        elif match := FRAME.match(body):
            ordinal, raw_pts, fmt, sar, width, height, interlace = match.groups()
            if tag not in bases or re.fullmatch(rb"-?[0-9]+", raw_pts) is None:
                raise _failed("DECODE_PTS_OR_TIME_BASE_MISSING")
            index, pts = int(ordinal), int(raw_pts)
            presentation = pts * bases[tag]
            size = (int(width), int(height))
            if tag == b"source":
                if source is not None:
                    raise _failed("DECODE_SOURCE_SIDEBAND_ORDER")
                if (
                    fmt.decode("ascii") != image.source_pixel_format
                    or size != (image.source_width, image.source_height)
                    or (
                        Fraction(sar.decode("ascii")) != Fraction(image.sar_num, image.sar_den)
                        and not (sar == b"0/1" and image.sar_num == image.sar_den)
                    )
                    or interlace != b"P"
                ):
                    raise unsupported("FRAME_FORMAT_OR_GEOMETRY_CHANGED")
                source = (index, presentation)
                have_colour = False
                continue
            checksum = CHECKSUM.search(body)
            if (
                source != (index, presentation)
                or not have_colour
                or checksum is None
                or fmt != b"bgr24"
                or sar != b"1/1"
                or size != (image.width, image.height)
            ):
                raise _failed("PIXEL_SIDEBAND_MISMATCH")
            source = None
            yield Sideband(index, pts, bases[tag], int(checksum[1], 16))
    if source is not None:
        raise _failed("DECODE_SOURCE_SIDEBAND_TRUNCATED")


def _pump(
    pipe: BinaryIO,
    image: ImageInfo,
    queue: Queue[Sideband | InputError | None],
    stop: threading.Event,
) -> None:
    def put(value: Sideband | InputError | None) -> None:
        while not stop.is_set():
            try:
                queue.put(value, timeout=0.05)
            except Full:
                continue
            return

    try:
        for value in _sideband(pipe, image):
            if stop.is_set():
                return
            put(value)
    except (InputError, OSError, ValueError) as exc:
        if not isinstance(exc, InputError):
            error = _failed("DECODE_SIDEBAND_INVALID")
            error.__cause__ = exc
            exc = error
        put(exc)
        # Keep draining until the owner terminates FFmpeg. The raw pipe may still be in use.
        for _ in _log_lines(pipe):
            if stop.is_set():
                return
    finally:
        put(None)


def _receive(queue: Queue[Sideband | InputError | None], deadline: float) -> Sideband | None:
    try:
        value = queue.get(timeout=max(0, deadline - time.monotonic()))
    except Empty as exc:
        raise _failed("DECODE_TIMEOUT") from exc
    if isinstance(value, InputError):
        raise value
    return value


def _pixels(
    command: list[str], image: ImageInfo, timeout_seconds: int
) -> Generator[tuple[Sideband, bytes], None, None]:
    deadline = time.monotonic() + timeout_seconds
    with subprocess.Popen(  # noqa: S603
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        stop = threading.Event()
        expired = threading.Event()
        queue: Queue[Sideband | InputError | None] = Queue(SIDEBAND_CAPACITY)
        stdout, stderr = process.stdout, process.stderr
        assert stdout is not None and stderr is not None

        def expire() -> None:
            expired.set()
            process.kill()

        reader = threading.Thread(target=_pump, args=(stderr, image, queue, stop))
        watchdog = threading.Timer(max(0, deadline - time.monotonic()), expire)
        reader.start()
        watchdog.start()
        size = image.width * image.height * 3
        try:
            while (side := _receive(queue, deadline)) is not None:
                pixels = stdout.read(size)
                if expired.is_set():
                    raise _failed("DECODE_TIMEOUT")
                if len(pixels) != size:
                    raise _failed("PIXEL_PIPE_TRUNCATED")
                if zlib.adler32(pixels, 0) != side.checksum:
                    raise _failed("PIXEL_CHECKSUM_MISMATCH")
                yield side, pixels
            if stdout.read(1):
                raise _failed("PIXEL_PIPE_HAS_EXTRA_DATA")
            if expired.is_set():
                raise _failed("DECODE_TIMEOUT")
            if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                raise _failed("FFMPEG_NONZERO_EXIT")
        except subprocess.TimeoutExpired as exc:
            raise _failed("DECODE_TIMEOUT") from exc
        finally:
            stop.set()
            watchdog.cancel()
            process.kill()
            process.wait()
            watchdog.join()
            reader.join()


def decode_command(
    executable: Path, asset: AssetInput, setup: Preprocessing, settings: DecodeSettings
) -> list[str]:
    return [
        str(executable),
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-loglevel",
        "info",
        "-xerror",
        "-max_alloc",
        "268435456",
        "-copyts",
        "-filter_threads",
        str(settings.threads),
        *LOCAL_INPUT,
        "-noautorotate",
        "-threads",
        str(settings.threads),
        "-i",
        str(asset.path),
        "-map",
        f"0:{asset.index.summary.stream_index}",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        setup.filters,
        "-fps_mode",
        "passthrough",
        "-noautoscale",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "1",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]


def decode_asset(
    asset: AssetInput,
    toolchain: MediaToolchain,
    settings: DecodeSettings,
    timing: DecodeTiming,
    verify_frame: Callable[[FrameSample, Sideband], None] | None = None,
) -> Generator[FrameSample, None, None]:
    """Frames are provisional until exhaustion succeeds. Close early to cancel decoding."""
    started = time.perf_counter()
    try:
        source = VerifiedSource.verify(asset.path, asset.index.summary.source_sha256)
        timing.sha256_seconds += time.perf_counter() - started
        started = time.perf_counter()
        stream = probe_stream(toolchain, source.path, asset.index, settings.timeout_seconds)
        asset.index.verify()
        setup = image_setup(stream, settings.long_edge, synthetic=asset.synthetic)
        timing.probe_and_index_seconds = time.perf_counter() - started
        source.check_identity()
        command = decode_command(toolchain.ffmpeg, asset, setup, settings)
        started = time.perf_counter()
        try:
            with (
                closing(asset.index.records()) as records,
                closing(_pixels(command, setup.image, settings.timeout_seconds)) as frames,
            ):
                for side, pixels in frames:
                    identity = next(records, None)
                    if identity is None:
                        raise _failed("DECODE_HAS_EXTRA_FRAMES")
                    if side.index != identity.frame_index or (
                        side.pts * side.time_base != identity.source_time
                    ):
                        raise _failed("DECODE_FRAME_IDENTITY_MISMATCH")
                    metadata = FrameMetadata(identity=identity, image=setup.image)
                    sample = FrameSample(metadata, pixels)
                    if verify_frame is not None:
                        verify_frame(sample, side)
                    yield sample
                if next(records, None) is not None:
                    raise _failed("DECODE_HAS_MISSING_FRAMES")
        finally:
            timing.decode_seconds = time.perf_counter() - started
        started = time.perf_counter()
        source.reverify()
        timing.sha256_seconds += time.perf_counter() - started
    except SourceIntegrityError as exc:
        raise InputError(exc.code) from exc
    except OSError as exc:
        raise _failed("DECODE_IO_ERROR") from exc
