"""Resumable, bounded acquisition of reviewed public video files."""

from __future__ import annotations

import mimetypes
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from coframe_evaluation.shot_dataset.jsonio import read_json, write_json
from coframe_evaluation.shot_dataset.models import (
    DatasetAsset,
    DatasetManifest,
    DownloadStatus,
    PublicSource,
    PublicSourceConfig,
)
from coframe_evaluation.shot_dataset.paths import (
    INITIAL_ACQUISITION_SELECTION,
    PUBLIC_SOURCE_CANDIDATES,
    DatasetPaths,
)
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

MAX_TOTAL_DOWNLOAD_BYTES = 8 * 1024 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 1024 * 1024 * 1024
MIN_FREE_BYTES = 2 * 1024 * 1024 * 1024
USER_AGENT = "CoFramePhase031Dataset/1.0 (local lawful research acquisition)"
ALLOWED_DOWNLOAD_HOSTS = {
    "download.blender.org",
    "images-assets.nasa.gov",
    "upload.wikimedia.org",
}


class DownloadError(RuntimeError):
    """Raised when lawful acquisition cannot complete safely."""


class RateLimitedError(DownloadError):
    """Raised when a source asks the client to stop for a specific interval."""

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


def initial_acquisition_selection(repo_root: Path) -> set[str]:
    payload = read_json(repo_root / INITIAL_ACQUISITION_SELECTION)
    values = payload.get("asset_ids")
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise DownloadError("Initial acquisition selection has no string asset_ids list")
    return set(values)


def _hash_file(path: Path) -> str:
    return sha256_file(path)


def _video_magic(path: Path) -> bool:
    with path.open("rb") as handle:
        signature = handle.read(64)
    if signature.startswith(b"\x1aE\xdf\xa3"):
        return True
    if len(signature) >= 12 and signature[4:8] == b"ftyp":
        return True
    if signature.startswith(b"RIFF"):
        return True
    if signature.startswith(b"FLV"):
        return True
    return bool(signature.startswith(b"OggS"))


