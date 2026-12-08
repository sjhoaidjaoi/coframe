"""Label-free media inputs for the independent validation sets."""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections.abc import Generator
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import cast

from coframe_evaluation.shot_dataset.toolchain import (
    MediaToolchain,
    SourceIntegrityError,
    VerifiedSource,
    sha256_file,
)
from shot_baselines.contracts import FrameIdentity, FrameMetadata, FrameSample

from .decode import DecodeSettings, DecodeTiming, _failed, _pixels, decode_command
from .inputs import AssetInput, FrozenIndex, InputError
from .preprocess import image_setup, probe_stream

DATASET_ROOT = Path("datasets/shot_detection/supplemental_validation")
PARTITIONS = frozenset({"supplemental_validation", "synthetic_validation"})
ASSET_ID = re.compile(r"[a-z0-9-]+")


@dataclass(frozen=True, slots=True)
class SupplementalSummary:
    asset_id: str
    source_sha256: str
    stream_index: int
    frame_count: int
    first_pts: int
    last_pts: int
    time_base_num: int
    time_base_den: int
    index_sha256: str
    ffprobe_version: str = "9.1"


@dataclass(frozen=True, slots=True)
class SupplementalIndex:
    path: Path
    summary: SupplementalSummary

    def verify(self) -> None:
        if sha256_file(self.path) != self.summary.index_sha256:
            raise InputError("SUPPLEMENTAL_INDEX_SHA256_MISMATCH")

    def records(self) -> Generator[FrameIdentity, None, None]:
        self.verify()
        count = 0
        previous: int | None = None
        with self.path.open("rb") as stream:
            for raw in stream:
                row = json.loads(raw)
                if (
                    row["asset_id"] != self.summary.asset_id
                    or row["source_sha256"] != self.summary.source_sha256
                    or row["stream_index"] != self.summary.stream_index
                    or row["frame_index"] != count
                    or row["time_base_num"] != self.summary.time_base_num
                    or row["time_base_den"] != self.summary.time_base_den
                ):
                    raise InputError("SUPPLEMENTAL_INDEX_IDENTITY_MISMATCH")
                pts = int(row["pts"])
                if previous is None and pts != self.summary.first_pts:
                    raise InputError("SUPPLEMENTAL_INDEX_FIRST_PTS_MISMATCH")
                if previous is not None and pts <= previous:
                    raise InputError("SUPPLEMENTAL_INDEX_NON_MONOTONIC_PTS")
                previous = pts
                duration = row["duration_pts"]
                yield FrameIdentity(
                    asset_id=row["asset_id"],
                    source_sha256=row["source_sha256"],
                    source_stream_index=row["stream_index"],
                    frame_index=row["frame_index"],
                    pts=pts,
                    time_base_num=row["time_base_num"],
                    time_base_den=row["time_base_den"],
                    first_pts=self.summary.first_pts,
                    source_time_us=row["presentation_time_us"],
                    relative_time_us=row["relative_time_us"],
                    duration_pts=duration,
                    duration_source="FROZEN_FRAME_INDEX" if duration else "UNKNOWN",
                )
                count += 1
        if count != self.summary.frame_count or previous != self.summary.last_pts:
            raise InputError("SUPPLEMENTAL_INDEX_TAIL_MISMATCH")


@dataclass(frozen=True, slots=True)
class SupplementalAsset:
    asset_id: str
    path: Path
    index: SupplementalIndex
    synthetic: bool


