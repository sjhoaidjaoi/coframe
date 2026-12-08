"""Frozen input selection, authorization, and streaming frame identities."""

import hashlib
import json
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from coframe_evaluation.shot_dataset.media import MediaAuditError, resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    DatasetManifest,
    FrameIndexRecord,
    FrameIndexSummary,
    SplitAsset,
    SplitManifest,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.toolchain import sha256_file
from shot_baselines.contracts import FrameIdentity

Status = Literal[
    "DECODE_SUCCESS",
    "INPUT_UNSUPPORTED",
    "INPUT_VALIDATION_FAILED",
    "DECODE_FAILED",
    "CANCELLED",
    "NOT_RUN",
]
DEVELOPMENT_SPLITS = frozenset({"train", "validation"})
PUBLIC_CLASSES = frozenset({"PUBLIC_REAL", "PUBLIC_ANIMATION", "PUBLIC_VISUALIZATION"})
DATASET_VERSION = "phase-03-1-0-20261203"
MAX_ROW_BYTES = 8192
FROZEN_DIGESTS = {
    "dataset": "b7643bfd26f95069e0eba20f69061503423090cb509e39a1555d08c36a72a7c3",
    "split": "7512e9579ce1a204d6caf4abf483259bf28ee31a1028fc9c250e9af2660f668d",
    "frame_index": "64214ea6aace10519df0e3f42f41c610e1f542b1acc9a1d8752d17895ba49c6c",
    "evaluation": "29193f76ec5cfb4f34bda5dc6657f82fde68483cd618b62a1e2cbd8ba3f776f9",
    "exclusions": "783d33b795cabb8cef67b9215cb29a35078c9f1f131a5fb3e53bbbf2ba0189d9",
}


class InputError(RuntimeError):
    """A stable failure code suitable for a report without private paths."""

    def __init__(self, code: str, status: Status = "INPUT_VALIDATION_FAILED") -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def authorize(asset: DatasetAsset, membership: SplitAsset, *, allow_public: bool) -> None:
    if membership.split not in DEVELOPMENT_SPLITS:
        raise InputError("SPLIT_FORBIDDEN")
    if (asset.asset_id, asset.sha256, asset.source_work_id, asset.sample_class) != (
        membership.asset_id,
        membership.sha256,
        membership.source_work_id,
        membership.sample_class,
    ):
        raise InputError("SPLIT_IDENTITY_MISMATCH")
    if asset.rights_status != "ACCEPTED" or asset.download_status not in {"EXISTING", "DOWNLOADED"}:
        raise InputError("RIGHTS_OR_AVAILABILITY_INSUFFICIENT")
    if asset.sample_class == "SYNTHETIC" and asset.source_selector == "DATASET_SYNTHETIC":
        return
    if (
        allow_public
        and asset.sample_class in PUBLIC_CLASSES
        and asset.source_selector in {"PUBLIC_EXISTING_ROOT", "DATASET_PUBLIC"}
    ):
        return
    raise InputError("MEDIA_SCOPE_FORBIDDEN")


@dataclass(frozen=True, slots=True)
class FrozenIndex:
    path: Path
    summary: FrameIndexSummary

    def verify(self) -> None:
        try:
            if sha256_file(self.path) == self.summary.index_sha256:
                return
        except OSError as exc:
            raise InputError("FROZEN_INDEX_UNAVAILABLE") from exc
        raise InputError("FROZEN_INDEX_SHA256_MISMATCH")

    def records(self) -> Generator[FrameIdentity, None, None]:
        summary = self.summary
        digest = hashlib.sha256()
        previous: int | None = None
        count = 0
        try:
            with self.path.open("rb") as handle:
                while raw := handle.readline(MAX_ROW_BYTES + 1):
                    if len(raw) > MAX_ROW_BYTES:
                        raise InputError("FROZEN_INDEX_ROW_TOO_LARGE")
                    digest.update(raw)
                    row = FrameIndexRecord.model_validate_json(raw, strict=True)
                    if (
                        row.asset_id,
                        row.source_sha256,
                        row.stream_index,
                        row.frame_index,
                        row.time_base_num,
                        row.time_base_den,
                    ) != (
                        summary.asset_id,
                        summary.source_sha256,
                        summary.stream_index,
                        count,
                        summary.time_base_num,
                        summary.time_base_den,
                    ):
                        raise InputError("FROZEN_INDEX_IDENTITY_MISMATCH")
                    if previous is None and row.pts != summary.first_pts:
                        raise InputError("FROZEN_INDEX_FIRST_PTS_MISMATCH")
                    if previous is not None and row.pts <= previous:
                        raise InputError("FROZEN_INDEX_DUPLICATE_OR_NONMONOTONIC_PTS")
                    previous = row.pts
                    count += 1
                    duration = row.duration_pts
                    if duration is not None and duration <= 0:
                        duration = None
                    yield FrameIdentity(
                        asset_id=row.asset_id,
                        source_sha256=row.source_sha256,
                        source_stream_index=row.stream_index,
                        frame_index=row.frame_index,
                        pts=row.pts,
                        time_base_num=row.time_base_num,
                        time_base_den=row.time_base_den,
                        first_pts=summary.first_pts,
                        source_time_us=row.presentation_time_us,
                        relative_time_us=row.relative_time_us,
                        duration_pts=duration,
                        duration_source="FROZEN_FRAME_INDEX" if duration else "UNKNOWN",
                    )
        except (ValidationError, OSError) as exc:
            raise InputError("FROZEN_INDEX_INVALID") from exc
        if count != summary.frame_count or previous != summary.last_pts:
            raise InputError("FROZEN_INDEX_TAIL_MISMATCH")
        if digest.hexdigest() != summary.index_sha256:
            raise InputError("FROZEN_INDEX_SHA256_MISMATCH")


