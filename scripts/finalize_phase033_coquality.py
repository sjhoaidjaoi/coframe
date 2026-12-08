"""Finalize Phase 03.3 registry, status, checks and public/review archives."""

# ruff: noqa: E501

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zipfile import ZIP_DEFLATED, ZipFile

from coframe_evaluation.cokey.config import load_frozen as load_cokey_frozen
from coframe_evaluation.coquality.config import load_frozen as load_quality_frozen
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file

OUT = ROOT / ".tools/phase-03-3-coquality"
FINAL_CONTROLLED = OUT / "controlled-final-r8"
FINAL_NATURAL = OUT / "run-natural-final-r3"
REGISTRY = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"
STATUS = ROOT / "docs/acceptance/phase-03-3-status.json"
REPORT = ROOT / "docs/acceptance/phase-03-3-report.md"
GATE = ROOT / "docs/acceptance/phase-03-4-next-stage-gate.md"
PUBLIC_ARCHIVE = OUT / "phase-03-3-coquality-r4.zip"
REVIEW_ARCHIVE = OUT / "phase-03-3-coquality-r4-local-review.zip"
RECEIPT = OUT / "archive-verification-r4.json"
PUBLIC_JUNIT = OUT / "phase033-public.junit.xml"
PUBLIC_MANIFEST = "SHA256SUMS.txt"
REVIEW_MANIFEST = "SHA256SUMS-local-review.txt"


def _load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8-sig")))


def _issue(
    issue_id: str,
    title: str,
    severity: str,
    category: str,
    description: str,
    evidence: list[str],
    reproduction: str,
    root_cause: str,
    impact: str,
    status: str,
    area: str,
    blocking_scope: str,
    phase: str,
    resolution: str,
    criteria: str,
    deferred: bool,
    authorization: str,
    closure: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": category,
        "discovered_stage": "Phase 03.3 CoQuality engineering",
        "description": description,
        "original_evidence_paths": evidence,
        "reproduction": reproduction,
        "root_cause": root_cause,
        "impact": impact,
        "current_status": status,
        "affected_area": area,
        "blocks_phase_03_2_development": False,
        "blocking_scope": blocking_scope,
        "planned_phase": phase,
        "proposed_resolution": resolution,
        "final_acceptance_criteria": criteria,
        "owner_deferral_requested": deferred,
        "owner_authorization_status": authorization,
        "closure_evidence": closure,
    }


def _upsert(issues: list[dict[str, Any]], row: dict[str, Any]) -> None:
    for index, issue in enumerate(issues):
        if issue["id"] == row["id"]:
            issues[index] = row
            return
    issues.append(row)


