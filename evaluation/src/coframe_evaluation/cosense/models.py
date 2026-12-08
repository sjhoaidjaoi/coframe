"""Bounded offline inference adapters for pinned public weights."""

from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import wave
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np

from coaudio.contracts import AudioAnalysisResult
from coaudio.features import PcmChunk
from coframe_evaluation.shot_dataset.toolchain import SourceIntegrityError, VerifiedSource
from cosense.contracts import (
    ModelIdentity,
    SemanticFeature,
    SemanticLabel,
    TranscriptSegment,
    Variant,
)
from cosense.speech import SpeechGrant, SpeechHypothesis, SpeechWindow, map_segments, speech_windows
from shot_baselines.contracts import FrameSample

VISION = ModelIdentity(
    name="MobileNetV2",
    version="ONNX-opset12-fp32",
    weight_sha256="c0c3f76d93fa3fd6580652a45618618a220fced18babf65774ed169de0432ad5",
    preprocessing_version="imagenet-rgb-256-center-224/v1",
    license_id="Apache-2.0",
)
WHISPER = ModelIdentity(
    name="Whisper tiny multilingual",
    version="ggml-q5_1/whisper.cpp-v1.9.5-source-build",
    weight_sha256="818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7",
    preprocessing_version="coaudio-pcm16000-12s-plus-1s-context/v1",
    license_id="MIT",
)
LABEL_DIGEST = "1f386e0d1cb6e28b9c2dac651c3dea6801e98ad1b41a14ce6bb1a093d72069f5"
WHISPER_RUNTIME = "whisper-v195-win-x64"
TIMESTAMP = r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})"
JSON_TIMESTAMP = r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
SEGMENT = re.compile(rf"^\[{TIMESTAMP} --> {TIMESTAMP}\]\s*(.+)$")
MODEL_OUTPUT_LIMIT = 512_000
MODEL_STDERR_LIMIT = 64_000
WHISPER_JSON_LIMIT = 2_000_000
ZH_LABELS = {
    "airliner": "客机",
    "beach wagon": "旅行车",
    "lakeside": "湖畔",
    "seashore": "海滨",
    "valley": "山谷",
    "volcano": "火山",
    "alp": "高山",
    "volleyball": "排球",
    "golf ball": "高尔夫球",
    "fountain": "喷泉",
    "palace": "宫殿",
    "church": "教堂",
    "viaduct": "高架桥",
    "canoe": "独木舟",
    "boathouse": "船库",
    "cliff": "悬崖",
    "water tower": "水塔",
    "traffic light": "交通信号灯",
    "street sign": "路牌",
    "marketplace": "市场",
    "greenhouse": "温室",
    "mosque": "清真寺",
    "convertible": "敞篷车",
    "wreck": "残骸",
    "breakwater": "防波堤",
    "promontory": "海角",
    "sandbar": "沙洲",
    "pier": "栈桥",
}


class ModelError(RuntimeError):
    """Stable model failure or unavailability reason."""


@dataclass(frozen=True, slots=True)
class ProcessMetrics:
    seconds: float
    sampled_peak_working_set_bytes: int | None


@dataclass(frozen=True, slots=True)
class _SpeechParse:
    hypotheses: tuple[SpeechHypothesis, ...]
    blank_records: int
    invalid_records: int
    errors: tuple[str, ...]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_longlong),
        ("job_time", ctypes.c_longlong),
        ("flags", ctypes.c_ulong),
        ("minimum_working_set", ctypes.c_size_t),
        ("maximum_working_set", ctypes.c_size_t),
        ("active_process_limit", ctypes.c_ulong),
        ("affinity", ctypes.c_size_t),
        ("priority", ctypes.c_ulong),
        ("scheduling_class", ctypes.c_ulong),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", _BasicLimits),
        ("io_counters", ctypes.c_ulonglong * 6),
        ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ]