def _download_once(
    source: PublicSource,
    destination: Path,
    *,
    timeout_seconds: int,
) -> None:
    partial = destination.with_name(destination.name + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "video/*,application/octet-stream;q=0.8",
    }
    if offset:
        headers["Range"] = f"bytes={offset}-"
    request_url = quote(source.download_url, safe=":/?&=%")
    parsed_source = urlparse(request_url)
    if parsed_source.scheme != "https" or parsed_source.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise DownloadError("Download host or scheme is outside the reviewed allowlist")
    request = Request(request_url, headers=headers, method="GET")  # noqa: S310
    try:
        with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or final_url.hostname not in ALLOWED_DOWNLOAD_HOSTS:
                raise DownloadError("Download redirect left the reviewed host allowlist")
            status = int(getattr(response, "status", 200))
            content_type = str(response.headers.get("Content-Type") or "").lower()
            if content_type.startswith("text/html"):
                raise DownloadError("Server returned HTML instead of video")
            if content_type and not (
                content_type.startswith("video/")
                or content_type.startswith("application/octet-stream")
            ):
                guessed = mimetypes.guess_type(source.output_filename)[0] or ""
                if not guessed.startswith("video/"):
                    raise DownloadError(f"Unexpected content type: {content_type}")
            if offset and status != 206:
                offset = 0
            mode = "ab" if offset else "wb"
            written = offset
            with partial.open(mode) as handle:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_SINGLE_FILE_BYTES:
                        raise DownloadError("Single file exceeds the 1 GiB cap")
                    handle.write(chunk)
            expected = source.source_metadata_size_bytes
            if expected is not None and written != expected:
                raise DownloadError(
                    f"Downloaded length {written} differs from reviewed length {expected}"
                )
    except HTTPError as exc:
        if exc.code == 429:
            raw_retry_after = exc.headers.get("Retry-After")
            try:
                retry_after = max(1, int(raw_retry_after or "60"))
            except ValueError:
                retry_after = 60
            raise RateLimitedError(
                f"HTTP 429 from source; Retry-After={retry_after}s",
                retry_after,
            ) from exc
        raise DownloadError(f"Download failed: {exc}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise DownloadError(f"Download failed: {exc}") from exc


def _existing_public_bytes(paths: DatasetPaths) -> int:
    return sum(
        path.stat().st_size
        for path in paths.raw_public.rglob("*")
        if path.is_file() and ".incoming" not in path.parts
    )


def download_public_sources(
    paths: DatasetPaths,
    toolchain: MediaToolchain,
    *,
    max_total_bytes: int = MAX_TOTAL_DOWNLOAD_BYTES,
    max_file_bytes: int = MAX_SINGLE_FILE_BYTES,
    timeout_seconds: int = 60,
    retries: int = 3,
    resume: bool = True,
    inter_source_delay_seconds: float = 5.0,
    max_rate_limit_wait_seconds: int = 60,
    selected_asset_ids: set[str] | None = None,
) -> dict[str, object]:
    paths.ensure()
    if max_total_bytes > MAX_TOTAL_DOWNLOAD_BYTES:
        raise DownloadError("Configured total cap exceeds the frozen 8 GiB policy")
    if max_file_bytes > MAX_SINGLE_FILE_BYTES:
        raise DownloadError("Configured file cap exceeds the frozen 1 GiB policy")
    config = PublicSourceConfig.model_validate(
        read_json(paths.repo_root / PUBLIC_SOURCE_CANDIDATES)
    )
    accepted = [source for source in config.sources if source.rights_status == "ACCEPTED"]
    committed = _existing_public_bytes(paths)
    free = shutil.disk_usage(paths.dataset_root).free
    if free < MIN_FREE_BYTES:
        raise DownloadError("Less than the reserved 2 GiB free-space margin remains")

    rows: list[dict[str, object]] = []
    planned = 0
    for source in config.sources:
        row: dict[str, object] = {
            "asset_id": source.asset_id,
            "rights_status": source.rights_status,
            "download_status": "SKIPPED",
            "reason": "Only ACCEPTED rights enter the formal dataset",
            "attempts": 0,
            "resumed_from_bytes": 0,
        }
        if selected_asset_ids is not None and source.asset_id not in selected_asset_ids:
            row.update(
                download_status="SKIPPED",
                reason="Deferred by the current acquisition selection",
            )
            rows.append(row)
            continue
        if source.rights_status != "ACCEPTED":
            rows.append(row)
            continue
        expected = source.source_metadata_size_bytes or 0
        if expected > max_file_bytes:
            row.update(download_status="SKIPPED", reason="Reviewed file exceeds single-file cap")
            rows.append(row)
            continue
        if committed + expected > max_total_bytes:
            row.update(download_status="SKIPPED", reason="Total capacity cap would be exceeded")
            rows.append(row)
            continue
        destination = paths.raw_public / source.output_filename
        resumed_from = 0
        if destination.exists():
            actual_size = destination.stat().st_size
            if expected and actual_size != expected:
                raise DownloadError(
                    f"Existing file {source.output_filename} does not match reviewed size"
                )
            digest = _hash_file(destination)
            if not _video_magic(destination):
                raise DownloadError(f"Existing file {source.output_filename} is not video magic")
            row.update(
                download_status="EXISTING",
                reason="Same source file was already present; no duplicate download",
                file_size=actual_size,
                sha256=digest,
            )
            rows.append(row)
            continue
        partial = destination.with_name(destination.name + ".part")
        if resume and partial.exists():
            resumed_from = partial.stat().st_size
        elif partial.exists():
            partial.unlink()
        last_error = ""
        attempts = 0
        stop_after_rate_limit = False
        for attempt in range(1, retries + 1):
            attempts = attempt
            try:
                _download_once(source, destination, timeout_seconds=timeout_seconds)
                last_error = ""
                break
            except RateLimitedError as exc:
                last_error = str(exc)
                if exc.retry_after_seconds <= max_rate_limit_wait_seconds:
                    time.sleep(exc.retry_after_seconds)
                    continue
                stop_after_rate_limit = True
                break
            except DownloadError as exc:
                last_error = str(exc)
                if partial.exists() and partial.stat().st_size >= max_file_bytes:
                    break
                time.sleep(min(2 * attempt, 6))
        if last_error:
            rows.append(
                {
                    **row,
                    "download_status": "FAILED",
                    "reason": last_error,
                    "attempts": attempts,
                    "resumed_from_bytes": resumed_from,
                }
            )
            if inter_source_delay_seconds > 0 and not stop_after_rate_limit:
                time.sleep(inter_source_delay_seconds)
            continue
        if not partial.is_file():
            rows.append({**row, "download_status": "FAILED", "reason": "No partial output"})
            continue
        if not _video_magic(partial):
            quarantined = partial.with_suffix(partial.suffix + ".invalid")
            partial.replace(quarantined)
            rows.append(
                {
                    **row,
                    "download_status": "FAILED",
                    "reason": "Downloaded file lacks a video container signature",
                }
            )
            continue
        probe = toolchain.run(
            [
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "json",
                str(partial),
            ],
            binary="ffprobe",
            timeout_seconds=60,
        )
        if probe.returncode != 0:
            rows.append(
                {
                    **row,
                    "download_status": "FAILED",
                    "reason": "Downloaded content is not a readable video",
                }
            )
            continue
        final_size = partial.stat().st_size
        if final_size > max_file_bytes:
            rows.append(
                {
                    **row,
                    "download_status": "FAILED",
                    "reason": "Downloaded file exceeds single-file cap",
                }
            )
            continue
        digest = _hash_file(partial)
        partial.replace(destination)
        committed += final_size
        planned += final_size
        rows.append(
            {
                **row,
                "download_status": "DOWNLOADED",
                "reason": "",
                "attempts": attempts,
                "resumed_from_bytes": resumed_from,
                "file_size": final_size,
                "sha256": digest,
            }
        )
        if inter_source_delay_seconds > 0:
            time.sleep(inter_source_delay_seconds)
    result = {
        "schema_version": "coframe.shot-public-download/v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "configured_sources": len(config.sources),
        "accepted_sources": len(accepted),
        "downloaded_bytes_this_run": planned,
        "committed_public_bytes": committed,
        "max_total_bytes": max_total_bytes,
        "max_single_file_bytes": max_file_bytes,
        "timeout_seconds": timeout_seconds,
        "retries": retries,
        "resume_supported": True,
        "inter_source_delay_seconds": inter_source_delay_seconds,
        "max_rate_limit_wait_seconds": max_rate_limit_wait_seconds,
        "selection": sorted(selected_asset_ids) if selected_asset_ids else None,
        "rows": rows,
    }
    write_json(paths.metadata / "download_results.json", result)
    _update_manifest_with_downloads(paths, result)
    return result


def _update_manifest_with_downloads(paths: DatasetPaths, result: dict[str, object]) -> None:
    if not paths.manifest.exists():
        return
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    config = PublicSourceConfig.model_validate(
        read_json(paths.repo_root / PUBLIC_SOURCE_CANDIDATES)
    )
    rows = result.get("rows")
    if not isinstance(rows, list):
        return
    by_id = {
        str(row["asset_id"]): row
        for row in rows
        if isinstance(row, dict) and row.get("download_status") in {"DOWNLOADED", "EXISTING"}
    }
    existing_by_id = {asset.asset_id: asset for asset in manifest.assets}
    for source in config.sources:
        row = by_id.get(source.asset_id)
        if source.rights_status != "ACCEPTED" or row is None:
            continue
        digest = str(row.get("sha256", ""))
        size = int(str(row.get("file_size", "0")))
        if source.asset_id in existing_by_id:
            existing = existing_by_id[source.asset_id]
            updated = existing.model_dump(mode="json")
            updated.update(
                {
                    "source_work_id": source.source_work_id,
                    "title": source.title,
                    "author": source.author,
                    "source_page_url": source.source_page_url,
                    "download_url": source.download_url,
                    "license": source.license,
                    "license_url": source.license_url,
                    "attribution": source.attribution,
                    "content_tags": source.content_tags,
                    "rights_notes": source.rights_notes,
                }
            )
            manifest.assets[manifest.assets.index(existing)] = DatasetAsset.model_validate(updated)
            continue
        sample_class = source.sample_class
        download_status: DownloadStatus = (
            "DOWNLOADED" if row.get("download_status") == "DOWNLOADED" else "EXISTING"
        )
        manifest.assets.append(
            DatasetAsset(
                asset_id=source.asset_id,
                source_work_id=source.source_work_id,
                title=source.title,
                author=source.author,
                source_page_url=source.source_page_url,
                download_url=source.download_url,
                license=source.license,
                license_url=source.license_url,
                attribution=source.attribution,
                acquisition_time_utc=datetime.now(UTC),
                original_filename=source.output_filename,
                relative_path=source.output_filename,
                file_size=size,
                sha256=digest,
                download_status=download_status,
                rights_status="ACCEPTED",
                sample_class=sample_class,
                original_status="EXTERNAL_ORIGINAL",
                source_selector="DATASET_PUBLIC",
                content_tags=source.content_tags,
                rights_notes=source.rights_notes,
            )
        )
    manifest.assets.sort(key=lambda item: (item.sample_class, item.asset_id))
    write_json(paths.manifest, manifest.model_dump(mode="json"))
