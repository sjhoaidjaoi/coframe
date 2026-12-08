"""End-to-end Phase 03.1.0 dataset integrity checks."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from coframe_evaluation.shot_dataset.frames import (
    format_media_time_us,
    media_ticks_to_us,
)
from coframe_evaluation.shot_dataset.jsonio import read_json, read_jsonl, write_json
from coframe_evaluation.shot_dataset.media import resolve_asset_path
from coframe_evaluation.shot_dataset.models import (
    AnnotationRecord,
    DatasetManifest,
    DatasetStatistics,
    DuplicateReport,
    FrameIndexRecord,
    ProbeRecord,
    SplitManifest,
    SyntheticManifest,
    TimeBase,
    ValidationCheck,
    ValidationReport,
)
from coframe_evaluation.shot_dataset.paths import DatasetPaths
from coframe_evaluation.shot_dataset.split import check_leakage, source_group
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, sha256_file

PLACEHOLDER_PATTERN = re.compile(r"(?i)\b(TODO|TBD|FIXME|XXX)\b")
SENSITIVE_PATTERN = re.compile(
    "(?i)(?:"
    + r"[a-z]:\\Users\\"
    + "|/"
    + "Users/"
    + "|/"
    + "home/"
    + r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    + r"|mysql(?:\+\w+)?://"
    + r"|(?:DB_PASSWORD|API_KEY|ACCESS_TOKEN|CLIENT_SECRET)=[^\s]+"
    + ")"
)
MARKDOWN_LINK_PATTERN = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
ALLOWED_LICENSES = {
    "CC0",
    "Public domain",
    "CC BY 2.0",
    "CC BY 3.0",
    "CC BY 4.0",
    "OWNER_INTERNAL_RESEARCH_AUTHORIZATION",
    "TEAM_GENERATED_CONTROLLED_DATA",
}


class ValidationError(RuntimeError):
    """Raised when validation cannot start."""


def _check(
    name: str,
    function: Callable[[], tuple[bool, str, int]],
) -> ValidationCheck:
    try:
        passed, detail, samples = function()
    except Exception as exc:
        return ValidationCheck(
            name=name,
            status="FAIL",
            detail=f"{type(exc).__name__}: {exc}",
            sample_count=0,
        )
    return ValidationCheck(
        name=name,
        status="PASS" if passed else "FAIL",
        detail=detail,
        sample_count=samples,
    )


def validate_dataset(paths: DatasetPaths, toolchain: MediaToolchain) -> ValidationReport:
    paths.ensure()
    manifest = DatasetManifest.model_validate(read_json(paths.manifest))
    probes = {
        row.asset_id: row
        for row in (
            ProbeRecord.model_validate(raw)
            for raw in read_jsonl(paths.metadata / "probe_results.jsonl")
        )
    }
    synthetic = SyntheticManifest.model_validate(
        read_json(paths.metadata / "synthetic_manifest.json")
    )
    split = SplitManifest.model_validate(read_json(paths.splits / "split_manifest.json"))
    checks: list[ValidationCheck] = []

    checks.append(
        _check(
            "data_manifest_schema",
            lambda: (
                True,
                f"{len(manifest.assets)} assets validated by coframe.shot-dataset/v1",
                len(manifest.assets),
            ),
        )
    )

    def license_check() -> tuple[bool, str, int]:
        invalid = [
            asset.asset_id
            for asset in manifest.assets
            if asset.rights_status != "ACCEPTED"
            or asset.license not in ALLOWED_LICENSES
            or not asset.license_url
            or not asset.attribution
        ]
        return (
            not invalid,
            "All formal assets have accepted rights and complete license fields"
            if not invalid
            else f"Invalid license fields: {', '.join(invalid)}",
            len(manifest.assets),
        )

    checks.append(_check("license_fields", license_check))

    def hash_check() -> tuple[bool, str, int]:
        invalid = []
        for asset in manifest.assets:
            path = resolve_asset_path(paths.repo_root, asset)
            if path.stat().st_size != asset.file_size or sha256_file(path) != asset.sha256:
                invalid.append(asset.asset_id)
        return (
            not invalid,
            "All manifest file sizes and SHA-256 values match"
            if not invalid
            else f"Integrity failures: {', '.join(invalid)}",
            len(manifest.assets),
        )

    checks.append(_check("sha256_integrity", hash_check))

    def duplicates_check() -> tuple[bool, str, int]:
        report = DuplicateReport.model_validate(read_json(paths.metadata / "duplicate_report.json"))
        return (
            not report.exact_groups,
            (
                "No exact duplicate formal assets remain"
                if not report.exact_groups
                else f"{len(report.exact_groups)} exact duplicate groups remain"
            ),
            len(manifest.assets),
        )

    checks.append(_check("duplicate_files", duplicates_check))

    def metadata_check() -> tuple[bool, str, int]:
        missing = [
            asset.asset_id
            for asset in manifest.assets
            if asset.sample_class != "SYNTHETIC" and asset.asset_id not in probes
        ]
        for record in synthetic.records:
            path = paths.synthetic / record.relative_path
            base = toolchain.probe_json(
                path,
                ["-show_entries", "stream=codec_type,time_base", "-show_streams"],
                timeout_seconds=60,
            )
            streams = base.get("streams")
            if not isinstance(streams, list) or not any(
                isinstance(item, dict) and item.get("codec_type") == "video" for item in streams
            ):
                missing.append(record.synthetic_id)
        return (
            not missing,
            "FFprobe metadata exists for every formal real and synthetic asset"
            if not missing
            else f"Missing metadata: {', '.join(missing)}",
            len(manifest.assets),
        )

    checks.append(_check("ffprobe_metadata", metadata_check))

    def decode_check() -> tuple[bool, str, int]:
        failed = [
            record.asset_id
            for record in probes.values()
            if not record.video_full_decode or record.audio_full_decode == "FAIL"
        ]
        for record in synthetic.records:
            result = toolchain.run(
                [
                    "-hide_banner",
                    "-nostdin",
                    "-v",
                    "error",
                    "-xerror",
                    "-i",
                    str(paths.synthetic / record.relative_path),
                    "-map",
                    "0:v:0",
                    "-f",
                    "null",
                    "-",
                ],
                timeout_seconds=120,
            )
            if result.returncode != 0:
                failed.append(record.synthetic_id)
        return (
            not failed,
            "Video and all present audio streams completed full decode"
            if not failed
            else f"Decode failures: {', '.join(failed)}",
            len(manifest.assets),
        )

    checks.append(_check("full_decode", decode_check))

    def pts_check() -> tuple[bool, str, int]:
        invalid = [
            record.asset_id
            for record in probes.values()
            if (
                record.timing.non_monotonic_count
                or record.timing.duplicate_pts_count
                or record.timing.missing_pts_count
                or record.timing.invalid_pts_count
                or not record.timing.frame_count
                or record.time_base.num <= 0
                or record.time_base.den <= 0
            )
        ]
        invalid_synthetic = [
            record.synthetic_id
            for record in synthetic.records
            if record.time_base.num <= 0 or record.time_base.den <= 0
        ]
        return (
            not invalid and not invalid_synthetic,
            "All source PTS sequences are monotonic and all time bases are valid"
            if not invalid and not invalid_synthetic
            else f"Invalid PTS/time-base records: {', '.join(invalid + invalid_synthetic)}",
            len(manifest.assets),
        )

    checks.append(_check("pts_and_time_base", pts_check))

    def frame_index_check() -> tuple[bool, str, int]:
        failures = []
        checked = 0
        for asset in manifest.assets:
            index_path = paths.frame_indexes / f"{asset.asset_id}.jsonl"
            if not index_path.is_file():
                failures.append(f"{asset.asset_id}:MISSING_INDEX")
                continue
            records = [FrameIndexRecord.model_validate(row) for row in read_jsonl(index_path)]
            checked += 1
            if not records:
                failures.append(f"{asset.asset_id}:EMPTY_INDEX")
                continue
            pts_values = [record.pts for record in records]
            if any(record.source_sha256 != asset.sha256 for record in records):
                failures.append(f"{asset.asset_id}:SOURCE_HASH_MISMATCH")
            if [record.frame_index for record in records] != list(range(len(records))):
                failures.append(f"{asset.asset_id}:FRAME_INDEX_SEQUENCE")
            if len(set(pts_values)) != len(pts_values) or any(
                right <= left for left, right in pairwise(pts_values)
            ):
                failures.append(f"{asset.asset_id}:PTS_SEQUENCE")
            if asset.sample_class != "SYNTHETIC":
                probe = probes.get(asset.asset_id)
                if (
                    probe is None
                    or len(records) != probe.timing.frame_count
                    or records[0].pts != probe.timing.first_pts
                    or records[-1].pts != probe.timing.last_pts
                ):
                    failures.append(f"{asset.asset_id}:PROBE_INDEX_MISMATCH")
        return (
            not failures,
            "Displayed-frame indexes preserve source SHA, frame order and PTS"
            if not failures
            else f"Frame index failures: {', '.join(failures)}",
            checked,
        )

    checks.append(_check("frame_index_integrity", frame_index_check))

    def annotation_schema_check() -> tuple[bool, str, int]:
        annotation_paths = [
            paths.annotations / "template_primary.jsonl",
            paths.annotations / "template_secondary.jsonl",
            paths.annotations / "development_labels.jsonl",
            paths.annotations / "synthetic_development_reference.jsonl",
            paths.blind_labels / "real_blind_labels.jsonl",
            paths.blind_labels / "synthetic_blind_reference.jsonl",
            paths.annotations / "arbitration_template.jsonl",
        ]
        count = 0
        for path in annotation_paths:
            for row in read_jsonl(path):
                AnnotationRecord.model_validate(row)
                count += 1
        return True, "All annotation JSONL rows satisfy coframe.shot-annotation/v1", count

    checks.append(_check("annotation_schema", annotation_schema_check))

    def annotation_frame_check() -> tuple[bool, str, int]:
        annotation_paths = [
            paths.annotations / "development_labels.jsonl",
            paths.annotations / "synthetic_development_reference.jsonl",
            paths.blind_labels / "real_blind_labels.jsonl",
            paths.blind_labels / "synthetic_blind_reference.jsonl",
            paths.annotations / "arbitration.jsonl",
        ]
        index_cache: dict[str, list[FrameIndexRecord]] = {}
        checked = 0
        failures = []
        for path in annotation_paths:
            for raw in read_jsonl(path):
                row = AnnotationRecord.model_validate(raw)
                if not row.annotation_version.startswith("shot-annotation/v1.1"):
                    continue
                if row.annotation_status == "NOT_STARTED":
                    continue
                records = index_cache.get(row.asset_id)
                if records is None:
                    records = [
                        FrameIndexRecord.model_validate(item)
                        for item in read_jsonl(paths.frame_indexes / f"{row.asset_id}.jsonl")
                    ]
                    index_cache[row.asset_id] = records
                if row.boundary_type == "HARD_CUT":
                    field_groups = [("frame_index", "pts", "presentation_time_us")]
                elif (
                    row.boundary_type
                    in {
                        "FADE_IN",
                        "FADE_OUT",
                        "DISSOLVE",
                        "WIPE",
                        "OTHER_GRADUAL",
                    }
                    or row.start_pts is not None
                ):
                    field_groups = [
                        ("start_frame_index", "start_pts", "start_time_us"),
                        ("end_frame_index", "end_pts", "end_time_us"),
                    ]
                else:
                    field_groups = []
                for index_field, pts_field, time_field in field_groups:
                    frame_index = getattr(row, index_field)
                    pts = getattr(row, pts_field)
                    time_us = getattr(row, time_field)
                    checked += 1
                    if frame_index is None or pts is None or time_us is None:
                        failures.append(f"{row.annotation_id}:{index_field}")
                        continue
                    if frame_index < 0 or frame_index >= len(records):
                        failures.append(f"{row.annotation_id}:{index_field}")
                        continue
                    record = records[frame_index]
                    if (
                        index_field == "end_frame_index"
                        and row.end_boundary_mode == "LAST_INCLUDED_FRAME"
                    ):
                        end_pts = row.end_pts
                        if end_pts is None:
                            failures.append(f"{row.annotation_id}:{index_field}")
                            continue
                        frame_time_base = TimeBase(
                            num=row.time_base_num,
                            den=row.time_base_den,
                        )
                        expected_time_us = media_ticks_to_us(end_pts, frame_time_base)
                        valid = (
                            record.pts < end_pts
                            and (
                                frame_index + 1 == len(records)
                                or records[frame_index + 1].pts >= end_pts
                            )
                            and record.time_base_num == row.time_base_num
                            and record.time_base_den == row.time_base_den
                            and row.end_time_us == expected_time_us
                            and row.end_time == format_media_time_us(expected_time_us)
                        )
                    else:
                        valid = (
                            record.pts == pts
                            and record.presentation_time_us == time_us
                            and record.time_base_num == row.time_base_num
                            and record.time_base_den == row.time_base_den
                        )
                    if not valid:
                        failures.append(f"{row.annotation_id}:{index_field}")
        return (
            not failures,
            "All v1.1 completed/started annotations resolve to exact frame identities"
            if not failures
            else f"Annotation frame failures: {', '.join(failures)}",
            checked,
        )

    checks.append(_check("annotation_frame_identity", annotation_frame_check))

    def split_check() -> tuple[bool, str, int]:
        manifest_ids = {asset.asset_id for asset in manifest.assets}
        split_ids = {asset.asset_id for asset in split.assets}
        missing = manifest_ids - split_ids
        extra = split_ids - manifest_ids
        return (
            not missing and not extra,
            "Every formal asset appears exactly once in the frozen split"
            if not missing and not extra
            else f"Split mismatch; missing={sorted(missing)}, extra={sorted(extra)}",
            len(split.assets),
        )

    checks.append(_check("split_membership", split_check))

    def leakage_check() -> tuple[bool, str, int]:
        result = check_leakage(split, manifest)
        violations = result.get("violations")
        return (
            bool(result.get("status") == "PASS"),
            "No source group or exact hash crosses a split"
            if not violations
            else f"Leakage violations: {violations}",
            len(split.assets),
        )

    checks.append(_check("source_group_leakage", leakage_check))

    def synthetic_boundary_check() -> tuple[bool, str, int]:
        failed = [
            record.synthetic_id
            for record in synthetic.records
            if record.boundary_verification != "PASS" or not record.events
        ]
        categories = {record.synthetic_category for record in synthetic.records}
        required = {
            "two_scene_hard_cut",
            "multi_scene_hard_cut",
            "fade_in",
            "fade_out",
            "cross_dissolve",
            "single_flash_negative",
            "continuous_exposure_change",
            "camera_pan_negative",
            "fast_camera_motion_negative",
            "handheld_shake_negative",
            "foreground_occlusion_negative",
            "low_light_negative",
            "continuous_motion_no_cut",
        }
        missing_categories = sorted(required - categories)
        return (
            not failed and not missing_categories,
            (
                f"{len(synthetic.records)} synthetic videos verified against actual PTS"
                if not failed and not missing_categories
                else f"Failures={failed}; missing categories={missing_categories}"
            ),
            len(synthetic.records),
        )

    checks.append(_check("synthetic_known_boundaries", synthetic_boundary_check))

    def statistics_check() -> tuple[bool, str, int]:
        statistics = DatasetStatistics.model_validate(
            read_json(paths.splits / "dataset_statistics.json")
        )
        real_assets = [asset for asset in manifest.assets if asset.sample_class != "SYNTHETIC"]
        real_sources = {source_group(asset) for asset in real_assets}
        passed = (
            statistics.real_assets == len(real_assets)
            and statistics.synthetic_assets == len(synthetic.records)
            and statistics.independent_real_sources == len(real_sources)
        )
        return (
            passed,
            (
                "Dataset statistics match manifest and source groups"
                if passed
                else "Dataset statistics disagree with manifest"
            ),
            len(manifest.assets),
        )

    checks.append(_check("dataset_statistics", statistics_check))

    def git_sensitive_check() -> tuple[bool, str, int]:
        git_executable = shutil.which("git")
        if git_executable is None:
            raise ValidationError("git executable is unavailable")
        status = subprocess.run(  # noqa: S603
            [
                git_executable,
                "-C",
                str(paths.repo_root),
                "status",
                "--porcelain",
                "--untracked-files=all",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if status.returncode != 0:
            raise ValidationError("git status failed")
        changed_paths: set[Path] = set()
        for line in status.stdout.splitlines():
            if len(line) < 4:
                continue
            raw_path = line[3:]
            if " -> " in raw_path:
                raw_path = raw_path.split(" -> ", 1)[1]
            path = paths.repo_root / raw_path.strip().strip('"')
            if path.is_file():
                changed_paths.add(path)
        findings: list[str] = []
        scanned = 0
        for path in sorted(changed_paths):
            if path.suffix.lower() in {
                ".mp4",
                ".mov",
                ".webm",
                ".mkv",
                ".zip",
                ".jpg",
                ".png",
            }:
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            scanned += 1
            if SENSITIVE_PATTERN.search(content):
                findings.append(path.relative_to(paths.repo_root).as_posix())
        return (
            not findings,
            "No private path, database URL, private key, or literal credential in changed text"
            if not findings
            else f"Sensitive patterns found: {', '.join(findings)}",
            scanned,
        )

    checks.append(_check("git_sensitive_information", git_sensitive_check))

    def docs_link_check() -> tuple[bool, str, int]:
        git_executable = shutil.which("git")
        if git_executable is None:
            raise ValidationError("git executable is unavailable")
        listing = subprocess.run(  # noqa: S603
            [
                git_executable,
                "-C",
                str(paths.repo_root),
                "ls-files",
                "-c",
                "-o",
                "--exclude-standard",
                "--",
                "*.md",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if listing.returncode != 0:
            raise ValidationError("markdown file enumeration failed")
        failures: list[str] = []
        paths_checked = 0
        for relative in sorted(set(listing.stdout.splitlines())):
            path = paths.repo_root / relative
            if not path.is_file():
                continue
            paths_checked += 1
            text = path.read_text(encoding="utf-8")
            if PLACEHOLDER_PATTERN.search(text):
                failures.append(f"{relative}: undeclared placeholder")
            for match in MARKDOWN_LINK_PATTERN.finditer(text):
                target = match.group(1).strip().strip("<>")
                if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                target_path = target.split("#", 1)[0]
                if not target_path:
                    continue
                resolved = (path.parent / target_path).resolve()
                if not resolved.exists():
                    failures.append(f"{relative} -> {target}")
        return (
            not failures,
            "All changed Markdown local links resolve and contain no undeclared placeholders"
            if not failures
            else f"Documentation failures: {failures}",
            paths_checked,
        )

    checks.append(_check("documentation_links", docs_link_check))

    failed = [check for check in checks if check.status != "PASS"]
    report = ValidationReport(
        schema_version="coframe.shot-validation-report/v1",
        generated_at_utc=datetime.now(UTC),
        status="PASS" if not failed else "FAIL",
        checks=checks,
    )
    write_json(paths.metadata / "validation_report.json", report.model_dump(mode="json"))
    return report
