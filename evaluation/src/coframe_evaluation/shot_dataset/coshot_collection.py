"""Bind new CoShot input files to reviewed source groups and exact display indexes."""

from __future__ import annotations

import argparse
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator

from coframe_evaluation.shot_baselines.inputs import AssetInput, FrozenIndex
from coframe_evaluation.shot_dataset.download import _video_magic
from coframe_evaluation.shot_dataset.frames import FrameAsset, FrameIndexRecord, probe_frame_records
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json, write_jsonl
from coframe_evaluation.shot_dataset.models import FrameIndexSummary, StrictModel
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, VerifiedSource, sha256_file

Split = Literal["train", "validation"]
ROOT = Path(__file__).resolve().parents[4]
SOURCE_CONFIG = ROOT / "evaluation/configs/coshot/public-sources.json"


class Membership(StrictModel):
    asset_id: str = Field(pattern=r"^[a-z0-9-]{1,80}$")
    split: Split
    source_work_id: str = Field(min_length=1)
    source_dependency_group: str = Field(min_length=1)


class PublicSource(Membership):
    file: str = Field(min_length=1, max_length=500)
    title: str
    author: str
    source_page: str
    download_url: str
    license: Literal["CC BY 2.0", "CC BY 3.0", "CC BY 4.0", "CC0", "Public domain"]
    license_url: str
    sha1: str | None
    tags: list[str]
    rights_note: str = "Local video analysis only; honor attribution and personality rights."

    @field_validator("file")
    @classmethod
    def validate_file(cls, value: str) -> str:
        return _safe_relative_media_path(value)


class IndexedAsset(Membership):
    file: str = Field(min_length=1, max_length=500)
    bytes: int = Field(gt=0)
    index: FrameIndexSummary
    reference_state: Literal["AI_ASSISTED_PROVISIONAL", "EXACT_BY_CONSTRUCTION"]
    recipe: dict[str, Any] | None = None
    expected_cut_indices: tuple[int, ...] = ()
    video_stream: dict[str, Any]

    @field_validator("file")
    @classmethod
    def validate_file(cls, value: str) -> str:
        return _safe_relative_media_path(value)

    def open(self, root: Path, split: Split) -> AssetInput:
        if self.split != split or self.asset_id != self.index.asset_id:
            raise ValueError("Split or asset/index identity mismatch")
        media = _local_file(root, self.file)
        if media.stat().st_size != self.bytes:
            raise ValueError(f"Size differs from the frozen catalog for {self.asset_id}")
        index = _local_file(root, f"indexes/{self.asset_id}.jsonl")
        return AssetInput(media, FrozenIndex(index, self.index), self.recipe is not None)


def check_isolation(rows: Iterable[Membership | IndexedAsset]) -> None:
    identities: dict[tuple[str, str], Split] = {}
    ids = set()
    files: dict[str, str] = {}
    for row in rows:
        if row.asset_id in ids:
            raise ValueError(f"Duplicate asset ID {row.asset_id}")
        ids.add(row.asset_id)
        keys = [("source_work", row.source_work_id), ("source_group", row.source_dependency_group)]
        if isinstance(row, IndexedAsset):
            keys.append(("sha256", row.index.source_sha256))
        for key in keys:
            if identities.setdefault(key, row.split) != row.split:
                raise ValueError(f"Train/validation source overlap: {key[0]} {key[1]}")
        if isinstance(row, (IndexedAsset, PublicSource)):
            folded = row.file.casefold()
            prior = files.setdefault(folded, row.asset_id)
            if prior != row.asset_id:
                raise ValueError(f"Case-insensitive file collision: {row.file}")


def _local_file(root: Path, relative: str) -> Path:
    if any("blind" in part.casefold() for part in Path(relative).parts):
        raise ValueError("Media or index path is out of scope")
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root.resolve()) or any(
        "blind" in part.casefold() for part in path.relative_to(root.resolve()).parts
    ):
        raise ValueError("Media or index path is out of scope")
    return path