@dataclass(frozen=True, slots=True)
class AssetInput:
    path: Path
    index: FrozenIndex
    synthetic: bool


class Dataset:
    """Only opens frozen selection metadata here. Media and frame rows stay per asset."""

    def __init__(self, paths: DatasetPaths) -> None:
        self.paths = paths
        documents = {
            "dataset": paths.manifest,
            "split": paths.splits / "split_manifest.json",
            "frame_index": paths.frame_indexes / "manifest.json",
            "evaluation": paths.repo_root / "evaluation/configs/evaluation_config.yaml",
            "exclusions": paths.repo_root / "evaluation/configs/phase-03-1-1-pilot-exclusions.json",
        }
        payloads = {}
        for name, path in documents.items():
            try:
                with path.open("rb") as handle:
                    payload = handle.read(2 * 1024 * 1024 + 1)
            except OSError as exc:
                raise InputError("FROZEN_METADATA_UNAVAILABLE") from exc
            if hashlib.sha256(payload).hexdigest() != FROZEN_DIGESTS[name]:
                raise InputError("FROZEN_METADATA_SHA256_MISMATCH")
            payloads[name] = payload
        manifest = DatasetManifest.model_validate_json(payloads["dataset"])
        splits = SplitManifest.model_validate_json(payloads["split"])
        if manifest.dataset_version != DATASET_VERSION or splits.dataset_version != DATASET_VERSION:
            raise InputError("DATASET_VERSION_MISMATCH")
        self.assets = {asset.asset_id: asset for asset in manifest.assets}
        self.memberships = {row.asset_id: row for row in splits.assets}
        self.seed = splits.random_seed
        self.indexes = json.loads(payloads["frame_index"])["entries"]
        if self.assets.keys() != self.memberships.keys():
            raise InputError("FROZEN_MEMBERSHIP_MISMATCH")

    def select(self, splits: frozenset[str], *, allow_public: bool) -> list[str]:
        if not splits or not splits <= DEVELOPMENT_SPLITS:
            raise InputError("SPLIT_FORBIDDEN")
        return sorted(
            key
            for key, membership in self.memberships.items()
            if membership.split in splits
            and (
                membership.sample_class == "SYNTHETIC"
                or (allow_public and membership.sample_class in PUBLIC_CLASSES)
            )
        )

    def open_asset(
        self, asset_id: str, splits: frozenset[str], *, allow_public: bool
    ) -> AssetInput:
        if asset_id not in self.assets:
            raise InputError("ASSET_NOT_FOUND")
        asset = self.assets[asset_id]
        membership = self.memberships[asset_id]
        if membership.split not in splits:
            raise InputError("SPLIT_FORBIDDEN")
        authorize(asset, membership, allow_public=allow_public)
        try:
            path = resolve_asset_path(self.paths.repo_root, asset)
            if path.stat().st_size != asset.file_size:
                raise InputError("SOURCE_SIZE_MISMATCH")
            summary = FrameIndexSummary.model_validate(self.indexes[asset_id])
        except (MediaAuditError, OSError, KeyError, ValidationError) as exc:
            raise InputError("SOURCE_OR_FROZEN_INDEX_UNAVAILABLE") from exc
        if (summary.asset_id, summary.source_sha256, summary.ffprobe_version) != (
            asset_id,
            asset.sha256,
            "9.1",
        ):
            raise InputError("FROZEN_INDEX_SUMMARY_MISMATCH")
        index = FrozenIndex(self.paths.frame_indexes / f"{asset_id}.jsonl", summary)
        return AssetInput(path, index, asset.sample_class == "SYNTHETIC")