def update_registry() -> dict[str, Any]:
    registry = _load(REGISTRY)
    registry["phase"] = "03.1 final engineering, 03.2 CoKey and 03.3 CoQuality"
    registry["last_updated_by_stage"] = "Phase 03.3 CoQuality engineering closure"
    registry["updated_at"] = "2026-12-06"
    registry["owner_authorization_record"] = {
        "received_at": "2026-12-06",
        "source": "Owner Phase 03.3 conditional authorization",
        "phase_03_1_status": "PASS_WITH_APPROVED_SCOPE",
        "phase_03_2_authorization": "APPROVED",
        "phase_03_2_status": "PASS_WITH_APPROVED_SCOPE",
        "phase_03_3_authorization": "APPROVED",
        "phase_03_3_status": "OWNER_REVIEW_REQUIRED",
        "phase_03_4_authorization": "NOT_GRANTED",
        "human_ground_truth": "DEFERRED_TO_PHASE_13",
        "formal_blind_evaluation": "DEFERRED_TO_PHASE_13",
        "device_and_long_duration": "DEFERRED_TO_PHASE_12",
        "coshot_cokey_coquality_worker": "DEFERRED_TO_PHASE_03_6",
        "project_permissions": "DEFERRED_TO_PHASE_08",
    }
    issues = registry["issues"]
    _upsert(
        issues,
        _issue(
            "COKEY-EFFECTIVE-BUDGET-01",
            "Invalid CoKey candidates consumed global budget before validity filtering",
            "P1",
            "BUDGET_ALLOCATION_DEFECT",
            "CoKey v0.1 allocated budget before proving that a shot had a valid candidate. A long invalid/black shot could consume scarce frames before a short valid shot.",
            ["docs/acceptance/phase-03-3-report.md", "tests/test_cokey.py"],
            "Use a long invalid shot plus a short valid shot, set global budget to one and run the former allocation order.",
            "Demand was calculated from candidate count before candidate validity.",
            "A valid shot could receive no keyframe despite scarce budget being consumed by an invalid shot.",
            "CLOSED",
            "CoKey budget allocation",
            "Closed for the CoKey v0.1.1 engineering contract.",
            "Phase 03.3 entry repair",
            "Compute valid candidates before demand/allocation and distinguish NO_VALID_CANDIDATE from budget exhaustion.",
            "Invalid shots consume zero budget; valid shots receive coverage first; zero-budget and all-invalid cases are explicit.",
            False,
            "NOT_REQUIRED",
            [
                "tests/test_cokey.py::test_invalid_shots_do_not_consume_budget_before_valid_shots",
                "tests/test_cokey.py::test_multiple_invalid_shots_and_partial_validity_are_distinguished",
                ".tools/phase-03-3-coquality/phase033.junit.xml",
            ],
        ),
    )
    _upsert(
        issues,
        _issue(
            "COKEY-INPUT-IDENTITY-01",
            "CoKey did not fail closed on all shot and stream identity contradictions",
            "P1",
            "FRAME_IDENTITY_INTEGRITY",
            "Duplicate interval IDs, detector mismatch, midstream first-PTS/time-base changes, non-monotonic PTS, inconsistent shot endpoints and EOF duration contradictions were not all rejected before v0.1.1.",
            ["docs/acceptance/phase-03-3-report.md", "tests/test_cokey.py"],
            "Mutate interval IDs, detector identity, first PTS, PTS order, relative endpoints or final frame duration and call CoKey.collect.",
            "Identity checks covered only source hash, stream and selected frame continuity.",
            "A structurally plausible but wrongly identified shot/frame could enter keyframe selection.",
            "CLOSED",
            "CoKey input identity",
            "Closed for the CoKey v0.1.1 engineering contract.",
            "Phase 03.3 entry repair",
            "Validate unique IDs, common detector identity, exact PTS/time base, monotonic stream, contiguous intervals and EOF proof.",
            "Every tested identity or time contradiction fails before output.",
            False,
            "NOT_REQUIRED",
            [
                "tests/test_cokey.py::test_duplicate_interval_and_detector_identity_are_rejected",
                "tests/test_cokey.py::test_midstream_first_pts_time_base_and_eof_identity_changes_are_rejected",
            ],
        ),
    )
    _upsert(
        issues,
        _issue(
            "COKEY-MATH-DOC-01",
            "CoKey design formula did not exactly describe normalized first-selection and diversity terms",
            "P3",
            "ALGORITHM_DOCUMENTATION",
            "The v0.1 document described the greedy score as an unnormalized sum and did not fully state the first-selection time term, diversity threshold and validity-before-budget rule.",
            [
                "docs/algorithms/phase-03/cokey-algorithm-design.md",
                "docs/algorithms/phase-03/coquality-algorithm-design.md",
            ],
            "Compare selector scoring, tie breaks, allocation order and complexity with the former formulas.",
            "Documentation drifted from the actual deterministic implementation.",
            "Reviewers could implement or audit the wrong objective.",
            "CLOSED",
            "CoKey mathematical documentation",
            "Documentation-only defect; no historical evidence rewritten.",
            "Phase 03.3 entry repair",
            "Document actual terms, weights, first selection, diversity threshold and validity-before-allocation.",
            "Formula, pseudocode and complexity match the frozen v0.1.1 source.",
            False,
            "NOT_REQUIRED",
            ["docs/algorithms/phase-03/coquality-algorithm-design.md"],
        ),
    )
    for issue in issues:
        if issue["id"] == "COKEY-QUALITY-PROXY-01":
            issue["current_status"] = "CLOSED"
            issue["owner_deferral_requested"] = False
            issue["owner_authorization_status"] = "AUTHORIZED_AND_IMPLEMENTED_PHASE_03_3"
            issue["closure_evidence"] = [
                "docs/acceptance/phase-03-3-report.md",
                ".tools/phase-03-3-coquality/verification.json",
                "tests/test_coquality.py::test_formal_quality_feeds_new_cokey_version_and_missing_frames_stay_unknown",
            ]
            issue["impact"] = (
                "The provisional proxy is no longer used for the new formal-quality keyframe version. "
                "Natural human technical-quality accuracy remains a separate Phase 13 issue."
            )
    _upsert(
        issues,
        _issue(
            "COQUALITY-HUMAN-QUALITY-01",
            "Natural-video CoQuality accuracy needs independent human technical labels",
            "P1",
            "ALGORITHM_ACCEPTANCE_GAP",
            "Controlled degradation and real engineering runs pass, but no independent human labels cover natural blur, blur intent, exposure intent, motion, occlusion or interval boundaries.",
            [
                "docs/acceptance/phase-03-3-report.md",
                ".tools/phase-03-3-coquality/run-natural-final-r3",
            ],
            "Score natural intervals without an independently labeled quality/risk set.",
            "The owner deferred human ground truth to Phase 13.",
            "Natural component accuracy and interval metrics cannot be claimed.",
            "DEFERRED_NOT_CLOSED",
            "CoQuality natural accuracy",
            "Blocks natural accuracy or subjective-quality claims, not the engineering contract.",
            "Phase 13",
            "Create independent grouped labels and report component rank, interval F1/IoU, abstention and errors.",
            "Grouped human metrics, uncertainty intervals, failures and source-level comparisons are reproducible.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
        ),
    )
    _upsert(
        issues,
        _issue(
            "COQUALITY-MOTION-NATURAL-01",
            "Twenty-eight natural motion-risk intervals require human review",
            "P2",
            "ALGORITHM_REVIEW_GAP",
            "The final natural run produced 28 MOTION_UNSTABLE intervals. AI-assisted contact-sheet review cannot distinguish intentional fast movement, valid handheld shake and undesirable instability without human labels.",
            [
                "docs/acceptance/phase-03-3-report.md",
                ".tools/phase-03-3-coquality/run-natural-final-r3/quality",
            ],
            "Inspect Hoian, Maasai and other motion-risk intervals against synchronized source video.",
            "Global affine acceleration is a technical proxy; user intent and acceptable handheld motion are not observed.",
            "Motion risks remain review evidence and cannot drive automatic deletion.",
            "DEFERRED_NOT_CLOSED",
            "Natural motion stability",
            "Blocks natural motion accuracy and deletion claims.",
            "Phase 13",
            "Have independent reviewers label smooth motion, intentional shake, high-frequency instability and unknown.",
            "Report per-group precision, recall, interval IoU, abstention and the Hoian/Maasai cases.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
        ),
    )
    _upsert(
        issues,
        _issue(
            "COQUALITY-FREEZE-AMBIGUITY-01",
            "Static scenes and decoded freeze can be visually indistinguishable without extra evidence",
            "P2",
            "ALGORITHM_LIMITATION",
            "A static real scene and a frozen repeated frame can produce the exact same pixels while source timestamps continue. The conservative final rule returns uncertainty for static-like repetition and only marks contextual 1.8-second anomalies as suspected freeze.",
            ["docs/acceptance/phase-03-3-report.md", "tests/test_coquality.py"],
            "Compare a completely static scene, an image-like long shot and an abrupt repeated segment without camera/timecode evidence.",
            "Pixel-only evidence cannot identify why identical display frames were encoded.",
            "Some true freezes may remain UNKNOWN and some suspected anomalies still need review.",
            "DEFERRED_NOT_CLOSED",
            "Freeze and static-scene distinction",
            "Blocks automatic freeze deletion and strong recall claims.",
            "Phase 13",
            "Add timecode/camera metadata or human confirmation and evaluate false invalidation on static scenes.",
            "Distinguish ambiguous static scenes from confirmed freeze without auto-deleting normal material.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
        ),
    )
    _upsert(
        issues,
        _issue(
            "DEVICE-QUALITY-PHYSICAL-01",
            "CoQuality has no physical low-end CPU or memory certification",
            "P2",
            "DEVICE_VERIFICATION_GAP",
            "The 17-source run used a high-end host and current-process working set only; physical low-memory, low-core and long-duration behavior remains unverified.",
            [
                "docs/acceptance/phase-03-3-report.md",
                ".tools/phase-03-3-coquality/run-natural-final-r3/natural-results.json",
            ],
            "No physical low-end device was available.",
            "Device qualification is scheduled to Phase 12.",
            "No minimum hardware or long-run quality analysis claim is possible.",
            "DEFERRED_NOT_CLOSED",
            "CoQuality resource behavior",
            "Blocks minimum-device and long-soak certification.",
            "Phase 12",
            "Measure wall time, CPU, working/private/commit memory and failures on physical lower-end hosts.",
            "Bounded streaming behavior is recorded on real hardware with typed resource failure.",
            True,
            "APPROVED_DEFERRED_PHASE_12",
        ),
    )
    _upsert(
        issues,
        _issue(
            "INT-COQUALITY-WORKER-01",
            "CoQuality is not integrated with TaskService, MySQL features or Android",
            "P1",
            "PRODUCT_INTEGRATION_GAP",
            "Phase 03.3 delivers a pure offline algorithm, local runner and immutable JSON evidence. It does not publish feature versions through Worker/MySQL or expose Android quality UI.",
            ["docs/acceptance/phase-03-3-report.md", "scripts/run_phase033_coquality.py"],
            "Search backend tables and TaskService for QualityWindow or CoQuality job handlers.",
            "The owner limited Phase 03.3 to offline algorithm development and keyframe/feature connection.",
            "Automatic product analysis, authorization withdrawal propagation and Android quality inspection are unavailable.",
            "DEFERRED_NOT_CLOSED",
            "Worker, MySQL and Android quality integration",
            "Blocks product pipeline, not the current engineering algorithm review.",
            "Phase 03.6 / product UI phase",
            "Integrate idempotent cancellable tasks, immutable quality versions, authorization recheck and client query.",
            "Worker/MySQL/API/Android use the same quality and keyframe version with withdrawal tests.",
            True,
            "APPROVED_DEFERRED_PHASE_03_6",
        ),
    )
    required = {
        "id",
        "description",
        "severity",
        "discovered_stage",
        "original_evidence_paths",
        "reproduction",
        "root_cause",
        "affected_area",
        "proposed_resolution",
        "planned_phase",
        "blocks_phase_03_2_development",
        "owner_authorization_status",
        "final_acceptance_criteria",
        "current_status",
        "closure_evidence",
    }
    for issue in issues:
        missing = required - issue.keys()
        if missing:
            raise ValueError(f"Registry issue {issue['id']} missing {sorted(missing)}")
    severity = Counter(issue["severity"] for issue in issues)
    registry["issue_count"] = len(issues)
    registry["severity_summary"] = {
        level: severity.get(level, 0) for level in ("P0", "P1", "P2", "P3")
    }
    registry["status_summary"] = dict(
        sorted(Counter(issue["current_status"] for issue in issues).items())
    )
    registry["owner_approval_required_issue_ids"] = sorted(
        issue["id"]
        for issue in issues
        if issue["current_status"] not in {"CLOSED", "RESOLVED_SCOPE_DETAIL"}
    )
    write_json(REGISTRY, registry)
    return registry