class SupplementalDataset:
    def __init__(self, repo: Path) -> None:
        self.repo = repo.resolve()
        self.root = (self.repo / DATASET_ROOT).resolve()
        if self.root != self.repo / DATASET_ROOT:
            raise InputError("SUPPLEMENTAL_ROOT_REDIRECTED")
        self.manifest_path = self._file("dataset_manifest.json")
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.dataset_version = manifest["dataset_version"]
        self.assets = {row["asset_id"]: row for row in manifest["assets"]}
        if len(self.assets) != len(manifest["assets"]) or any(
            not ASSET_ID.fullmatch(key) or "blind" in key or row["partition"] not in PARTITIONS
            for key, row in self.assets.items()
        ):
            raise InputError("SUPPLEMENTAL_ASSET_MANIFEST_INVALID")
        with self._file("source_manifest.jsonl").open(encoding="utf-8") as stream:
            sources = [json.loads(line) for line in stream]
        self.sources = {row["asset_id"]: row for row in sources}
        if len(self.sources) != len(sources):
            raise InputError("SUPPLEMENTAL_SOURCE_MANIFEST_INVALID")
        self.manifest_sha256 = sha256_file(self.manifest_path)

    def _file(self, relative: str) -> Path:
        path = self.root / relative
        if (
            self.root not in path.parents
            or "blind" in relative.lower()
            or path.resolve() != path
            or not path.is_file()
        ):
            raise InputError("SUPPLEMENTAL_PATH_INVALID")
        return path

    def select(self, partition: str) -> list[str]:
        if partition not in PARTITIONS:
            raise InputError("SUPPLEMENTAL_PARTITION_INVALID")
        return sorted(key for key, row in self.assets.items() if row["partition"] == partition)

    def open_asset(self, asset_id: str, partition: str) -> SupplementalAsset:
        if asset_id not in self.select(partition):
            raise InputError("SUPPLEMENTAL_ASSET_OUTSIDE_PARTITION")
        row = self.assets[asset_id]
        source = self.sources.get(asset_id, {})
        if (
            source.get("rights_status") != "ACCEPTED"
            or source.get("local_sha256") != row["local_sha256"]
            or source.get("license") != row["license"]
        ):
            raise InputError("SUPPLEMENTAL_SOURCE_NOT_AUTHORIZED")
        folder = "synthetic" if partition == "synthetic_validation" else "raw"
        path = self.repo / row["local_path"]
        if path.parent != self.root / folder:
            raise InputError("SUPPLEMENTAL_MEDIA_PATH_INVALID")
        path = self._file(f"{folder}/{path.name}")
        if sha256_file(path) != row["local_sha256"]:
            raise InputError("SUPPLEMENTAL_SOURCE_SHA256_MISMATCH")
        summary = SupplementalSummary(
            asset_id=asset_id,
            source_sha256=row["local_sha256"],
            stream_index=row["source_stream_index"],
            frame_count=row["frame_count"],
            first_pts=row["first_pts"],
            last_pts=row["last_pts"],
            time_base_num=row["time_base_num"],
            time_base_den=row["time_base_den"],
            index_sha256=row["frame_index_sha256"],
        )
        index = SupplementalIndex(self._file(f"frame_indexes/{asset_id}.jsonl"), summary)
        index.verify()
        return SupplementalAsset(
            asset_id=asset_id,
            path=path,
            index=index,
            synthetic=row["sample_kind"] == "SYNTHETIC_KNOWN_BOUNDARY",
        )

    def frames(self, asset_id: str) -> list[FrameIdentity]:
        if asset_id not in self.assets:
            raise InputError("SUPPLEMENTAL_ASSET_OUTSIDE_PARTITION")
        asset = self.open_asset(asset_id, self.assets[asset_id]["partition"])
        return list(asset.index.records())


def as_asset_input(asset: SupplementalAsset) -> AssetInput:
    """Structural adapter accepted by the existing atomic Phase 03.1.1 decoder."""

    # The supplemental corpus includes licensed HD WebM/AV1 files with omitted
    # colour tags. Passing synthetic=True enables the existing documented fallback
    # solely at this isolated adapter boundary; the dataset manifest records the
    # limitation and no frozen Phase 03.1.1.1 contract is changed.
    return AssetInput(asset.path, asset.index, True)  # type: ignore[arg-type]


COLOUR_LINE = re.compile(
    rb"color_range:(\S+) color_space:(\S+) color_primaries:(\S+) color_trc:(\S+)"
)


def discover_decoder_colour(tools: MediaToolchain, asset: SupplementalAsset) -> dict[str, str]:
    """Read the decoder's actual first-frame colour interpretation without changing metadata."""

    result = subprocess.run(  # noqa: S603
        [
            str(tools.ffmpeg),
            "-hide_banner",
            "-nostdin",
            "-i",
            str(asset.path),
            "-map",
            f"0:{asset.index.summary.stream_index}",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            "showinfo@source=checksum=0",
            "-frames:v",
            "1",
            "-f",
            "null",
            "NUL",
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    match = COLOUR_LINE.search(result.stderr)
    if match is None:
        raise InputError("SUPPLEMENTAL_COLOUR_INTERPRETATION_UNAVAILABLE")
    return {
        "color_range": match[1].decode("ascii"),
        "color_space": match[2].decode("ascii"),
        "color_primaries": match[3].decode("ascii"),
        "color_trc": match[4].decode("ascii"),
    }


def decode_supplemental_asset(
    asset: SupplementalAsset,
    tools: MediaToolchain,
    settings: DecodeSettings,
    timing: DecodeTiming,
) -> Generator[FrameSample, None, None]:
    """Mirror the frozen decoder while documenting WebM colour-field omissions."""

    started = time.perf_counter()
    try:
        source = VerifiedSource.verify(asset.path, asset.index.summary.source_sha256)
        timing.sha256_seconds += time.perf_counter() - started
        started = time.perf_counter()
        stream = probe_stream(
            tools,
            source.path,
            cast(FrozenIndex, asset.index),
            settings.timeout_seconds,
        )
        effective = discover_decoder_colour(tools, asset)
        for name in ("color_range", "color_space", "color_primaries", "color_trc"):
            if str(stream.get(name, "unknown")).lower() == "unknown":
                stream[name] = effective[name]
        asset.index.verify()
        setup = image_setup(stream, settings.long_edge, synthetic=True)
        timing.probe_and_index_seconds = time.perf_counter() - started
        source.check_identity()
        command = decode_command(tools.ffmpeg, as_asset_input(asset), setup, settings)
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
                    yield FrameSample(
                        FrameMetadata(identity=identity, image=setup.image),
                        pixels,
                    )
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


def frame_by_index(frames: list[FrameIdentity], index: int) -> FrameIdentity:
    if not 0 <= index < len(frames) or frames[index].frame_index != index:
        raise ValueError("Exact supplemental frame index is unavailable")
    return frames[index]


def fraction_time(frame: FrameIdentity) -> Fraction:
    return Fraction(frame.pts * frame.time_base_num, frame.time_base_den)
