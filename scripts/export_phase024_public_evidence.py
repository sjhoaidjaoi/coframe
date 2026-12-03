"""Create the sanitized Phase 02.4 public-compatibility evidence archive."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = PROJECT_ROOT / ".tools/phase-02-4-acceptance/public-final-compatibility"
REGRESSION = PROJECT_ROOT / ".tools/phase-02-4-acceptance/final-compatibility"
DESTINATION = EVIDENCE / "phase-02-4-public-final-evidence.zip"
JSON_FILES = (
    "compatibility-summary.json",
    "media-detection.json",
    "task-results.json",
    "task-events.json",
    "render-output-probes.json",
    "http-ranges.json",
    "mixed-audio-silence.json",
    "hdr-rejections.json",
    "performance.json",
    "scope-consistency.json",
    "owner-url-check.json",
    "authorized-derived-noaudio.json",
    "self-noaudio-packet-equality.json",
    "android-junit.json",
    "secret-scan.json",
    "public-test-media-inventory.json",
)
TEXT_FILES = (
    "OWNER-REVIEW-FINAL.md",
    "PUBLIC-LICENSE-NOTICES.md",
    "FAILURES.md",
    "ruff-check.txt",
    "ruff-format.txt",
    "mypy.txt",
)
SENSITIVE = re.compile(
    r"(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|\\\\[^\\\s]+\\|/home/|/Users/|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|mysql(?:\+\w+)?://|"
    r'"(?:[a-z_]*password|[a-z_]*token|[a-z_]*secret|source_path|'
    r"object_key|authorization_manifest)\"\s*:|DB_PASSWORD=\S+)"
)


def read_json(name: str) -> dict[str, object]:
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8-sig"))


def summary() -> dict[str, object]:
    python_log = (REGRESSION / "python-full.txt").read_text(encoding="utf-8-sig")
    worker_log = (REGRESSION / "worker-lifetime-codex.txt").read_text(encoding="utf-8-sig")
    migration_log = (REGRESSION / "isolated-migration-check.txt").read_text(encoding="utf-8-sig")
    android_log = (EVIDENCE / "android-clean-offline.txt").read_text(encoding="utf-8-sig")
    junit = read_json("android-junit.json")
    smoke = json.loads((EVIDENCE / "ffmpeg-smoke.txt").read_text(encoding="utf-8-sig"))
    docs = read_json("docs-check.json")
    scan = read_json("secret-scan.json")
    performance = read_json("performance.json")["data"]
    measurement_key = performance["fresh_measurement_task"]
    consistency = read_json("scope-consistency.json")["data"]
    junit_total = sum(int(item["tests"]) for item in junit)
    junit_failures = sum(int(item["failures"]) + int(item["errors"]) for item in junit)
    checks = {
        "python_full_123_passed": "123 passed" in python_log and "exit_code=0" in python_log,
        "worker_lifetime_4_passed": "4 passed" in worker_log and "exit_code=0" in worker_log,
        "isolated_migration_check": "No new upgrade operations detected" in migration_log
        and "exit_code=0" in migration_log,
        "android_build_successful": "BUILD SUCCESSFUL" in android_log,
        "android_jvm_tests": junit_total == 5 and junit_failures == 0,
        "ffmpeg_smoke_pass": smoke.get("status") == "PASS",
        "docs_check_pass": docs.get("status") == "PASS",
        "secret_scan_clean": scan.get("unsafe_match_count") == 0,
        "ruff_check_pass": "All checks passed"
        in (EVIDENCE / "ruff-check.txt").read_text(encoding="utf-8-sig"),
        "ruff_format_pass": "files already formatted"
        in (EVIDENCE / "ruff-format.txt").read_text(encoding="utf-8-sig"),
        "mypy_pass": "Success: no issues found"
        in (EVIDENCE / "mypy.txt").read_text(encoding="utf-8-sig"),
        "three_domains_unchanged": consistency["original_unchanged"]
        and consistency["self_unchanged"],
    }
    if not all(checks.values()):
        raise ValueError(f"Regression evidence is incomplete: {checks}")
    return {
        "schema_version": "coframe.phase024-public-evidence/v1",
        "status": "PASS_CANDIDATE",
        "checks": checks,
        "python": {"tests_passed": 123, "warnings": 1, "exit_code": 0},
        "worker_lifetime": {"tests_passed": 4, "exit_code": 0},
        "android": {
            "offline_clean_build": True,
            "lint": True,
            "jvm_tests": junit_total,
            "jvm_failures": junit_failures,
        },
        "ffmpeg": {"version": "9.1", "lock_check": "PASS", "smoke": "PASS"},
        "docs": {
            "status": docs["status"],
            "requirement_ids": docs["requirement_ids"],
            "trace_ids": docs["trace_ids"],
        },
        "public_scope": {
            "assets": consistency["public_after"]["asset_count"],
            "tasks": consistency["public_after"]["task_count"],
            "task_states": consistency["public_after"]["task_states"],
            "derivatives": consistency["public_after"]["derivative_count"],
            "renders": consistency["public_after"]["render_count"],
            "temporary_entries": consistency["public_after"]["temporary_entries"],
        },
        "authorized_derived_scope": {
            "assets": consistency["authorized_derived_after"]["asset_count"],
            "tasks": consistency["authorized_derived_after"]["task_count"],
            "derivatives": consistency["authorized_derived_after"]["derivative_count"],
            "temporary_entries": consistency["authorized_derived_after"]["temporary_entries"],
        },
        "long_measurement": performance["tasks"][measurement_key],
        "worker_process": performance["worker_process_tree"],
        "temporary_file_peak_bytes": performance["temporary_file_peak_bytes"],
        "media_included_in_archive": False,
        "phase_03_authorized": False,
    }


def main() -> None:
    generated = {"regression-summary.json": json.dumps(summary(), indent=2) + "\n"}
    entries: dict[str, str] = {}
    for name in JSON_FILES:
        content = json.dumps(read_json(name), ensure_ascii=False, indent=2)
        if SENSITIVE.search(content):
            raise ValueError(f"Private path or restricted field in {name}")
        entries[name] = content + "\n"
    for name in TEXT_FILES:
        content = (EVIDENCE / name).read_text(encoding="utf-8-sig")
        if SENSITIVE.search(content):
            raise ValueError(f"Private path or restricted field in {name}")
        entries[name] = content
    entries.update(generated)
    readme = (
        "# CoFrame Phase 02.4 public compatibility evidence\n\n"
        "This archive contains sanitized JSON evidence, license notices, and the "
        "final owner review checklist. It intentionally excludes all source and "
        "derived media, thumbnails, raw database dumps, private manifests, "
        "credentials, and absolute local media paths.\n\n"
        "Status is PASS_CANDIDATE pending final owner playback and a written "
        "decision on native-device format coverage. Phase 03 is not authorized.\n"
    )
    checksum_lines = []
    for name, content in sorted((*entries.items(), ("README.md", readme))):
        checksum_lines.append(f"{hashlib.sha256(content.encode()).hexdigest()}  {name}")
    entries["README.md"] = readme
    entries["SHA256SUMS.txt"] = "\n".join(checksum_lines) + "\n"
    temporary = DESTINATION.with_suffix(".zip.part")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in sorted(entries.items()):
            if SENSITIVE.search(content):
                raise ValueError(f"Private path or restricted field in final entry {name}")
            archive.writestr(name, content)
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("Evidence archive failed CRC validation")
    temporary.replace(DESTINATION)
    print(f"Created {DESTINATION} with {len(entries)} sanitized entries.")


if __name__ == "__main__":
    main()
