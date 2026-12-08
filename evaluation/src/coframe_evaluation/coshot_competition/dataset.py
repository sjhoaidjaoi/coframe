"""Bind new public originals to their licences, exact indexes, and development splits."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from coframe_evaluation.coshot.experiment import load_split
from coframe_evaluation.shot_dataset.coshot_collection import (
    ROOT,
    IndexedAsset,
    Membership,
    PublicSource,
    Split,
    check_isolation,
    index_media,
    write_split_catalogs,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

SOURCES = ROOT / "evaluation/configs/coshot/competition-public.json"


def index_public(root: Path, tools: MediaToolchain) -> None:
    document = read_json(SOURCES)
    receipts = {row["file"]: row for row in read_json(root / "acquisition.json")}
    provenance, items = [], []
    for raw in document["sources"]:
        source = PublicSource.model_validate(raw)
        media, receipt = root / source.file, receipts[source.file]
        if (
            not media.resolve().is_relative_to(root.resolve())
            or receipt["url"] != source.download_url
        ):
            raise ValueError("Original is not the approved local file")
        with media.open("rb") as handle:
            checksum = hashlib.file_digest(
                handle, lambda: hashlib.sha1(usedforsecurity=False)
            ).hexdigest()
        if (
            checksum != source.sha1
            or checksum != receipt["sha1"]
            or media.stat().st_size != receipt["bytes"]
        ):
            raise ValueError("Publisher checksum or download length mismatch")
        index, video, _ = index_media(root, media, source.asset_id, receipt["sha256"], tools)
        item = IndexedAsset(
            **source.model_dump(include=set(Membership.model_fields)),
            file=source.file,
            bytes=receipt["bytes"],
            index=index,
            video_stream=video,
            reference_state="AI_ASSISTED_PROVISIONAL",
        )
        items.append(item)
        provenance.append(
            {
                **source.model_dump(mode="json"),
                **item.model_dump(mode="json"),
                "acquired_at_utc": receipt["acquired_at_utc"],
                "rights_scope": document["scope"],
            }
        )
    write_split_catalogs(root, items)
    write_json(
        root / "provenance.json",
        {"schema_version": document["schema_version"], "sources": provenance},
    )
    for split in ("train", "validation"):
        write_json(
            root / f"annotation-{split}-assignments.json",
            [
                {
                    "asset_id": r.asset_id,
                    "split": r.split,
                    "source_work_id": r.source_work_id,
                    "source_sha256": r.index.source_sha256,
                    "index_sha256": r.index.index_sha256,
                }
                for r in items
                if r.split == split
            ],
        )
    print(f"Indexed {len(items)} independently licensed public works")


def isolate(
    output: Path, train: Path, validation: Path, legacy: Path, public: Path, new: Path
) -> None:
    locations: list[tuple[Path, Split]] = [
        (train, "train"),
        (validation, "validation"),
        (legacy, "train"),
        (legacy, "validation"),
        (public, "train"),
        (public, "validation"),
        (new, "train"),
        (new, "validation"),
    ]
    rows = []
    catalogs = []
    for root, split in locations:
        batch = load_split(root, split)
        rows.extend(batch)
        catalogs.append(
            {
                "directory": root.name,
                "split": split,
                "sha256": sha256_file(root / f"{split}.json"),
                "asset_ids": [r.asset_id for r in batch],
            }
        )
    check_isolation(rows)
    write_json(
        output,
        {
            "schema_version": "coframe.coshot-competition-isolation/v1",
            "status": "PASS",
            "assets": len(rows),
            "catalogs": catalogs,
        },
        overwrite=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    index_public(args.root, MediaToolchain.load(ROOT))