class _WindowsJob:
    """Kill-on-close Job Object containing the complete native model process tree."""

    def __init__(self) -> None:
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        dll.CreateJobObjectW.restype = ctypes.c_void_p
        dll.SetInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_ulong,
        ]
        dll.SetInformationJobObject.restype = ctypes.c_int
        dll.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        dll.OpenProcess.restype = ctypes.c_void_p
        dll.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        dll.AssignProcessToJobObject.restype = ctypes.c_int
        dll.CloseHandle.argtypes = [ctypes.c_void_p]
        dll.CloseHandle.restype = ctypes.c_int
        self._dll = dll
        self._handle = dll.CreateJobObjectW(None, None)
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not dll.SetInformationJobObject(
            self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def attach(self, pid: int) -> None:
        process = self._dll.OpenProcess(0x0101, False, pid)
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self._dll.AssignProcessToJobObject(self._handle, process):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self._dll.CloseHandle(process)

    def close(self) -> None:
        if self._handle:
            self._dll.CloseHandle(self._handle)
            self._handle = None


def _child_environment(temporary: Path, *, python: bool = False) -> dict[str, str]:
    """Expose only process essentials and a private temporary directory."""

    allowed = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS",
    }
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    environment.update(
        {
            "TEMP": str(temporary),
            "TMP": str(temporary),
            "TMPDIR": str(temporary),
            "PYTHONNOUSERSITE": "1",
        }
    )
    if python:
        environment["PYTHONPATH"] = os.pathsep.join(sys.path)
    return environment


def _terminate_process_tree(
    process: subprocess.Popen[bytes], job: _WindowsJob | None = None
) -> None:
    if job is not None:
        job.close()
    if process.poll() is not None:
        return
    if sys.platform == "win32" and hasattr(process, "pid"):
        try:
            subprocess.run(  # noqa: S603
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],  # noqa: S607
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            process.kill()
    else:
        with suppress(ProcessLookupError):
            os.killpg(  # type: ignore[attr-defined]
                os.getpgid(process.pid),  # type: ignore[attr-defined]
                signal.SIGKILL,  # type: ignore[attr-defined]
            )


def _working_set(pid: int) -> int | None:
    if sys.platform != "win32":
        return None

    # PROCESS_MEMORY_COUNTERS is two DWORDs and eight SIZE_T fields.
    class Counters(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_ulong),
            ("page_faults", ctypes.c_ulong),
            ("peak_working_set", ctypes.c_size_t),
            ("rest", ctypes.c_size_t * 7),
        ]

    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x0410, False, pid)
    if not handle:
        return None
    try:
        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        if ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(counters), counters.size
        ):
            return int(counters.peak_working_set)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    return None


