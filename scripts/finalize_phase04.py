"""Finalize Phase 04 machine status and unified defect register."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"
ACCEPT = ROOT / "docs/acceptance"


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def issue(
    identifier: str,
    title: str,
    severity: str,
    status: str,
    description: str,
    evidence: list[str],
) -> dict[str, object]:
    return {
        "id": identifier,
        "title": title,
        "severity": severity,
        "category": "PHASE_04_COALIGN",
        "discovered_stage": "Phase 04",
        "description": description,
        "impact": description,
        "root_cause": "See Phase 04 report and evidence.",
        "reproduction": "Replay the referenced Phase 04 test or experiment.",
        "proposed_resolution": "Implemented for closed items; retained for owner-approved future scope otherwise.",
        "final_acceptance_criteria": "Referenced tests pass and limitations remain explicit."
        if status == "CLOSED"
        else "Requires independent natural multi-device ground truth.",
        "closure_evidence": evidence if status == "CLOSED" else None,
        "current_status": status,
        "blocks_phase_03_2_development": False,
        "owner_authorization_status": "WITHIN_PHASE_04_ENGINEERING_SCOPE"
        if status == "CLOSED"
        else "AWAITING_PHASE_13_SCOPE_REVIEW",
        "owner_deferral_requested": status != "CLOSED",
        "planned_phase": "Phase 04" if status == "CLOSED" else "Phase 13",
        "affected_area": "CoAlign and cross-device evidence",
    }


def main() -> int:
    register = json.loads(REGISTER.read_text(encoding="utf-8"))
    additions = [
        issue(
            "ALIGN-AUTH-MIGRATION-02",
            "Historical shared artifacts could inherit another asset grant",
            "P1",
            "CLOSED",
            "0007 backfill used physical artifact grant identity instead of feature snapshot purpose for another asset.",
            ["backend/migrations/versions/0008_phase040_artifact_auth_repair.py"],
        ),
        issue(
            "ALIGN-FEATUREBUNDLE-SCOPE-01",
            "Run-level auth and incomplete FeatureBundle hid module-specific availability",
            "P1",
            "CLOSED",
            "ASR revocation could block visual reads; v1 lacked risks, dependencies and explicit resource boundaries.",
            [
                "backend/src/coframe_backend/analysis/access.py",
                "backend/src/coframe_backend/analysis/repository.py",
                "contracts/src/coframe_contracts/analysis.py",
            ],
        ),
        issue(
            "ALIGN-WORKER-INTEGRATION-01",
            "CoAlign had no autonomous implementation or Worker/MySQL/API closure",
            "P1",
            "CLOSED",
            "The package was boundary-only and could not produce trusted cross-device mappings.",
            [
                "algorithms/src/coalign",
                "backend/src/coframe_backend/alignment",
                "backend/tests/test_phase04_mysql.py",
            ],
        ),
        issue(
            "ALIGN-NATURAL-MULTIDEVICE-01",
            "Natural independently captured multi-device video with authoritative time truth is unavailable",
            "P2",
            "OPEN",
            "Public controlled derivatives verify engineering behavior but not natural device synchronization accuracy.",
            [],
        ),
        issue(
            "ALIGN-NATURAL-DRIFT-01",
            "Long-duration natural device clock drift remains unverified",
            "P2",
            "OPEN",
            "Controlled affine fixtures pass identifiability gates; no long synchronized multi-phone truth exists.",
            [],
        ),
    ]
    existing = {row["id"] for row in register["issues"]}
    for row in additions:
        if row["id"] not in existing:
            register["issues"].append(row)
    register["issue_count"] = len(register["issues"])
    register["status_summary"] = dict(Counter(row["current_status"] for row in register["issues"]))
    severity = Counter(row["severity"] for row in register["issues"])
    severity.setdefault("P0", 0)
    register["severity_summary"] = dict(severity)
    register["updated_at"] = "2026-12-07"
    register["last_updated_by_stage"] = "Phase 04 CoAlign autonomous alignment"
    register["owner_authorization_record"].update(
        {
            "phase_03_7_status": "PASS_WITH_APPROVED_SCOPE",
            "phase_03_status": "PASS_WITH_APPROVED_SCOPE",
            "phase_04_authorization": "APPROVED",
            "phase_04_status": "OWNER_REVIEW_REQUIRED",
            "phase_05_authorization": "NOT_GRANTED",
        }
    )
    write(REGISTER, register)
    status = {
        "schema_version": "coframe.phase04-status/v1",
        "date": "2026-12-07",
        "PHASE_03_7_STATUS": "PASS_WITH_APPROVED_SCOPE",
        "PHASE_03_STATUS": "PASS_WITH_APPROVED_SCOPE",
        "PHASE_04_AUTHORIZATION": "APPROVED",
        "PHASE_04_STATUS": "OWNER_REVIEW_REQUIRED",
        "PHASE_05_AUTHORIZATION": "NOT_GRANTED",
        "algorithm_version": "coframe.coalign/v0.1",
        "database_migration": "0008_phase040",
        "worker_api_integration": "PASS_WITH_TESTED_SCOPE",
        "controlled_scenarios": 4,
        "controlled_errors_us": 0,
        "actual_controlled_offset_us": 2_000_000,
        "actual_worker_junit": ".tools/phase-04-align/phase04-mysql.junit.xml",
        "full_non_mysql": {
            "tests": 595,
            "passed": 594,
            "skipped": 1,
            "failed": 0,
            "deselected_mysql": 38,
            "junit": ".tools/phase-04-align/full-nonmysql.junit.xml",
        },
        "mysql_phase04": {"tests": 1, "passed": 1, "failed": 0},
        "natural_multidevice_accuracy": "UNVERIFIED",
        "defect_register": {
            "path": REGISTER.relative_to(ROOT).as_posix(),
            "issues": register["issue_count"],
            "status_summary": register["status_summary"],
            "severity_summary": register["severity_summary"],
        },
        "report": "docs/acceptance/phase-04-report.md",
        "next_gate": "docs/acceptance/phase-05-next-stage-gate.md",
    }
    write(ACCEPT / "phase-04-status.json", status)
    print(json.dumps({"status": status["PHASE_04_STATUS"], "defects": register["issue_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
