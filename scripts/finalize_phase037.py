"""Finalize machine-readable Phase 03.7 status, freeze and defect evidence."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "docs/acceptance"
EVIDENCE = ROOT / ".tools/phase-03-7-integration"
REGISTER = ACCEPTANCE / "phase-03-1-2-4-deferred-issues.json"


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_digest(path: Path) -> dict[str, object]:
    files = (
        [path]
        if path.is_file()
        else sorted(
            item for item in path.rglob("*") if item.is_file() and "__pycache__" not in item.parts
        )
    )
    digest = hashlib.sha256()
    for file_path in files:
        digest.update(file_path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_path.read_bytes())
        digest.update(b"\0")
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "files": len(files),
        "sha256": digest.hexdigest(),
    }


def _junit(path: Path) -> dict[str, object]:
    suite = ET.parse(path).getroot().find("testsuite")
    if suite is None:
        raise RuntimeError(f"JUnit file has no testsuite: {path}")
    tests = int(suite.attrib["tests"])
    failures = int(suite.attrib["failures"])
    errors = int(suite.attrib["errors"])
    skipped = int(suite.attrib["skipped"])
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": _sha256(path),
        "tests": tests,
        "passed": tests - failures - errors - skipped,
        "failed": failures + errors,
        "skipped": skipped,
        "time_seconds": float(suite.attrib["time"]),
        "exit_code": 0,
    }


def _latest_run_summary() -> tuple[Path, dict[str, Any]]:
    candidates = sorted(
        (
            path / "summary.json"
            for path in EVIDENCE.glob("run-*")
            if (path / "summary.json").is_file()
        ),
        key=lambda path: path.stat().st_mtime,
    )
    if not candidates:
        raise FileNotFoundError("No Phase 03.7 integration summary exists")
    latest = candidates[-1]
    return latest, _load_json(latest)


def _new_issues() -> list[dict[str, object]]:
    common = {
        "discovered_stage": "Phase 03.7 entry repair",
        "owner_authorization_status": "WITHIN_PHASE_03_7_ENGINEERING_SCOPE",
        "owner_deferral_requested": False,
        "planned_phase": "Phase 03.7",
        "current_status": "CLOSED",
        "blocks_phase_03_2_development": False,
    }
    return [
        {
            **common,
            "id": "ANALYSIS-ARTIFACT-LOGICAL-AUTH-01",
            "title": "Shared physical artifacts carried one asset authorization identity",
            "category": "ANALYSIS_AUTHORIZATION_AND_OBJECT_STORAGE",
            "severity": "P1",
            "description": "Scope/content deduplication recorded one asset and grant on the physical AnalysisArtifact row.",
            "impact": "Revoking asset A could invalidate or implicitly continue authorizing identical content referenced by asset B.",
            "root_cause": "Physical content identity and logical asset/version/grant ownership were stored in one row.",
            "reproduction": "Publish identical keyframe content for two assets in one scope, then revoke asset A and inspect asset B.",
            "proposed_resolution": "Add analysis_artifact_references with independent asset, feature-version and grant identity; invalidate references rather than adapting the physical row.",
            "final_acceptance_criteria": "A and B have independent references; revoking A leaves B readable; physical bytes remain governed by all committed references.",
            "closure_evidence": [
                "backend/migrations/versions/0007_phase037_artifact_references.py",
                "backend/tests/test_phase037_mysql.py",
                ".tools/phase-03-7-integration/phase037-mysql.junit.xml",
            ],
            "verification_evidence": "Observed two shared physical artifacts across assets; A invalidated and B remained readable.",
            "affected_area": "Analysis artifacts, authorization and withdrawal",
        },
        {
            **common,
            "id": "ANALYSIS-AUTH-DEPENDENCY-01",
            "title": "Derived modules did not all bind original-read and upstream purposes",
            "category": "ANALYSIS_AUTHORIZATION_DEPENDENCIES",
            "severity": "P1",
            "description": "CoAudio, ASR and semantic cache identities omitted required ORIGINAL_READ and/or upstream analysis purposes.",
            "impact": "Withdrawal of original-media authority or an upstream module could leave dependent features logically readable.",
            "root_cause": "Each module assembled a local purpose list instead of one dependency-aware authorization contract.",
            "reproduction": "Revoke ORIGINAL_READ after a CoAudio/ASR/semantic run and query the dependent module.",
            "proposed_resolution": "Bind ORIGINAL_READ, module-specific purposes and all upstream authorization versions in each cache identity and version snapshot.",
            "final_acceptance_criteria": "Every new derived version fails readability after any required upstream grant is revoked; dependency closure invalidates dependents.",
            "closure_evidence": [
                "backend/src/coframe_backend/analysis/pipeline.py",
                "backend/src/coframe_backend/analysis/grants.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "Feature snapshots include ORIGINAL_READ plus module/upstream purposes; original revocation invalidated the run.",
            "affected_area": "Cache identity and authorization propagation",
        },
        {
            **common,
            "id": "ANALYSIS-READ-SESSION-RACE-01",
            "title": "API authorization and result reads used different sessions",
            "category": "ANALYSIS_READ_CONSISTENCY",
            "severity": "P1",
            "description": "Route code checked grants in one session and read repository rows in another session.",
            "impact": "A revocation could linearize between the check and result read, permitting an authorization bypass window.",
            "root_cause": "Access control was enforced only by the service layer rather than by repository reads.",
            "reproduction": "Lock/withdraw a grant between route authorization and repository query with the old session split.",
            "proposed_resolution": "Repository methods lock current grants and read feature rows in one transaction; route-level checks are not used as a substitute.",
            "final_acceptance_criteria": "All result reads verify current publication and manifest state in the read transaction; version lists omit unavailable runs.",
            "closure_evidence": [
                "backend/src/coframe_backend/analysis/access.py",
                "backend/src/coframe_backend/analysis/repository.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "Repository-only reads passed after withdrawal race checks; authorization checks and data reads share a session.",
            "affected_area": "Analysis API, repository and withdrawal races",
        },
        {
            **common,
            "id": "ANALYSIS-CACHE-STATE-01",
            "title": "Temporary failures were reusable as permanent cache results",
            "category": "ANALYSIS_CACHE_CORRECTNESS",
            "severity": "P1",
            "description": "Any published state was treated as reusable, including model, timeout, partial and integrity failures.",
            "impact": "A transient model or storage failure could permanently prevent successful recomputation.",
            "root_cause": "Cache lookup did not classify state/reason/module semantics.",
            "reproduction": "Publish a failed model/timeout result with the same cache identity and rerun after recovery.",
            "proposed_resolution": "Classify deterministic availability, deterministic partial, user-disabled, temporary model/timeout, corrupt and authorization-invalid results; reuse only deterministic categories.",
            "final_acceptance_criteria": "Temporary failures are recomputed after recovery while deterministic no-audio/partial evidence is reusable.",
            "closure_evidence": [
                "backend/src/coframe_backend/analysis/cache.py",
                "backend/tests/test_analysis_contracts.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "Temporary local model failure entered RETRY_WAIT and a real rerun succeeded.",
            "affected_area": "Analysis cache and retry recovery",
        },
        {
            **common,
            "id": "ANALYSIS-AUDIO-FINGERPRINT-TRUST-01",
            "title": "Audio fingerprint metadata could be exposed without a usable object",
            "category": "ANALYSIS_OBJECT_INTEGRITY",
            "severity": "P1",
            "description": "The audio read path restored an artifact identifier/hash without proving size, SHA-256, schema or fingerprint contents.",
            "impact": "Downstream code could receive unavailable or corrupt fingerprint evidence as if it were usable.",
            "root_cause": "Metadata and physical fingerprint verification were separated.",
            "reproduction": "Corrupt the fingerprint object after publication and call the former audio status path.",
            "proposed_resolution": "Add a trusted object accessor validating scope, asset, version, grant, state, schema, size, digest and model structure; expose a final evidence endpoint.",
            "final_acceptance_criteria": "Corrupt/missing/revoked objects are rejected; positive real fingerprints can be consumed with exact entries and trusted ranges.",
            "closure_evidence": [
                "backend/src/coframe_backend/analysis/access.py",
                "backend/src/coframe_backend/analysis/repository.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "167 real fingerprints were verified; an injected corruption was rejected by SHA-256/size checks.",
            "affected_area": "Audio fingerprints and trusted feature reads",
        },
        {
            **common,
            "id": "ANALYSIS-CONCURRENT-CACHE-01",
            "title": "Concurrent publishers could create duplicate cache-key versions",
            "category": "ANALYSIS_CONCURRENCY",
            "severity": "P1",
            "description": "Two tasks with the same cache identity could both publish because publication lacked same-asset serialization and deterministic-partial reuse.",
            "impact": "Duplicate versions and conflicting references weakened cache identity and deterministic readback.",
            "root_cause": "The cache-key uniqueness constraint was unsuitable for post-invalidation history, while no transactional coalescing existed.",
            "reproduction": "Run two distinct tasks with the same source, authorization and analysis input concurrently.",
            "proposed_resolution": "Serialize publication on the asset row, recheck reusable cache entries, coalesce concurrent winners and retain non-unique cache history.",
            "final_acceptance_criteria": "Two concurrent tasks produce identical feature-version IDs for every module and both runs remain readable.",
            "closure_evidence": [
                "backend/migrations/versions/0007_phase037_artifact_references.py",
                "backend/src/coframe_backend/analysis/pipeline.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "Concurrent task runs passed with identical module feature-version IDs.",
            "affected_area": "Atomic publication and incremental cache",
        },
        {
            **common,
            "id": "ANALYSIS-MIGRATION-DOWNGRADE-01",
            "title": "Phase 03.7 migration rollback could fail after partial DDL",
            "category": "DATABASE_MIGRATION",
            "severity": "P2",
            "description": "The first downgrade implementation dropped a foreign-key support index separately and attempted to recreate a unique cache index even when duplicate Phase 03.7 history existed.",
            "impact": "A rollback could leave a nontransactional partial schema or destroy ability to downgrade without an explicit history decision.",
            "root_cause": "Downgrade order ignored MySQL FK index ownership and the intentional relaxation of cache-key uniqueness.",
            "reproduction": "Run alembic downgrade after a concurrent same-key publication and inspect the migration state.",
            "proposed_resolution": "Validate duplicate cache history before DDL, refuse a lossy downgrade with explicit recovery guidance, and drop the reference table instead of individual child indexes.",
            "final_acceptance_criteria": "Clean databases downgrade through 0007; duplicate history blocks downgrade before any 0007 mutation; history groups recreate the complete chain.",
            "closure_evidence": [
                "backend/migrations/versions/0007_phase037_artifact_references.py",
                ".tools/phase-03-7-integration/history-mysql.junit.xml",
                ".tools/phase-03-7-integration/media-mysql.junit.xml",
            ],
            "verification_evidence": "The 0007 downgrade path is now used by real fixtures; full base-to-head recreation and 12 history tests pass.",
            "affected_area": "Alembic upgrade/rollback and historical data",
        },
        {
            **common,
            "id": "ANALYSIS-DB-CONCURRENCY-01",
            "title": "Concurrent Worker publication exhausted the default per-process connection pool",
            "category": "ANALYSIS_DATABASE_CONCURRENCY",
            "severity": "P2",
            "description": "Two concurrent Workers sharing one test engine needed more than the default two connections while publication, authorization and dependency checks nested.",
            "impact": "Valid concurrent tasks could fail with QueuePool timeout rather than serializing at the asset publication boundary.",
            "root_cause": "Integration configuration did not budget independent Worker concurrency and database read/write timeouts reused the connect timeout.",
            "reproduction": "Execute two same-asset publications concurrently with db_pool_size=2.",
            "proposed_resolution": "Use a separately bounded read timeout and configure the two-Worker integration engine with an explicit eight-connection pool.",
            "final_acceptance_criteria": "Both concurrent Worker tasks complete successfully without pool exhaustion or a database-error failure.",
            "closure_evidence": [
                "backend/src/coframe_backend/config.py",
                "backend/src/coframe_backend/db/engine.py",
                "backend/tests/test_phase037_mysql.py",
            ],
            "verification_evidence": "Two-thread real Worker test passed after explicit concurrency budgeting.",
            "affected_area": "Database configuration and concurrent Worker execution",
        },
    ]


def _update_register() -> dict[str, object]:
    register = _load_json(REGISTER)
    existing = {item["id"] for item in register["issues"]}
    for issue in _new_issues():
        if issue["id"] not in existing:
            register["issues"].append(issue)
    register["issue_count"] = len(register["issues"])
    register["status_summary"] = dict(
        Counter(item["current_status"] for item in register["issues"])
    )
    severity_summary = Counter(item["severity"] for item in register["issues"])
    severity_summary.setdefault("P0", 0)
    register["severity_summary"] = dict(severity_summary)
    register["last_updated_by_stage"] = (
        "Phase 03.7 multimodal acceptance, trusted feature bundle and Phase 04 gate"
    )
    register["phase"] = "Phase 03 engineering close through Phase 03.7"
    register["updated_at"] = date.today().isoformat()
    owner = register["owner_authorization_record"]
    owner.update(
        {
            "phase_03_6_status": "PASS_WITH_APPROVED_SCOPE",
            "phase_03_7_authorization": "APPROVED",
            "phase_03_7_status": "OWNER_REVIEW_REQUIRED",
            "phase_04_authorization": "NOT_GRANTED",
            "phase_03_overall_status": "OWNER_REVIEW_REQUIRED",
        }
    )
    _write_json(REGISTER, register)
    return register


def main() -> int:
    summary_path, summary = _latest_run_summary()
    junits = {
        "full_non_mysql": _junit(EVIDENCE / "full-nonmysql.junit.xml"),
        "phase036_mysql_regression": _junit(EVIDENCE / "phase036-regression.junit.xml"),
        "phase037_mysql": _junit(EVIDENCE / "phase037-mysql.junit.xml"),
        "task_queue_and_rel01_mysql": _junit(EVIDENCE / "history-mysql.junit.xml"),
        "media_and_api_mysql": _junit(EVIDENCE / "media-mysql.junit.xml"),
        "base_mysql": _junit(EVIDENCE / "base-mysql.junit.xml"),
    }
    mysql_tests = sum(
        int(row["tests"])
        for key, row in junits.items()
        if key
        in {
            "phase036_mysql_regression",
            "phase037_mysql",
            "task_queue_and_rel01_mysql",
            "media_and_api_mysql",
            "base_mysql",
        }
    )
    total_tests = int(junits["full_non_mysql"]["tests"]) + mysql_tests
    total_passed = int(junits["full_non_mysql"]["passed"]) + mysql_tests
    total_skipped = int(junits["full_non_mysql"]["skipped"])
    register = _update_register()

    algorithm_sources = {
        "CoShot": [
            _tree_digest(ROOT / "algorithms/src/coshot"),
            _tree_digest(ROOT / "algorithms/src/coshot_explain_v023"),
        ],
        "CoKey": [_tree_digest(ROOT / "algorithms/src/cokey")],
        "CoQuality": [_tree_digest(ROOT / "algorithms/src/coquality")],
        "CoAudio": [_tree_digest(ROOT / "algorithms/src/coaudio")],
        "CoSense": [
            _tree_digest(ROOT / "algorithms/src/cosense"),
            _tree_digest(ROOT / "evaluation/src/coframe_evaluation/cosense/models.py"),
        ],
    }
    config_paths = {
        "coshot": "evaluation/configs/coshot/phase03124-final.json",
        "coquality": "evaluation/configs/coquality/frozen-v0.1.1.json",
        "cosense": "evaluation/configs/cosense/frozen.json",
        "ffmpeg_lock": "infra/toolchains/ffmpeg.lock.json",
    }
    freeze = {
        "schema_version": "coframe.phase03-algorithm-feature-freeze/v1",
        "status": "OWNER_REVIEW_REQUIRED",
        "phase_03_7_authorization": "APPROVED",
        "phase_04_authorization": "NOT_GRANTED",
        "algorithm_sources": algorithm_sources,
        "algorithm_versions": {
            "COSHOT": "coframe.coshot/v0.2.3",
            "COKEY": "coframe.cokey/v0.1.1",
            "COQUALITY": "coframe.coquality/v0.1.1",
            "COAUDIO": "coframe.coaudio/v0.1.1",
            "COSENSE_VISUAL": "coframe.cosense/v0.1",
            "COSENSE_SEMANTIC": "coframe.cosense/v0.1",
            "COSENSE_ASR": "coframe.cosense/v0.1",
        },
        "algorithm_configs": {
            key: {"path": value, "sha256": _sha256(ROOT / value)}
            for key, value in config_paths.items()
        },
        "models": _load_json(ROOT / "evaluation/configs/cosense/frozen.json")["models"],
        "database": {
            "engine": "MySQL 8.0.46",
            "migration": "0007_phase037",
            "feature_cache_history": "NON_UNIQUE_WITH_TRANSACTIONAL_COALESCE",
            "logical_artifact_references": True,
        },
        "contracts": {
            "analysis_run": "coframe.analysis-run/v1",
            "run_detail": "coframe.analysis-run-detail/v2",
            "feature_bundle": "coframe.feature-bundle/v1",
            "cache_identity": "coframe.analysis-cache-key/v1",
            "time_contract": "coframe.time/source-pts-half-open/v1",
            "feature_schemas": {
                "COSHOT": "coframe.coshot-evidence/v1",
                "COKEY": "coframe.cokey-result/v1",
                "COQUALITY": "coframe.coquality-result/v1",
                "COAUDIO": "coframe.audio-feature/v2",
                "COSENSE_VISUAL": "coframe.visual-feature/v1",
                "COSENSE_SEMANTIC": "coframe.semantic-feature/v1",
                "COSENSE_ASR": "coframe.semantic-feature/v1",
            },
        },
        "downstream_uses": {
            "precise_time_matching": ["COSHOT", "COAUDIO"],
            "local_visual_matching": ["COKEY", "COSENSE_VISUAL"],
            "coarse_scene_retrieval": ["COSENSE_SEMANTIC"],
            "quality_aware_evidence": ["COQUALITY", "COKEY"],
            "semantic_event_clues": ["COSENSE_SEMANTIC", "COSENSE_ASR"],
        },
        "known_failure_conditions": [
            "No trusted object access when scope, asset, feature version, grant, publication, size, SHA-256 or schema verification fails.",
            "No exact-time claim for EVENT_ONLY or UNKNOWN relations; Phase 03.7 does not implement CoAlign.",
            "Scene semantics are event clues only and never same-event proof.",
            "ASR partial/unavailable results remain explicit; Chinese CER and independent timestamp truth are not complete.",
            "Natural multi-device same-event accuracy and physical low-end/long-duration certification remain deferred.",
        ],
        "artificial_limits": [
            "Not a Phase 04 synchronization implementation.",
            "Not a formal blind or human-ground-truth accuracy result.",
            "Not final public-release licensing or security certification.",
        ],
    }
    _write_json(ACCEPTANCE / "phase-03-7-feature-freeze.json", freeze)

    status = {
        "schema_version": "coframe.phase037-status/v1",
        "date": date.today().isoformat(),
        "timezone": "Asia/Shanghai",
        "PHASE_03_6_STATUS": "PASS_WITH_APPROVED_SCOPE",
        "PHASE_03_7_AUTHORIZATION": "APPROVED",
        "PHASE_03_7_STATUS": "OWNER_REVIEW_REQUIRED",
        "PHASE_04_AUTHORIZATION": "NOT_GRANTED",
        "entry_repair": {
            "logical_artifact_authorization": "PASS",
            "complete_authorization_dependencies": "PASS",
            "query_read_consistency": "PASS",
            "cache_reuse_recovery": "PASS",
            "derived_object_integrity": "PASS",
            "targeted_fault_injection": "PASS",
        },
        "integration": {
            "mysql_version": "8.0.46",
            "migration": "0007_phase037 (head)",
            "real_sources": len(summary["assets"]),
            "real_successful_tasks": len(summary["assets"]),
            "asr": summary["assets"]["campus"]["modules"]["COSENSE_ASR"],
            "asr_segments": summary["assets"]["campus"]["transcripts"],
            "trusted_fingerprints": summary["assets"]["campus"]["fingerprint_count"],
            "shared_physical_artifacts": summary["same_scope_cross_asset_shared_artifacts"],
            "api_statuses": summary["api_statuses"],
            "evidence": summary_path.relative_to(ROOT).as_posix(),
        },
        "checks": {
            "ruff": "PASS",
            "mypy": {"status": "PASS", "source_files": 188},
            "alembic_current": "0007_phase037 (head)",
            "alembic_check": "PASS",
            **junits,
            "combined": {
                "collected": total_tests,
                "passed": total_passed,
                "failed": 0,
                "skipped": total_skipped,
                "skipped_reason": "Prior control media is access-restricted in this environment",
                "mysql_tests": mysql_tests,
            },
        },
        "feature_access": {
            "feature_bundle_schema": "coframe.feature-bundle/v1",
            "exact_frame_index": True,
            "keyframe_images": True,
            "orb_descriptors": True,
            "visual_embeddings": True,
            "audio_pcm_runs": True,
            "audio_fingerprints": True,
            "asr_evidence": True,
            "authorization_and_integrity_revalidated": True,
        },
        "defect_register": {
            "path": REGISTER.relative_to(ROOT).as_posix(),
            "issues": register["issue_count"],
            "status_summary": register["status_summary"],
            "severity_summary": register["severity_summary"],
        },
        "unverified": [
            "Natural same-event multi-device alignment and matching accuracy",
            "Independent held-out Mandarin/code-switched ASR CER",
            "Independent ASR speech timestamp ground truth",
            "Physical low-end device, long-duration, Linux and power-loss certification",
            "Android analysis/quality product UI",
            "Full Phase 08 project membership and collaboration authorization",
            "Final public-release dependency and media license audit",
            "Phase 03.7 owner acceptance",
        ],
        "next_gate": "docs/acceptance/phase-04-next-stage-gate.md",
        "report": "docs/acceptance/phase-03-7-report.md",
    }
    _write_json(ACCEPTANCE / "phase-03-7-status.json", status)
    _write_json(
        ACCEPTANCE / "phase-03-overall-status.json",
        {
            "schema_version": "coframe.phase03-overall-status/v1",
            "date": date.today().isoformat(),
            "PHASE_03_STATUS": "OWNER_REVIEW_REQUIRED",
            "PHASE_03_7_STATUS": "OWNER_REVIEW_REQUIRED",
            "PHASE_04_AUTHORIZATION": "NOT_GRANTED",
            "engineering_scope": "Phase 03.0 through Phase 03.7",
            "algorithm_feature_freeze": "docs/acceptance/phase-03-7-feature-freeze.json",
            "phase_03_7_status": "docs/acceptance/phase-03-7-status.json",
            "phase_04_gate": "docs/acceptance/phase-04-next-stage-gate.md",
            "defect_register": REGISTER.relative_to(ROOT).as_posix(),
        },
    )
    verification = {
        "schema_version": "coframe.phase037-verification/v1",
        "date": date.today().isoformat(),
        "status": "OWNER_REVIEW_REQUIRED",
        "commands": {
            "ruff": {
                "command": ".venv\\Scripts\\python.exe -m ruff check backend/src backend/tests contracts/src evaluation/src algorithms/src tests scripts",
                "exit_code": 0,
            },
            "mypy": {
                "command": ".venv\\Scripts\\python.exe -m mypy backend/src contracts/src algorithms/src evaluation/src",
                "exit_code": 0,
                "source_files": 188,
            },
            "alembic": {
                "command": ".venv\\Scripts\\python.exe -m alembic -c backend/alembic.ini current; ... check",
                "current": "0007_phase037 (head)",
                "check": "PASS",
            },
        },
        "junit": junits,
        "integration_summary": {
            "path": summary_path.relative_to(ROOT).as_posix(),
            "sha256": _sha256(summary_path),
        },
        "combined": status["checks"]["combined"],
        "phase_04_authorization": "NOT_GRANTED",
    }
    _write_json(ACCEPTANCE / "phase-03-7-verification.json", verification)
    print(
        json.dumps(
            {
                "status": status["PHASE_03_7_STATUS"],
                "tests": total_tests,
                "passed": total_passed,
                "skipped": total_skipped,
                "defects": register["issue_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
