"""Download and hash license-reviewed public videos for Phase 03.1.1.5."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "evaluation/configs/shot_public_media_candidates.json"
DESTINATION = ROOT / "datasets/shot_detection/supplemental_validation"
RAW = DESTINATION / "raw"
REPORT = DESTINATION / "acquisition-report.json"
USER_AGENT = "CoFrame-research/0.1 (licensed-media-validation; contact: local-project)"

SELECTED = (
    "pub-commons-tirana-traffic",
    "pub-usarmy-apsan-campus",
    "pub-commons-maasai-market",
    "pub-commons-fish-market",
    "pub-commons-hoian-market",
    "pub-commons-golf-swing",
    "pub-commons-beach-volleyball",
    "pub-usnavy-umgc-commencement",
    "pub-commons-bangkok-night-market",
    "pub-commons-taipei-night-market",
    "pub-commons-portobay-algarve",
)


def _hash(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, path: Path) -> None:
    partial = path.with_name(f".{path.name}.part")
    partial.unlink(missing_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=90) as response, partial.open("xb") as target:  # noqa: S310
        expected = response.headers.get("Content-Length")
        written = 0
        while block := response.read(1024 * 1024):
            target.write(block)
            written += len(block)
        target.flush()
        os.fsync(target.fileno())
    if expected is not None and written != int(expected):
        partial.unlink(missing_ok=True)
        raise OSError(f"Short download for {path.name}: {written}/{expected}")
    partial.replace(path)


def main() -> int:
    sources = json.loads(CANDIDATES.read_text(encoding="utf-8"))["sources"]
    by_id = {row["asset_id"]: row for row in sources}
    if len(SELECTED) != 11 or len(set(SELECTED)) != len(SELECTED):
        raise ValueError("Expected 11 distinct selected sources")
    RAW.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for position, asset_id in enumerate(SELECTED, start=1):
        source = by_id[asset_id]
        if source["rights_status"] != "ACCEPTED" or source["license"] not in {
            "CC BY 3.0",
            "CC BY 4.0",
            "CC0",
            "Public domain",
        }:
            raise ValueError(f"Unreviewed rights for {asset_id}")
        path = RAW / source["output_filename"]
        reused = path.is_file()
        if not reused:
            start = time.perf_counter()
            try:
                _download(source["download_url"], path)
            except (OSError, urllib.error.URLError) as exc:
                failures.append(
                    {
                        "position": position,
                        "asset_id": asset_id,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                print(
                    json.dumps(
                        {
                            "position": position,
                            "asset_id": asset_id,
                            "status": "DOWNLOAD_FAILED",
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    ),
                    flush=True,
                )
                continue
            elapsed = time.perf_counter() - start
        else:
            elapsed = None
        size = path.stat().st_size
        sha256 = _hash(path, "sha256")
        sha1 = _hash(path, "sha1")
        metadata_sha1 = source.get("source_metadata_sha1")
        if metadata_sha1 and metadata_sha1 != sha1:
            raise ValueError(f"Upstream SHA-1 mismatch for {asset_id}: {sha1} != {metadata_sha1}")
        records.append(
            {
                "asset_id": asset_id,
                "source_url": source["source_page_url"],
                "download_url": source["download_url"],
                "dataset_name": "Wikimedia Commons / NASA / Blender",
                "license": source["license"],
                "license_url": source["license_url"],
                "attribution": source["attribution"],
                "retrieval_date": datetime.now(UTC).date().isoformat(),
                "source_sha256": sha256,
                "local_sha256": sha256,
                "source_sha1": sha1,
                "file_size": size,
                "relative_path": path.relative_to(ROOT).as_posix(),
                "reused_existing_download": reused,
                "download_seconds": elapsed,
            }
        )
        print(
            json.dumps(
                {
                    "position": position,
                    "asset_id": asset_id,
                    "bytes": size,
                    "sha256": sha256,
                    "reused": reused,
                }
            ),
            flush=True,
        )
    report = {
        "schema_version": "coframe.phase03115-acquisition-report/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "selected_source_count": len(records),
        "requested_source_count": len(SELECTED),
        "failure_count": len(failures),
        "failures": failures,
        "total_bytes": sum(row["file_size"] for row in records),
        "records": records,
        "status": "COMPLETE" if not failures else "PARTIAL",
    }
    temporary = REPORT.with_name(f".{REPORT.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(REPORT)
    print(json.dumps({key: report[key] for key in report if key not in {"records", "failures"}}))
    return 0 if not failures else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError, urllib.error.URLError) as exc:
        print(f"ACQUISITION_FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