def _safe_relative_media_path(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    if normalized != value:
        raise ValueError("Media path must use NFC Unicode normalization")
    if "\x00" in normalized or any(ord(character) < 32 for character in normalized):
        raise ValueError("Media path contains control characters")
    candidate = Path(normalized)
    if (
        candidate.is_absolute()
        or bool(candidate.anchor)
        or candidate.drive
        or not candidate.parts
        or any(part in {"", ".", "..", "/", "\\"} for part in candidate.parts)
        or any(part != part.strip() or part.endswith(".") for part in candidate.parts)
        or any("blind" in part.casefold() for part in candidate.parts)
    ):
        raise ValueError("Media path is not a safe relative catalog path")
    if len(candidate.parts[-1]) > 255 or candidate.suffix.casefold() not in {".webm", ".mp4"}:
        raise ValueError("Media path must name a webm or mp4 file")
    if sum(len(part) + 1 for part in candidate.parts) > 500:
        raise ValueError("Media path exceeds its bounded length")
    return "/".join(candidate.parts)


def index_media(
    root: Path, media: Path, asset_id: str, expected_sha: str, tools: MediaToolchain
) -> tuple[FrameIndexSummary, dict[str, Any], list[FrameIndexRecord]]:
    source = VerifiedSource.verify(media, expected_sha)
    if not _video_magic(media):
        raise ValueError(f"Unsupported video signature: {asset_id}")
    stream = tools.probe_json(media, ["-select_streams", "v:0", "-show_streams"])["streams"]
    if not isinstance(stream, list) or len(stream) != 1 or not isinstance(stream[0], dict):
        raise ValueError(f"A unique video stream is required: {asset_id}")
    rows = probe_frame_records(FrameAsset(asset_id, expected_sha, media), tools)
    source.reverify()
    index = root / "indexes" / f"{asset_id}.jsonl"
    write_jsonl(index, (row.model_dump(mode="json") for row in rows))
    first, last = rows[0], rows[-1]
    summary = FrameIndexSummary(
        schema_version="coframe.frame-index-summary/v1",
        asset_id=asset_id,
        source_sha256=expected_sha,
        stream_index=first.stream_index,
        frame_count=len(rows),
        first_pts=first.pts,
        last_pts=last.pts,
        time_base_num=first.time_base_num,
        time_base_den=first.time_base_den,
        index_sha256=sha256_file(index),
        generated_at_utc=datetime.now(UTC),
        ffprobe_version=tools.ffprobe_version,
    )
    return summary, stream[0], rows


def write_split_catalogs(root: Path, rows: list[IndexedAsset]) -> None:
    check_isolation(rows)
    for split in ("train", "validation"):
        write_json(
            root / f"{split}.json",
            {
                "schema_version": "coframe.coshot-split/v1",
                "split": split,
                "asset_rows": [row.model_dump(mode="json") for row in rows if row.split == split],
            },
        )


def build_public_catalog(root: Path, tools: MediaToolchain) -> dict[str, Any]:
    source_file = read_json(SOURCE_CONFIG)
    sources = [PublicSource.model_validate(row) for row in source_file["sources"]]
    check_isolation(sources)
    acquisition = {row["file"]: row for row in read_json(root / "acquisition.json")}
    rows = []
    provenance = []
    deferred = []
    for source in sources:
        receipt = acquisition.get(source.file)
        if receipt is None or receipt["exit_code"] != 0:
            deferred.append({"asset_id": source.asset_id, "receipt": receipt})
            continue
        if receipt["url"] != source.download_url:
            raise ValueError(
                f"Download URL differs from rights-reviewed source for {source.asset_id}"
            )
        media = _local_file(root, source.file)
        if media.stat().st_size != receipt["bytes"] or (
            source.sha1 and source.sha1 != receipt["sha1"]
        ):
            raise ValueError(f"Original differs from acquisition receipt for {source.asset_id}")
        summary, stream, _ = index_media(root, media, source.asset_id, receipt["sha256"], tools)
        indexed = IndexedAsset(
            **source.model_dump(include=set(Membership.model_fields)),
            file=source.file,
            bytes=receipt["bytes"],
            index=summary,
            reference_state="AI_ASSISTED_PROVISIONAL",
            video_stream=stream,
        )
        rows.append(indexed)
        provenance.append(
            {
                **source.model_dump(mode="json"),
                **indexed.model_dump(mode="json"),
                "acquired_at_utc": receipt["acquired_at_utc"],
                "download_sha256": receipt["sha256"],
                "download_sha1": receipt["sha1"],
                "rights_scope": source_file["scope"],
                "rights_review_date": source_file["rights_review_date"],
                "frame_index_file": f"indexes/{source.asset_id}.jsonl",
            }
        )
    if {row.split for row in rows} != {"train", "validation"}:
        raise ValueError("Acquire at least one independent original for each development split")
    write_split_catalogs(root, rows)
    result = {
        "schema_version": "coframe.coshot-public-acquisition/v1",
        "source_config_sha256": sha256_file(SOURCE_CONFIG),
        "sources": provenance,
        "deferred": deferred,
    }
    write_json(root / "provenance.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    catalog = build_public_catalog(args.root, MediaToolchain.load(ROOT))
    for row in catalog["sources"]:
        print(row["asset_id"], row["split"], row["index"]["frame_count"], row["download_sha256"])
