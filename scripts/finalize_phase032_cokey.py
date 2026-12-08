"""Finalize Phase 03.2 status, defect registry and review archive."""

# ruff: noqa: E501, RUF001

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

from phase03124_evidence_redaction import redact_bytes

from coframe_evaluation.cokey.config import load_frozen
from coframe_evaluation.shot_dataset.coshot_collection import ROOT
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file

OUT = ROOT / ".tools/phase-03-2-cokey"
RUN = OUT / "run-r3"
REGISTRY = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"
STATUS = ROOT / "docs/acceptance/phase-03-2-status.json"
REPORT = ROOT / "docs/acceptance/phase-03-2-report.md"
GATE = ROOT / "docs/acceptance/phase-03-2-next-stage-gate.md"
PUBLIC_ARCHIVE = OUT / "phase-03-2-cokey-r3.zip"
REVIEW_ARCHIVE = OUT / "phase-03-2-cokey-r3-local-review.zip"
RECEIPT = OUT / "archive-verification-r3.json"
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
    blocking: bool,
    blocking_scope: str,
    phase: str,
    resolution: str,
    criteria: str,
    deferred: bool,
    authorization: str,
) -> dict[str, Any]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": category,
        "discovered_stage": "Phase 03.2 CoKey engineering validation",
        "description": description,
        "original_evidence_paths": evidence,
        "reproduction": reproduction,
        "root_cause": root_cause,
        "impact": impact,
        "current_status": status,
        "affected_area": area,
        "blocks_phase_03_2_development": blocking,
        "blocking_scope": blocking_scope,
        "planned_phase": phase,
        "proposed_resolution": resolution,
        "final_acceptance_criteria": criteria,
        "owner_deferral_requested": deferred,
        "owner_authorization_status": authorization,
        "closure_evidence": None,
    }


def _upsert(issues: list[dict[str, Any]], row: dict[str, Any]) -> None:
    for index, issue in enumerate(issues):
        if issue["id"] == row["id"]:
            issues[index] = row
            return
    issues.append(row)