def _sanitize_junit() -> None:
    raw = (OUT / "phase033.junit.xml").read_text(encoding="utf-8")
    sanitized = re.sub(r'hostname="[^"]*"', 'hostname="redacted"', raw)
    PUBLIC_JUNIT.write_text(sanitized, encoding="utf-8")


def _archive_paths(include_review: bool) -> dict[str, bytes]:
    paths: list[Path] = []
    for directory in (
        ROOT / "algorithms/src/cokey",
        ROOT / "algorithms/src/coquality",
        ROOT / "evaluation/src/coframe_evaluation/cokey",
        ROOT / "evaluation/src/coframe_evaluation/coquality",
        FINAL_NATURAL / "quality",
        FINAL_NATURAL / "assets",
        FINAL_CONTROLLED,
    ):
        paths.extend(
            path
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.casefold() in {".py", ".json", ".jsonl"}
        )
    paths.extend(
        [
            ROOT / "evaluation/configs/cokey/frozen.json",
            ROOT / "evaluation/configs/cokey/frozen-v0.1.1.json",
            ROOT / "evaluation/configs/coquality/frozen.json",
            ROOT / "scripts/run_phase033_controlled.py",
            ROOT / "scripts/run_phase033_coquality.py",
            ROOT / "scripts/verify_phase033_coquality.py",
            ROOT / "tests/test_cokey.py",
            ROOT / "tests/test_cokey_integration.py",
            ROOT / "tests/test_coquality.py",
            ROOT / "tests/test_coquality_integration.py",
            ROOT / "AGENTS.md",
            ROOT / "algorithms/README.md",
            ROOT / "evaluation/README.md",
            ROOT / "README.md",
            ROOT / "docs/03-requirements.md",
            ROOT / "docs/11-development-roadmap.md",
            ROOT / "docs/14-requirements-traceability.md",
            ROOT / "docs/algorithms/phase-03/overview.md",
            ROOT / "docs/algorithms/phase-03/implementation-roadmap.md",
            ROOT / "docs/algorithms/phase-03/feature-contracts.md",
            ROOT / "docs/algorithms/phase-03/cokey-algorithm-design.md",
            ROOT / "docs/algorithms/phase-03/coquality-algorithm-design.md",
            ROOT / "docs/acceptance/phase-03-2-next-stage-gate.md",
            REPORT,
            STATUS,
            GATE,
            REGISTRY,
            PUBLIC_JUNIT,
            FINAL_NATURAL / "natural-results.json",
            FINAL_NATURAL / "media-manifest.jsonl",
            OUT / "verification.json",
        ]
    )
    entries = {
        path.relative_to(ROOT).as_posix(): path.read_bytes()
        for path in sorted(set(paths))
        if path.is_file()
    }
    if include_review:
        for path in sorted((FINAL_NATURAL / "visual-review").glob("*.jpg")):
            entries[f"local-review/{path.name}"] = path.read_bytes()
    else:
        entries["EXCLUDED_RAW_MEDIA_AND_CONTACT_SHEETS.txt"] = (
            b"Raw media and contact sheets are excluded from the public archive.\n"
        )
    entries["README.md"] = (
        b"# CoFrame Phase 03.3 CoQuality review\n\n"
        b"Status: OWNER_REVIEW_REQUIRED. Phase 03.4 is not authorized.\n"
        b"Controlled degradation is not natural human ground truth.\n"
        b"Suspected intervals never authorize deleting an original asset.\n"
    )
    return entries