def _infer(
    command: list[str],
    payload: bytes,
    timeout_seconds: float,
    check_cancel: Callable[[], None] | None,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[bytes, ProcessMetrics]:
    if not 0 < timeout_seconds <= 120 or len(payload) > 8_000_000:
        raise ModelError("MODEL_INPUT_BUDGET")
    if check_cancel:
        check_cancel()
    executable = Path(command[0]) if command else Path()
    if not command or (not executable.is_file() and not Path(command[0]).is_absolute()):
        raise ModelError("MODEL_RUNTIME_UNAVAILABLE")
    started = time.monotonic()
    peak = 0
    creationflags = 0
    start_new_session = False
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        creationflags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        start_new_session = True
    try:
        process = subprocess.Popen(  # noqa: S603
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=env,
            creationflags=creationflags,
            start_new_session=start_new_session,
        )
    except OSError as exc:
        raise ModelError("MODEL_RUNTIME_UNAVAILABLE") from exc
    job: _WindowsJob | None = None
    if sys.platform == "win32" and hasattr(process, "pid"):
        try:
            job = _WindowsJob()
            job.attach(process.pid)
        except (OSError, AttributeError):
            if job is not None:
                job.close()
            process.kill()
            process.wait(timeout=5)
            raise ModelError("MODEL_PROCESS_ISOLATION_FAILED") from None
    with process:
        stdin = getattr(process, "stdin", None)
        stdout = getattr(process, "stdout", None)
        stderr = getattr(process, "stderr", None)
        # Preserve the small, historical test seam used by monkeypatched processes.
        if stdin is None or stdout is None or stderr is None:
            pending: bytes | None = payload
            fallback_output = b""
            try:
                while True:
                    if check_cancel:
                        check_cancel()
                    remaining = timeout_seconds - (time.monotonic() - started)
                    if remaining <= 0:
                        raise ModelError("MODEL_TIMEOUT")
                    try:
                        fallback_output, _ = process.communicate(
                            pending, timeout=min(remaining, 0.10)
                        )
                        break
                    except subprocess.TimeoutExpired:
                        pending = None
                        peak = max(peak, _working_set(process.pid) or 0)
                        if peak > 1024**3:
                            raise ModelError("MODEL_MEMORY_BUDGET") from None
                if process.returncode != 0:
                    raise ModelError("MODEL_INFERENCE_FAILED")
            finally:
                if process.poll() is None:
                    _terminate_process_tree(process, job)
                    process.wait(timeout=15)
                elif job is not None:
                    job.close()
                    job = None
            if len(fallback_output) > MODEL_OUTPUT_LIMIT:
                raise ModelError("MODEL_OUTPUT_BUDGET")
            return fallback_output, ProcessMetrics(time.monotonic() - started, peak or None)

        output_buffer = bytearray()
        stderr_output = bytearray()
        io_error: list[BaseException] = []

        def write_input() -> None:
            try:
                stdin.write(payload)
                stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                io_error.append(exc)
            finally:
                with suppress(OSError):
                    stdin.close()

        def read_stream(stream: Any, target: bytearray, limit: int) -> None:
            try:
                while chunk := stream.read(65_536):
                    remaining = limit - len(target)
                    if remaining > 0:
                        target.extend(chunk[:remaining])
            except OSError as exc:
                io_error.append(exc)
            finally:
                stream.close()

        writer = threading.Thread(target=write_input, daemon=True)
        stdout_reader = threading.Thread(
            target=read_stream,
            args=(stdout, output_buffer, MODEL_OUTPUT_LIMIT + 1),
            daemon=True,
        )
        stderr_reader = threading.Thread(
            target=read_stream, args=(stderr, stderr_output, MODEL_STDERR_LIMIT), daemon=True
        )
        writer.start()
        stdout_reader.start()
        stderr_reader.start()
        try:
            while True:
                if check_cancel:
                    check_cancel()
                remaining = timeout_seconds - (time.monotonic() - started)
                if remaining <= 0:
                    raise ModelError("MODEL_TIMEOUT")
                if len(output_buffer) > MODEL_OUTPUT_LIMIT:
                    raise ModelError("MODEL_OUTPUT_BUDGET")
                if process.poll() is not None:
                    break
                peak = max(peak, _working_set(process.pid) or 0)
                if peak > 1024**3:
                    raise ModelError("MODEL_MEMORY_BUDGET")
                time.sleep(min(0.05, remaining))
            if process.returncode != 0:
                raise ModelError("MODEL_INFERENCE_FAILED")
            writer.join(timeout=5)
            stdout_reader.join(timeout=5)
            stderr_reader.join(timeout=5)
            if writer.is_alive() or stdout_reader.is_alive() or stderr_reader.is_alive():
                raise ModelError("MODEL_PIPE_RELEASE_FAILED")
            if io_error:
                raise ModelError("MODEL_PIPE_IO_FAILED")
            if len(output_buffer) > MODEL_OUTPUT_LIMIT:
                raise ModelError("MODEL_OUTPUT_BUDGET")
        finally:
            _terminate_process_tree(process, job)
            job = None
            if process.poll() is None:
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            for thread in (writer, stdout_reader, stderr_reader):
                thread.join(timeout=5)
                if thread.is_alive():
                    raise ModelError("MODEL_PROCESS_TREE_RELEASE_FAILED")
    return bytes(output_buffer), ProcessMetrics(time.monotonic() - started, peak or None)


def _verified(path: Path, sha256: str, maximum: int) -> VerifiedSource:
    try:
        if path.resolve() != path.absolute() or not path.is_file():
            raise ModelError("MODEL_FILE_MISSING_OR_REDIRECTED")
        if path.stat().st_size > maximum:
            raise ModelError("MODEL_FILE_BUDGET")
        return VerifiedSource.verify(path, sha256)
    except SourceIntegrityError as exc:
        raise ModelError("MODEL_DIGEST_OR_IDENTITY_MISMATCH") from exc
    except OSError as exc:
        raise ModelError("MODEL_FILE_UNAVAILABLE") from exc


def _output_unavailable(
    variant: Variant,
    source: dict[str, Any],
    exc: ModelError,
) -> SemanticFeature:
    reason = str(exc)
    return SemanticFeature(
        variant=variant,
        state="BLOCKED"
        if reason in {"MODEL_LICENSE_DENIED", "ASR_PURPOSE_NOT_AUTHORIZED"}
        else "UNAVAILABLE",
        reason=reason,
        **source,
    )


class LocalVision:
    def __init__(self, root: Path, *, approved_licenses: frozenset[str]) -> None:
        self.root = root
        self.approved_licenses = approved_licenses

    def interpret(
        self,
        samples: tuple[FrameSample, ...],
        *,
        quality: tuple[Any, ...],
        timeout_seconds: float = 30,
        check_cancel: Callable[[], None] | None = None,
    ) -> tuple[list[SemanticFeature], ProcessMetrics | None]:
        if (
            not 1 <= len(samples) <= 4
            or len(samples) != len(quality)
            or any(
                sample.metadata.image.width * sample.metadata.image.height > 640 * 640
                for sample in samples
            )
        ):
            raise ModelError("MODEL_INPUT_BUDGET")
        sources: list[dict[str, Any]] = [
            dict(
                asset_id=frame.metadata.identity.asset_id,
                source_sha256=frame.metadata.identity.source_sha256,
                frame=frame.metadata.identity,
                quality=association,
                model=VISION,
            )
            for frame, association in zip(samples, quality, strict=True)
        ]
        try:
            if VISION.license_id not in self.approved_licenses:
                raise ModelError("MODEL_LICENSE_DENIED")
            self._weights()
            label_file = _verified(self.root / "imagenet_classes.txt", LABEL_DIGEST, 100_000)
            with label_file.path.open(encoding="utf-8") as labels_in:
                labels = labels_in.read(100_001).splitlines()
            label_file.reverify()
            if len(labels) != 1000:
                raise ModelError("MODEL_LABELS_INVALID")
            payload = json.dumps(
                [
                    [
                        sample.metadata.image.width,
                        sample.metadata.image.height,
                        base64.b64encode(sample.pixels).decode("ascii"),
                    ]
                    for sample in samples
                ]
            ).encode()
            # Windows venv launchers add a forwarding process. Start the actual
            # interpreter so timeout, cancellation and memory accounting target inference.
            executable = getattr(sys, "_base_executable", sys.executable)
            command = [
                executable,
                "-m",
                "coframe_evaluation.cosense.vision_worker",
                str(self.root),
            ]
            with TemporaryDirectory(prefix="coframe-vision-") as temporary:
                raw, stats = _infer(
                    command,
                    payload,
                    timeout_seconds,
                    check_cancel,
                    cwd=self.root,
                    env=_child_environment(Path(temporary), python=True),
                )
            results = json.loads(raw)
            if len(results) != len(samples):
                raise ModelError("MODEL_OUTPUT_INVALID")
            features = []
            for (embedding_values, logits_values), source in zip(results, sources, strict=True):
                embedding = np.array(embedding_values, dtype=np.float32)
                logits = np.array(logits_values, dtype=np.float32)
                if (
                    embedding.shape != (1000,)
                    or logits.shape != (1000,)
                    or not np.isfinite(embedding).all()
                    or not np.isfinite(logits).all()
                    or np.linalg.norm(embedding) <= 0
                ):
                    raise ModelError("MODEL_OUTPUT_INVALID")
                embedding /= np.linalg.norm(embedding)
                features.append(
                    SemanticFeature(
                        variant="IMAGE_EMBEDDING",
                        state="AVAILABLE",
                        embedding=tuple(embedding.tolist()),
                        normalization="L2",
                        dimension=1000,
                        **source,
                    )
                )
                features.append(
                    SemanticFeature(
                        variant="SCENE_LABELS",
                        state="AVAILABLE",
                        dimension=1000,
                        label_source="ImageNet-1K/PyTorch Hub and optional CoFrame Chinese gloss",
                        normalization="NONE",
                        score_type="MODEL_LOGIT",
                        labels=tuple(
                            _label(index, labels[index], float(logits[index]))
                            for index in sorted(
                                range(1000), key=lambda index: (-logits[index], index)
                            )[:5]
                        ),
                        **source,
                    )
                )
            return features, stats
        except (json.JSONDecodeError, TypeError, ValueError, SourceIntegrityError):
            exc = ModelError("MODEL_OUTPUT_OR_LABELS_INVALID")
        except ModelError as problem:
            exc = problem
        return [
            _output_unavailable(variant, source, exc)
            for source in sources
            for variant in ("IMAGE_EMBEDDING", "SCENE_LABELS")
        ], None

    def _weights(self) -> VerifiedSource:
        return _verified(self.root / "mobilenetv2-12.onnx", VISION.weight_sha256, 20_000_000)


def _label(index: int, name: str, score: float) -> SemanticLabel:
    translated = ZH_LABELS.get(name)
    return SemanticLabel(
        class_id=f"imagenet1k:{index}",
        name=translated or name,
        language="zh-CN" if translated else "en",
        score=score,
    )


class LocalWhisper:
    def __init__(
        self,
        root: Path,
        runtime_files: dict[str, str],
        *,
        approved_licenses: frozenset[str],
    ) -> None:
        self.root = root
        self.runtime_files = runtime_files
        self.approved_licenses = approved_licenses

    def _command(self) -> tuple[list[str], tuple[VerifiedSource, ...]]:
        if WHISPER.license_id not in self.approved_licenses:
            raise ModelError("MODEL_LICENSE_DENIED")
        weights = _verified(self.root / "ggml-tiny-q5_1.bin", WHISPER.weight_sha256, 40_000_000)
        folder = self.root / WHISPER_RUNTIME
        if sys.platform != "win32" or not folder.is_dir():
            raise ModelError("MODEL_RUNTIME_UNAVAILABLE")
        if {file.name for file in folder.iterdir()} != set(self.runtime_files):
            raise ModelError("MODEL_RUNTIME_MANIFEST_MISMATCH")
        sources = [weights]
        for name, digest in self.runtime_files.items():
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:dll|exe)", name):
                raise ModelError("MODEL_RUNTIME_MANIFEST_MISMATCH")
            sources.append(_verified(folder / name, digest, 12_000_000))
        return (
            [
                str(folder.absolute() / "whisper-cli.exe"),
                "-m",
                str(weights.path),
                "-f",
                "-",
                "-l",
                "zh",
                "-t",
                "2",
                "-ng",
                "-sns",
                "-bs",
                "1",
            ],
            tuple(sources),
        )

    def transcribe(
        self,
        analysis: AudioAnalysisResult,
        chunks: Iterable[PcmChunk],
        grant: SpeechGrant,
        *,
        timeout_seconds: float = 30,
        check_cancel: Callable[[], None] | None = None,
    ) -> tuple[SemanticFeature, tuple[ProcessMetrics, ...]]:
        source: dict[str, Any] = dict(
            asset_id=analysis.asset_id,
            source_sha256=analysis.source_sha256,
            model=WHISPER,
            language="zh",
        )
        report: list[ProcessMetrics] = []
        try:
            if not grant.allows(analysis.asset_id, analysis.source_sha256):
                raise ModelError("ASR_PURPOSE_NOT_AUTHORIZED")
            source["authorization_ref"] = grant.reference
            if not analysis.valid_ranges:
                raise ModelError(analysis.reason_code or "NO_TIMED_SPEECH_INPUT")
            command, runtime_sources = self._command()
            segments: list[TranscriptSegment] = []
            rejected = 0
            blank_records = invalid_records = failed_windows = 0
            failure_codes: list[str] = []
            iterator = iter(speech_windows(analysis, chunks, grant, check_cancel))
            while True:
                try:
                    window = next(iterator)
                except StopIteration:
                    break
                with TemporaryDirectory(prefix="coframe-asr-", dir=self.root) as temporary:
                    # whisper-cli needs an output mode to emit segments for stdin.
                    # Its bounded JSON artifact is removed before leaving this scope.
                    destination = Path(temporary) / "segments"
                    try:
                        _output, metrics = _infer(
                            [*command, "-oj", "-of", str(destination)],
                            _wave_payload(window),
                            timeout_seconds,
                            check_cancel,
                            cwd=self.root / WHISPER_RUNTIME,
                            env=_child_environment(Path(temporary)),
                        )
                        artifact = destination.with_suffix(".json")
                        if not artifact.is_file():
                            raise ModelError("MODEL_OUTPUT_MISSING")
                        if artifact.stat().st_size > WHISPER_JSON_LIMIT:
                            raise ModelError("MODEL_OUTPUT_BUDGET")
                        raw_json = artifact.read_bytes()
                        parsed = _parse_whisper_json(raw_json)
                        if parsed.invalid_records:
                            invalid_records += parsed.invalid_records
                            failure_codes.extend(parsed.errors)
                        if parsed.blank_records:
                            blank_records += parsed.blank_records
                        if not parsed.hypotheses and not parsed.blank_records:
                            # A structurally valid empty transcription is silence,
                            # not a successful text result.
                            failure_codes.append("EMPTY_STRUCTURED_TRANSCRIPTION")
                    except ModelError as problem:
                        failed_windows += 1
                        failure_codes.append(str(problem))
                        break
                report.append(metrics)
                mapped, invalid = map_segments(window, parsed.hypotheses)
                rejected += invalid
                for segment in mapped:
                    if segments and segment.start_us < segments[-1].end_us:
                        rejected += 1
                    else:
                        segments.append(segment)
            for runtime_source in runtime_sources:
                runtime_source.reverify()
            if not segments:
                reason: str | None = (
                    "INVALID_MODEL_TIMESTAMPS"
                    if rejected or invalid_records
                    else failure_codes[0]
                    if failure_codes
                    else "NO_SPEECH_RECOGNIZED"
                )
                raise ModelError(reason)
            if rejected or invalid_records or failed_windows:
                reason = "PARTIAL_ASR_RESULT"
                if rejected:
                    reason += ":INVALID_OR_OVERLAPPING_TIMESTAMPS"
                if invalid_records:
                    reason += f":INVALID_RECORDS_{invalid_records}"
                if failed_windows:
                    reason += f":FAILED_WINDOWS_{failed_windows}"
                if blank_records:
                    reason += f":BLANK_SEGMENTS_{blank_records}"
            else:
                reason = None
            return SemanticFeature(
                variant="ASR_TRANSCRIPT",
                state="PARTIAL" if reason else "AVAILABLE",
                reason=reason,
                segments=tuple(segments),
                **source,
            ), tuple(report)
        except (UnicodeError, ValueError, SourceIntegrityError):
            reason_error = ModelError("ASR_OUTPUT_OR_PCM_CLOCK_INVALID")
        except ModelError as problem:
            reason_error = problem
        return _output_unavailable("ASR_TRANSCRIPT", source, reason_error), tuple(report)