def update_registry() -> dict[str, Any]:
    registry = _load(REGISTRY)
    registry["schema_version"] = "coframe.unified-deferred-issues/v1"
    registry["phase"] = "03.1 final engineering and 03.2 CoKey"
    registry["last_updated_by_stage"] = "Phase 03.2 CoKey engineering closure"
    registry["updated_at"] = "2026-12-06"
    registry["owner_authorization_record"] = {
        "received_at": "2026-12-06",
        "source": "Owner Phase 03.2 CoKey authorization",
        "phase_03_1_status": "PASS_WITH_APPROVED_SCOPE",
        "phase_03_2_authorization": "APPROVED",
        "phase_03_3_authorization": "NOT_GRANTED",
        "human_ground_truth": "DEFERRED_TO_PHASE_13",
        "formal_blind_evaluation": "DEFERRED_TO_PHASE_13",
        "device_and_long_duration": "DEFERRED_TO_PHASE_12",
        "coshot_and_cokey_worker": "DEFERRED_TO_PHASE_03_6",
        "project_permissions": "DEFERRED_TO_PHASE_08",
    }
    issues = registry["issues"]
    _upsert(
        issues,
        _issue(
            "COKEY-HUMAN-CONTENT-01",
            "Representative content-quality and redundancy need independent human evaluation",
            "P2",
            "ALGORITHM_ACCEPTANCE_GAP",
            "The natural experiment measures coverage against CoKey's own visual descriptors. "
            "No independent human content-unit, redundancy or technical-quality labels exist.",
            [
                "docs/acceptance/phase-03-2-report.md",
                ".tools/phase-03-2-cokey/run-r3/natural-results.json",
                ".tools/phase-03-2-cokey/run-r3/visual-review",
            ],
            "Compare representative frames without an independently labeled content-unit set.",
            "The owner authorized human validation to be deferred to Phase 13.",
            "Natural user-meaningful representative quality remains unproven.",
            "DEFERRED_NOT_CLOSED",
            "CoKey natural-video quality",
            False,
            "Blocks natural keyframe accuracy claims, not the current engineering contract.",
            "Phase 13",
            "Create independent content-unit and redundancy labels, then compare CoKey and equal-budget baselines.",
            "Grouped human metrics, uncertainty intervals and failure analysis are reproducible.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
        ),
    )
    _upsert(
        issues,
        _issue(
            "COKEY-CLUSTER-TARGET-01",
            "CoKey does not exceed the strongest clustering baseline by the candidate five-point target",
            "P2",
            "ALGORITHM_TARGET_NOT_MET",
            "On the 17-source engineering sample, CoKey content coverage is 0.6442 versus 0.6407 "
            "for nearest-real-frame clustering. The candidate five-point improvement over the "
            "strongest baseline is not met.",
            [
                "docs/acceptance/phase-03-2-report.md",
                ".tools/phase-03-2-cokey/run-r3/natural-results.json",
            ],
            "Compare cokey and cluster aggregates at the same candidates and per-shot budgets.",
            "The current descriptors and time/diversity weights do not sufficiently separate CoKey "
            "from k-means center selection on this unlabeled sample.",
            "The current algorithm is an engineering candidate, not a demonstrated best method.",
            "DEFERRED_NOT_CLOSED",
            "CoKey representative coverage",
            False,
            "Blocks a superiority claim and requires Phase 13 evaluation.",
            "Phase 13",
            "Evaluate on independent content-unit labels before changing frozen weights.",
            "Replay the frozen method and strongest baseline on independent groups with a defensible "
            "coverage target and uncertainty interval.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
        ),
    )
    _upsert(
        issues,
        _issue(
            "COKEY-QUALITY-PROXY-01",
            "Provisional quality proxy cannot fully identify motion blur and complex exposure",
            "P2",
            "TEMPORARY_QUALITY_LIMITATION",
            "The CoKey proxy uses Laplacian variance, exposure fractions, texture and boundary "
            "risk. Visual review found motion-blurred and saturated fireworks frames with high "
            "provisional scores.",
            [
                "docs/acceptance/phase-03-2-report.md",
                ".tools/phase-03-2-cokey/run-r3/visual-review",
            ],
            "Inspect Hoian motion-blur and fireworks saturated-exposure keyframes against proxy scores.",
            "Formal motion, blur, exposure and occlusion quality belongs to Phase 03.3.",
            "A selected frame may be technically inferior despite a good provisional score.",
            "DEFERRED_NOT_CLOSED",
            "Keyframe technical quality",
            False,
            "Blocks treating PROVISIONAL quality as formal quality.",
            "Phase 03.3",
            "Implement formal QualityWindow and replace the proxy in a new keyframe version.",
            "Quality components are evaluated on labeled real and controlled cases and map to "
            "stable source intervals.",
            True,
            "APPROVED_DEFERRED_PHASE_03_3",
        ),
    )
    _upsert(
        issues,
        _issue(
            "PERF-COKEY-DEVICE-01",
            "CoKey has no physical low-end device or long-video soak measurement",
            "P2",
            "DEVICE_VERIFICATION_GAP",
            "The 17-source experiment records a high-end Windows host and current-process memory "
            "only. Physical low-end CPU/memory and long-duration CoKey soak are not measured.",
            [
                "docs/acceptance/phase-03-2-report.md",
                ".tools/phase-03-2-cokey/run-r3/natural-results.json",
            ],
            "No physical low-end device was available.",
            "Device qualification is scheduled to Phase 12.",
            "No minimum hardware or long-run stability claim is possible.",
            "NOT_RUN",
            "CoKey resource and device behavior",
            False,
            "Blocks product minimum-device and long-duration certification.",
            "Phase 12",
            "Run bounded real-video workloads on physical lower-end hosts and a long soak.",
            "Record wall time, CPU, working/private/commit memory, candidate peak and failures.",
            True,
            "APPROVED_DEFERRED_PHASE_12",
        ),
    )
    _upsert(
        issues,
        _issue(
            "INT-COKEY-WORKER-01",
            "CoKey is not integrated with the production TaskService or MySQL feature store",
            "P1",
            "PRODUCT_INTEGRATION_GAP",
            "Phase 03.2 delivers a pure offline algorithm and reproducible local runner only.",
            [
                "docs/acceptance/phase-03-2-report.md",
                "scripts/run_phase032_cokey.py",
            ],
            "Search the backend for a CoKey task handler or keyframe persistence table.",
            "The owner limited Phase 03.2 to offline algorithm development.",
            "Automatic product analysis and persistent keyframe publication are unavailable.",
            "DEFERRED_NOT_CLOSED",
            "Worker, MySQL feature store and retry/cancellation integration",
            False,
            "Blocks automatic product pipeline, not current algorithm acceptance.",
            "Phase 03.6",
            "Integrate through the existing task lease, cancellation, artifact and versioned feature APIs.",
            "CoKey runs through TaskService, is idempotent, cancellable and publishes immutable "
            "versioned keyframes after authorization recheck.",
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


def _gate(registry: dict[str, Any]) -> str:
    return f"""# CoFrame Phase 03.2 -> Phase 03.3 门禁

日期：2026-12-06

```text
PHASE_03_2_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_3_AUTHORIZATION=NOT_GRANTED
COKEY_ENGINEERING_GATES=PASS_WITH_RECORDED_LIMITATIONS
HUMAN_KEYFRAME_CONTENT_EVALUATION=DEFERRED_NOT_CLOSED
```

## 已满足的工程条件

- CoKey `v0.1` 自主实现并冻结源码与配置身份；
- 17 个独立公开来源、38,059 个显示帧实际运行；
- 4,965 个候选有界，单镜头峰值不超过 120；
- 537 个关键帧全部匹配源 frame index、PTS、流、时基和 duration；
- 448/451 个普通 shot 覆盖，剩余 3 个近黑区间显式 `NO_VALID_CANDIDATE`；
- 2 个 transition 和全部 10 个短区间保留标记并生成或覆盖；
- 硬预算、rank、区间和确定性检查通过；
- 中点、均匀、聚类和质量排序基线以及质量/多样性/固定预算消融已执行；
- 特定真实解码取消后无 FFmpeg 残留；
- 统一登记表已更新，延期没有标为 CLOSED。

## 未满足或延期

- 独立人工内容单元覆盖、冗余和技术质量：Phase 13；
- 相对最强聚类基线的 5 个百分点候选目标：未达到，Phase 13；
- 正式 QualityWindow/InvalidInterval：Phase 03.3；
- CoKey Worker/MySQL：Phase 03.6；
- 物理低端设备和长时稳定性：Phase 12。

当前统一登记表共 {registry["issue_count"]} 项，其中
`DEFERRED_NOT_CLOSED={registry["status_summary"].get("DEFERRED_NOT_CLOSED", 0)}`，
`OPEN={registry["status_summary"].get("OPEN", 0)}`。

## Phase 03.3 允许启动前的负责人条件

- 批准 Phase 03.2 的工程结果和已知限制；
- 单独授权 Phase 03.3；
- 接受当前关键帧为 `PROVISIONAL`，正式质量必须发布新版本；
- 不把 CoKey 自身覆盖指标或 AI 辅助目视检查写成人工准确率。

负责人批准前不得启动 Phase 03.3。
"""


def _archive_paths(include_review: bool) -> dict[str, bytes]:
    sources: list[Path] = []
    for directory in (
        ROOT / "algorithms/src/cokey",
        ROOT / "evaluation/src/coframe_evaluation/cokey",
        OUT / "run-r3/assets",
    ):
        sources.extend(path for path in directory.rglob("*") if path.is_file())
    sources.extend(
        [
            ROOT / "evaluation/configs/cokey/frozen.json",
            ROOT / "scripts/run_phase032_cokey.py",
            ROOT / "scripts/verify_phase032_cokey.py",
            ROOT / "tests/test_cokey.py",
            ROOT / "tests/test_cokey_integration.py",
            ROOT / "AGENTS.md",
            ROOT / "algorithms/README.md",
            ROOT / "evaluation/README.md",
            ROOT / "docs/03-requirements.md",
            ROOT / "docs/11-development-roadmap.md",
            ROOT / "docs/14-requirements-traceability.md",
            ROOT / "docs/algorithms/phase-03/overview.md",
            ROOT / "docs/algorithms/phase-03/implementation-roadmap.md",
            ROOT / "docs/algorithms/phase-03/cokey-algorithm-design.md",
            REPORT,
            STATUS,
            GATE,
            REGISTRY,
            OUT / "cokey-final.junit.xml",
            RUN / "natural-results.json",
            RUN / "synthetic-results.json",
            RUN / "experiment-summary.json",
            RUN / "verification.json",
            RUN / "media-manifest.jsonl",
        ]
    )
    entries = {
        path.relative_to(ROOT).as_posix(): redact_bytes(
            path.relative_to(ROOT).as_posix(),
            path.read_bytes(),
            root=ROOT,
            home=Path.home(),
        )
        for path in sorted(set(sources))
        if path.is_file()
        and path.suffix.lower()
        in {
            ".json",
            ".jsonl",
            ".md",
            ".py",
            ".xml",
            ".yaml",
            ".toml",
        }
    }
    if include_review:
        for path in sorted((RUN / "visual-review").glob("*.jpg")):
            entries[f"local-review/{path.name}"] = path.read_bytes()
    else:
        entries["EXCLUDED_RAW_MEDIA_AND_CONTACT_SHEETS.txt"] = (
            b"Raw media and contact sheets are excluded from the public archive.\n"
        )
    entries["README.md"] = (
        b"# CoFrame Phase 03.2 CoKey review\n\n"
        b"Status: OWNER_REVIEW_REQUIRED. Phase 03.3 is not authorized.\n"
        b"Keyframes are PROVISIONAL and retain exact source PTS identity.\n"
    )
    return entries


def _scan(entries: dict[str, bytes], *, media_allowed: bool) -> None:
    patterns = (
        re.compile(rb"(?i)wangiii"),
        re.compile(rb"(?i)[A-Z]:[\\/]+Users[\\/]+"),
        re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(rb"(?i)(?:OPENAI_API_KEY|ANTHROPIC_API_KEY)\s*[=:]"),
    )
    findings = []
    for name, data in entries.items():
        normalized = data.replace(b"\\\\", b"\\")
        if any(pattern.search(data) or pattern.search(normalized) for pattern in patterns):
            findings.append(name)
        if not media_allowed and data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            findings.append(name)
    if findings:
        raise ValueError(f"Sensitive content scan failed: {sorted(set(findings))}")


def _zip(
    path: Path, manifest_name: str, entries: dict[str, bytes], media_allowed: bool
) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(path)
    _scan(entries, media_allowed=media_allowed)
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(entries.items())
    ).encode()
    payload = {**entries, manifest_name: manifest}
    temporary = path.with_suffix(".zip.part")
    with ZipFile(temporary, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(payload.items()):
            archive.writestr(name, data)
    with ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"CRC failure in {path.name}")
        rows = archive.read(manifest_name).decode().splitlines()
        expected = {name: digest for digest, name in (row.split("  ", 1) for row in rows)}
        if set(expected) != set(payload) - {manifest_name}:
            raise ValueError(f"Manifest mismatch in {path.name}")
        for name, digest in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f"Member hash mismatch: {name}")
    temporary.replace(path)
    return {
        "name": path.name,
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
        raise FileExistsError("Phase 03.2 R3 archives already exist")
    frozen, config = load_frozen()
    natural = _load(RUN / "natural-results.json")
    verification = _load(RUN / "verification.json")
    status = _load(STATUS)
    if (
        natural["algorithm_source_sha256"] != frozen["source_sha256"]
        or natural["config_sha256"] != config.sha256
        or verification["status"] != "PASS"
    ):
        raise ValueError("Final run or verification does not match frozen CoKey")
    registry = update_registry()
    GATE.write_text(_gate(registry), encoding="utf-8")
    status["defect_registry"] = {
        "path": REGISTRY.relative_to(ROOT).as_posix(),
        "issue_count": registry["issue_count"],
        "status_summary": registry["status_summary"],
    }
    status["evidence_hashes"] = {
        "natural_results": sha256_file(RUN / "natural-results.json"),
        "synthetic_results": sha256_file(RUN / "synthetic-results.json"),
        "verification": sha256_file(RUN / "verification.json"),
        "media_manifest": sha256_file(RUN / "media-manifest.jsonl"),
        "junit": sha256_file(OUT / "cokey-final.junit.xml"),
    }
    status["archives"] = {
        "public": PUBLIC_ARCHIVE.relative_to(ROOT).as_posix(),
        "local_review": REVIEW_ARCHIVE.relative_to(ROOT).as_posix(),
        "public_excludes_raw_media_and_images": True,
        "local_review_excludes_raw_video": True,
    }
    write_json(STATUS, status)
    public = _zip(
        PUBLIC_ARCHIVE,
        PUBLIC_MANIFEST,
        _archive_paths(False),
        media_allowed=False,
    )
    review = _zip(
        REVIEW_ARCHIVE,
        REVIEW_MANIFEST,
        _archive_paths(True),
        media_allowed=True,
    )
    protected = {
        "r5": ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r5.zip",
        "r6": ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r6.zip",
        "r7_r2": ROOT
        / ".tools/phase-03-1-final-engineering/phase-03-1-final-engineering-r7-r2.zip",
    }
    receipt = {
        "schema_version": "coframe.phase032-archive-verification/v1",
        "verified_at_utc": datetime.now(UTC).isoformat(),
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
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