def _scan(entries: dict[str, bytes], *, media_allowed: bool, hostname: str) -> list[str]:
    patterns = [
        re.compile(rb"(?i)wangiii"),
        re.compile(rb"(?i)[A-Z]:[\\/]+Users[\\/]+"),
        re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(rb"(?i)(?:OPENAI_API_KEY|ANTHROPIC_API_KEY)\s*[=:]"),
        re.compile(re.escape(hostname.encode()), re.IGNORECASE),
    ]
    findings: list[str] = []
    for name, data in entries.items():
        normalized = data.replace(b"\\\\", b"\\")
        if any(pattern.search(data) or pattern.search(normalized) for pattern in patterns):
            findings.append(name)
        if not media_allowed and data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            findings.append(name)
    return sorted(set(findings))


def _zip(
    path: Path,
    manifest_name: str,
    entries: dict[str, bytes],
    *,
    media_allowed: bool,
    hostname: str,
) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(path)
    findings = _scan(entries, media_allowed=media_allowed, hostname=hostname)
    if findings:
        raise ValueError(f"Sensitive scan failed: {findings}")
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(entries.items())
    ).encode()
    payload = {**entries, manifest_name: manifest}
    temporary = path.with_suffix(".zip.part")
    with ZipFile(temporary, "x", compression=ZIP_DEFLATED, compresslevel=7) as archive:
        for name, data in sorted(payload.items()):
            archive.writestr(name, data)
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("CRC failure")
        rows = archive.read(manifest_name).decode().splitlines()
        expected = {name: digest for digest, name in (row.split("  ", 1) for row in rows)}
        if set(expected) != set(payload) - {manifest_name}:
            raise ValueError("ZIP/manifest member mismatch")
        for name, digest in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f"Member hash mismatch: {name}")
    temporary.replace(path)
    return {
        "name": path.name,
        "path": path.relative_to(ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "members": len(payload),
        "crc": "PASS",
        "member_hashes": "PASS",
        "sensitive_scan": "PASS",
        "raw_media_included": False,
        "contact_sheets_included": media_allowed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if PUBLIC_ARCHIVE.exists() or REVIEW_ARCHIVE.exists():
        raise FileExistsError("Phase 03.3 archives already exist")
    quality_frozen, quality_config = load_quality_frozen()
    cokey_frozen, cokey_config = load_cokey_frozen()
    natural = _load(FINAL_NATURAL / "natural-results.json")
    controlled = _load(FINAL_CONTROLLED / "controlled-results.json")
    verification = _load(OUT / "verification.json")
    if not (
        natural["quality_source_sha256"] == quality_frozen["source_sha256"]
        and natural["quality_config_sha256"] == quality_config.sha256
        and natural["cokey_source_sha256"] == cokey_frozen["source_sha256"]
        and natural["cokey_config_sha256"] == cokey_config.sha256
        and controlled["algorithm_source_sha256"] == quality_frozen["source_sha256"]
        and controlled["config_sha256"] == quality_config.sha256
        and verification["status"] == "PASS"
    ):
        raise ValueError("Final evidence does not match frozen algorithm identities")
    _sanitize_junit()
    registry = update_registry()
    status = _load(STATUS)
    status["verification"]["sha256"] = sha256_file(OUT / "verification.json")
    status["verification"]["evidence_hashes"] = {
        "natural": sha256_file(FINAL_NATURAL / "natural-results.json"),
        "controlled": sha256_file(FINAL_CONTROLLED / "controlled-results.json"),
        "junit": sha256_file(OUT / "phase033.junit.xml"),
        "public_junit": sha256_file(PUBLIC_JUNIT),
    }
    status["defect_registry"] = {
        "path": REGISTRY.relative_to(ROOT).as_posix(),
        "issue_count": registry["issue_count"],
        "status_summary": registry["status_summary"],
        "severity_summary": registry["severity_summary"],
    }
    status["archives"] = {
        "public": PUBLIC_ARCHIVE.relative_to(ROOT).as_posix(),
        "local_review": REVIEW_ARCHIVE.relative_to(ROOT).as_posix(),
        "public_sha256": None,
        "local_review_sha256": None,
        "public_excludes_raw_media_and_images": True,
        "local_review_excludes_raw_video": True,
    }
    write_json(STATUS, status)
    hostname = __import__("socket").gethostname()
    public = _zip(
        PUBLIC_ARCHIVE,
        PUBLIC_MANIFEST,
        _archive_paths(False),
        media_allowed=False,
        hostname=hostname,
    )
    review = _zip(
        REVIEW_ARCHIVE,
        REVIEW_MANIFEST,
        _archive_paths(True),
        media_allowed=True,
        hostname=hostname,
    )
    protected = {
        "r5": ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r5.zip",
        "r6": ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r6.zip",
        "r7_r2": ROOT
        / ".tools/phase-03-1-final-engineering/phase-03-1-final-engineering-r7-r2.zip",
        "phase_03_2_r3": ROOT / ".tools/phase-03-2-cokey/phase-03-2-cokey-r3.zip",
    }
    receipt = {
        "schema_version": "coframe.phase033-archive-verification/v1",
        "verified_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS",
        "public": public,
        "local_review": review,
        "protected_historical_hashes": {
            name: sha256_file(path) for name, path in protected.items()
        },
        "historical_archives_overwritten": False,
        "blind_test_accessed": False,
        "external_model_called": False,
    }
    write_json(RECEIPT, receipt)
    status["archives"] = {
        "public": public["path"],
        "local_review": review["path"],
        "public_sha256": public["sha256"],
        "local_review_sha256": review["sha256"],
        "public_excludes_raw_media_and_images": True,
        "local_review_excludes_raw_video": True,
    }
    write_json(STATUS, status)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