def _wave_payload(window: SpeechWindow) -> bytes:
    payload = io.BytesIO()
    with wave.open(payload, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(window.samples.astype("<i2", copy=False).tobytes())
    return payload.getvalue()


def _hypotheses(raw: bytes) -> Iterable[SpeechHypothesis]:
    return _parse_console_hypotheses(raw).hypotheses


def _micros(groups: tuple[str, ...]) -> int:
    h, m, s, ms = map(int, groups)
    return (((h * 60 + m) * 60 + s) * 1000 + ms) * 1000


def _parse_timestamp(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    hit = re.fullmatch(JSON_TIMESTAMP, value.strip())
    return _micros(hit.groups()) if hit else None


def _parse_whisper_json(raw: bytes) -> _SpeechParse:
    try:
        document = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _SpeechParse((), 0, 0, ("STRUCTURED_JSON_INVALID",))
    rows = document.get("transcription") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        return _SpeechParse((), 0, 0, ("STRUCTURED_SCHEMA_INVALID",))
    hypotheses: list[SpeechHypothesis] = []
    blank = invalid = 0
    errors: list[str] = []
    previous_end = -1
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            invalid += 1
            errors.append(f"INVALID_RECORD_{index}")
            continue
        text = row["text"].strip()
        if not text:
            blank += 1
            continue
        offsets = row.get("offsets")
        start = end = None
        if isinstance(offsets, dict):
            raw_start, raw_end = offsets.get("from"), offsets.get("to")
            if type(raw_start) is int and type(raw_end) is int:
                start, end = raw_start * 1000, raw_end * 1000
        if start is None or end is None:
            timestamps = row.get("timestamps")
            if isinstance(timestamps, dict):
                start = _parse_timestamp(timestamps.get("from"))
                end = _parse_timestamp(timestamps.get("to"))
        if start is None or end is None or start < 0 or end <= start or start < previous_end:
            invalid += 1
            errors.append(f"INVALID_TIME_{index}")
            continue
        previous_end = end
        hypotheses.append(SpeechHypothesis(start, end, text))
    return _SpeechParse(tuple(hypotheses), blank, invalid, tuple(dict.fromkeys(errors)))


def _parse_console_hypotheses(raw: bytes) -> _SpeechParse:
    rows: list[SpeechHypothesis] = []
    invalid = 0
    line_count = 0
    for line in raw.decode("utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        line_count += 1
        if hit := SEGMENT.fullmatch(stripped):
            values = hit.groups()
            rows.append(SpeechHypothesis(_micros(values[:4]), _micros(values[4:8]), values[8]))
        else:
            invalid += 1
    return _SpeechParse(tuple(rows), 0, invalid if not rows else 0, ())
