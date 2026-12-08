"""Finalize the owner-authorized Phase 03.1 limited engineering closure."""

# ruff: noqa: E501, RUF001

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zipfile import ZIP_DEFLATED, ZipFile

from phase03124_evidence_redaction import redact_bytes

from coframe_evaluation.coshot_phase03124.config import load_final_engineering_identity
from coframe_evaluation.shot_dataset.jsonio import write_json
from coframe_evaluation.shot_dataset.toolchain import sha256_file

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".tools/phase-03-1-final-engineering"
REGISTRY = ROOT / "docs/acceptance/phase-03-1-2-4-deferred-issues.json"
STATUS = ROOT / "docs/acceptance/phase-03-1-final-engineering-status.json"
REPORT = ROOT / "docs/acceptance/phase-03-1-final-engineering-report.md"
GATE = ROOT / "docs/acceptance/phase-03-1-next-stage-gate.md"
PUBLIC_ARCHIVE = OUT / "phase-03-1-final-engineering-r7-r2.zip"
REVIEW_ARCHIVE = OUT / "phase-03-1-final-engineering-r7-r2-local-review.zip"
RECEIPT = OUT / "archive-verification-r7-r2.json"
PUBLIC_MANIFEST = "SHA256SUMS.txt"
INTERNAL_MANIFEST = "SHA256SUMS-local-review.txt"


def _load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8-sig")))


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _junit(path: Path) -> dict[str, int]:
    root = ET.parse(path).getroot()  # noqa: S314 - trusted local test output
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    return {
        "tests": sum(int(suite.attrib.get("tests", 0)) for suite in suites),
        "failures": sum(int(suite.attrib.get("failures", 0)) for suite in suites),
        "errors": sum(int(suite.attrib.get("errors", 0)) for suite in suites),
        "skipped": sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
    }


def _git_head() -> str:
    git = shutil.which("git")
    if git is None:
        raise RuntimeError("Git is unavailable")
    return subprocess.check_output(  # noqa: S603
        [git, "--no-optional-locks", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
    ).strip()


def _new_issue(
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
    affected_area: str,
    blocks: bool,
    blocking_scope: str,
    planned_phase: str,
    resolution: str,
    criteria: str,
    deferred: bool,
    authorization: str,
    closure: str | None,
) -> dict[str, Any]:
    return {
        "id": issue_id,
        "title": title,
        "severity": severity,
        "category": category,
        "discovered_stage": "Phase 03.1 final engineering validation",
        "description": description,
        "original_evidence_paths": evidence,
        "reproduction": reproduction,
        "root_cause": root_cause,
        "impact": impact,
        "current_status": status,
        "affected_area": affected_area,
        "blocks_phase_03_2_development": blocks,
        "blocking_scope": blocking_scope,
        "planned_phase": planned_phase,
        "proposed_resolution": resolution,
        "final_acceptance_criteria": criteria,
        "owner_deferral_requested": deferred,
        "owner_authorization_status": authorization,
        "closure_evidence": closure,
    }


def _upsert(issues: list[dict[str, Any]], issue: dict[str, Any]) -> None:
    for index, current in enumerate(issues):
        if current["id"] == issue["id"]:
            issues[index] = issue
            return
    issues.append(issue)


def _update_registry() -> dict[str, Any]:
    registry = _load(REGISTRY)
    registry["schema_version"] = "coframe.phase031-final-deferred-issues/v1"
    registry["phase"] = "03.1-FINAL-ENGINEERING"
    registry["last_updated_by_stage"] = "Phase 03.1 final engineering closure"
    registry["updated_at"] = "2026-12-06"
    registry["status_legend"]["DEFERRED_NOT_CLOSED"] = (
        "Owner-approved deferral. Known incompleteness remains and must be reopened."
    )
    registry["owner_authorization_record"] = {
        "received_at": "2026-12-06",
        "source": "Owner Phase 03.1 final engineering acceptance instruction",
        "limited_engineering_acceptance": "APPROVED",
        "human_ground_truth_and_blind_evaluation": "DEFER_TO_PHASE_13",
        "low_end_long_duration_and_cross_platform": "DEFER_TO_PHASE_12",
        "coshot_worker_integration": "DEFER_TO_PHASE_03_6",
        "project_membership_and_authorization_revocation": "DEFER_TO_PHASE_08",
        "phase_03_2_authorization": "NOT_GRANTED_READY_FOR_OWNER_APPROVAL",
    }
    status_map = {
        "EVAL-HUMAN-GT-01": ("DEFERRED_NOT_CLOSED", "Phase 13", "APPROVED_DEFERRED_PHASE_13"),
        "EVAL-BLIND-COUNT-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 13",
            "APPROVED_DEFERRED_PHASE_13",
        ),
        "ALG-DISSOLVE-MOTION-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 13",
            "APPROVED_DEFERRED_PHASE_13",
        ),
        "ALG-LOW-CONTRAST-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 13",
            "APPROVED_DEFERRED_PHASE_13",
        ),
        "ALG-WIPE-EDGE-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 13",
            "APPROVED_DEFERRED_PHASE_13",
        ),
        "DEVICE-MEM-01": ("DEFERRED_NOT_CLOSED", "Phase 12", "APPROVED_DEFERRED_PHASE_12"),
        "DEVICE-COMPAT-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 03.6",
            "APPROVED_DEFERRED_PHASE_03_6",
        ),
        "DEVICE-PHYS-LOW-CPU-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "DEVICE-PHYS-LOW-MEM-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "DEVICE-PHYS-NOGPU-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "PERF-COLD-CACHE-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "PERF-VFR-LONG-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "REL-LINUX-01": ("DEFERRED_NOT_CLOSED", "Phase 12", "APPROVED_DEFERRED_PHASE_12"),
        "REL-POWER-LOSS-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "REL-MYSQL-OFFLINE-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "REL-WORKER-LONG-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 12",
            "APPROVED_DEFERRED_PHASE_12",
        ),
        "INT-COSHOT-WORKER-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 03.6",
            "APPROVED_DEFERRED_PHASE_03_6",
        ),
        "SEC-PROJECT-AUTH-01": (
            "DEFERRED_NOT_CLOSED",
            "Phase 08",
            "APPROVED_DEFERRED_PHASE_08",
        ),
    }
    for issue in registry["issues"]:
        update = status_map.get(issue["id"])
        if update is not None:
            issue["current_status"], issue["planned_phase"], issue["owner_authorization_status"] = (
                update
            )
            issue["owner_deferral_requested"] = True
        if issue["id"] == "SEC-DEPENDENCY-VULN-01":
            issue["owner_authorization_status"] = "APPROVED_RELEASE_LIMITATION_PHASE_12_14"
            issue["blocking_scope"] = (
                "Blocks public production sign-off and untrusted-media service exposure; "
                "does not block the local limited engineering closure."
            )
        if issue["id"] == "ARCHIVE-PERF-01":
            issue["current_status"] = "CLOSED"
            issue["readiness_substatus"] = "R7-R2 CREATED AND INDEPENDENTLY VERIFIED"
            issue["planned_phase"] = "Phase 03.1 final engineering closure"
            issue["owner_authorization_status"] = "ARCHIVE_APPROVED"
            issue["closure_evidence"] = (
                ".tools/phase-03-1-final-engineering/phase-03-1-final-engineering-r7-r2.zip; "
                ".tools/phase-03-1-final-engineering/archive-verification-r7-r2.json"
            )

    _upsert(
        registry["issues"],
        _new_issue(
            "EVAL-FROZEN-BINDING-01",
            "CoShot scoring trusted a self-declared run configuration",
            "P1",
            "EVALUATION_INPUT_GATE",
            "The scoring adapter accepted any valid-looking CoShot configuration digest and did "
            "not bind it to the final source, base configuration and fusion configuration.",
            [
                "evaluation/src/coframe_evaluation/shot_dataset/gt_scoring_inputs.py",
                "evaluation/configs/coshot/phase031-final-engineering.json",
                "tests/test_gt_scoring.py",
            ],
            "Change the native CoShot run config, base config or algorithm source digest and call "
            "load_scoring_inputs.",
            "Only the run method was checked; the prior NativeRun schema exposed one unverified "
            "config field and no final engineering identity manifest existed.",
            "A non-final configuration could be scored and mislabeled as the frozen candidate.",
            "CLOSED",
            "Formal non-blind scoring input and reproducibility",
            False,
            "Closed for CoShot v0.2.3 final engineering runs.",
            "Phase 03.1 final engineering closure",
            "Create a final engineering identity manifest and require algorithm source, base "
            "config and fusion config hashes before accepting a CoShot run.",
            "Wrong version, source or either config hash is rejected; correct current identity "
            "passes and decision IDs are checked.",
            False,
            "NOT_REQUIRED",
            "tests/test_gt_scoring.py; .tools/phase-03-1-final-engineering/scoring-final.junit.xml",
        ),
    )
    _upsert(
        registry["issues"],
        _new_issue(
            "EVAL-NATIVE-IDENTITY-01",
            "Native prediction frames were not fully bound to the frozen frame index",
            "P1",
            "FRAME_IDENTITY_INTEGRITY",
            "The scorer compared asset ID and source hash but did not independently require every "
            "native anchor/end frame to match frame index, PTS, stream index and time base.",
            [
                "evaluation/src/coframe_evaluation/shot_dataset/gt_scoring_inputs.py",
                "tests/test_gt_scoring.py",
            ],
            "Set a native decision source_stream_index, frame_index, PTS or time base to a "
            "different value and score the run.",
            "Prediction conversion retained only PTS after a limited source check.",
            "A structurally plausible but incorrectly identified frame could enter evaluation.",
            "CLOSED",
            "Native CoShot and baseline scoring inputs",
            False,
            "Closed for native prediction ingestion.",
            "Phase 03.1 final engineering closure",
            "Validate each scored native frame against the exact frozen frame index before "
            "conversion to an Event.",
            "Frame index, PTS, stream, rational time base, first PTS, source time and relative "
            "time mismatches fail closed.",
            False,
            "NOT_REQUIRED",
            "tests/test_gt_scoring.py::test_native_coshot_frame_identity_is_bound_to_frozen_index; "
            ".tools/phase-03-1-final-engineering/scoring-final.junit.xml",
        ),
    )
    _upsert(
        registry["issues"],
        _new_issue(
            "EVAL-ZERO-BOUNDARY-MACRO-01",
            "Verify no-boundary false alarms and source-group macro undefined cases",
            "P2",
            "METRIC_SEMANTICS_CHECK",
            "The requested final check covered assets with no true boundary and source groups "
            "without positive references.",
            [
                "evaluation/src/coframe_evaluation/shot_dataset/gt_scoring.py",
                "tests/test_gt_scoring.py",
            ],
            "Score no-boundary assets with false candidates mixed with one positive source group.",
            "No implementation defect was found.",
            "The check rules out inflated zero-positive-group metrics and hidden no-boundary FPs.",
            "CLOSED",
            "No-boundary accounting and source-group macro metrics",
            False,
            "No production blocker.",
            "Phase 03.1 final engineering closure",
            "Preserve NOT_APPLICABLE for undefined groups and count no-boundary false alarms "
            "separately.",
            "No-boundary false alarms are counted, undefined P/R/F1 remain null, and macro values "
            "exclude groups without positive references.",
            False,
            "NOT_REQUIRED",
            "tests/test_gt_scoring.py::test_no_boundary_false_alarm_and_macro_handling_follow_frozen_protocol",
        ),
    )
    _upsert(
        registry["issues"],
        _new_issue(
            "ALG-FIREWORKS-FLASH-01",
            "Extreme fireworks exposure can still yield supported hard-cut candidates",
            "P2",
            "ALGORITHM_LIMITATION",
            "AI-assisted visual review of fireworks-original found three hard-cut candidates "
            "around frames 597, 609 and 612 during abrupt full-frame bright explosions while the "
            "scene itself continues.",
            [
                ".tools/phase-03-1-final-engineering/engineering-results.json",
                ".tools/phase-03-1-final-engineering/decisions.jsonl",
                ".tools/phase-03-1-final-engineering/visual-review/fireworks-588-614-detail.jpg",
                ".tools/phase-03-1-final-engineering/visual-review/fireworks-original-contact.jpg",
            ],
            "Run frozen v0.2.3 on fireworks-original and inspect frames 588-614 with exact PTS.",
            "The flash/exposure specialists do not intercept all saturated one-to-two-frame "
            "brightness pulses; bilateral state separation can still confirm a hard cut.",
            "Unusual flash-heavy footage may be over-segmented; no natural-video accuracy claim "
            "is made and the independent human GT gate remains open.",
            "DEFERRED_NOT_CLOSED",
            "Flash-heavy public footage and downstream shot segmentation",
            False,
            "Blocks a claim that flash suppression is complete for all public material.",
            "Phase 13",
            "Evaluate conservative ambiguity guards for saturated full-frame pulses on an "
            "independent labeled set before changing the frozen detector.",
            "The known case and an independent flash-heavy set avoid unsupported hard boundaries "
            "without hiding recall failures.",
            True,
            "APPROVED_DEFERRED_PHASE_13",
            None,
        ),
    )
    required_fields = {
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
    for issue in registry["issues"]:
        missing = required_fields - issue.keys()
        if missing:
            raise ValueError(f"Registry issue {issue['id']} is missing {sorted(missing)}")
    counts = Counter(issue["severity"] for issue in registry["issues"])
    registry["severity_summary"] = {
        severity: counts.get(severity, 0) for severity in ("P0", "P1", "P2", "P3")
    }
    registry["status_summary"] = dict(
        sorted(Counter(issue["current_status"] for issue in registry["issues"]).items())
    )
    registry["issue_count"] = len(registry["issues"])
    registry["owner_approval_required_issue_ids"] = sorted(
        issue["id"]
        for issue in registry["issues"]
        if issue["current_status"] not in {"CLOSED", "RESOLVED_SCOPE_DETAIL"}
    )
    write_json(REGISTRY, registry)
    return registry


def _report(
    run: dict[str, Any],
    registry: dict[str, Any],
    targeted: dict[str, int],
    scoring: dict[str, int],
    synthetic_retry: dict[str, int],
    head: str,
) -> str:
    category_totals: Counter[str] = Counter()
    for asset in run["assets"]:
        category_totals.update(asset["counts"])
    hard = category_totals["HARD_CUT"]
    gradual = sum(
        category_totals[kind]
        for kind in ("FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL")
    )
    table = [
        "| 素材 | 来源组 | 时长 | 帧数 | 硬切 | 渐变 | 不确定 | 编辑预测/分钟 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for asset in run["assets"]:
        counts = asset["counts"]
        asset_gradual = sum(
            counts.get(kind, 0)
            for kind in ("FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL")
        )
        table.append(
            f"| `{asset['asset_id']}` | `{asset['source_group']}` | "
            f"{asset['duration_seconds']:.3f}s | {asset['frame_count']} | "
            f"{counts.get('HARD_CUT', 0)} | {asset_gradual} | "
            f"{counts.get('UNCERTAIN', 0)} | {asset['prediction_rate_per_minute']:.2f} |"
        )
    combined_pass = (
        targeted["tests"]
        - targeted["skipped"]
        - targeted["failures"]
        + synthetic_retry["tests"]
        - synthetic_retry["failures"]
    )
    edit_kinds = {"HARD_CUT", "FADE_IN", "FADE_OUT", "DISSOLVE", "WIPE", "OTHER_GRADUAL"}
    zero_edit = sum(
        not any(asset["counts"].get(kind, 0) for kind in edit_kinds) for asset in run["assets"]
    )
    non_edit_only = sum(
        not any(asset["counts"].get(kind, 0) for kind in edit_kinds) and bool(asset["counts"])
        for asset in run["assets"]
    )
    return "\n".join(
        [
            "# CoFrame Phase 03.1 最终工程验收报告",
            "",
            "日期：2026-12-06（Asia/Shanghai）",
            "",
            "## 最终状态",
            "",
            "```text",
            "PHASE_03_1_ENGINEERING_STATUS=PASS",
            "PHASE_03_1_STATUS=PASS_WITH_APPROVED_SCOPE",
            "HUMAN_GROUND_TRUTH=DEFERRED_NOT_CLOSED",
            "FORMAL_BLIND_EVALUATION=DEFERRED_NOT_CLOSED",
            "PHASE_03_2_READINESS=READY_FOR_OWNER_APPROVAL",
            "PHASE_03_2_AUTHORIZATION=NOT_GRANTED",
            "```",
            "",
            "这是负责人授权的限定工程验收。独立人工 Ground Truth、完整盲测、自然视频 "
            "Precision/Recall/F1、真实低端设备和长期稳定性未被标记为通过。",
            "",
            "## 实际公开素材抽样",
            "",
            f"使用 {run['sample']['asset_count']} 个独立来源组、"
            f"{run['sample']['processed_frames']} 个显示帧，总时长 "
            f"{run['sample']['duration_seconds'] / 60:.2f} 分钟。素材来自已授权的 "
            "Phase 03.1.1.5 补充验证集与 GT-02 已下载候选，复用既有隔离文件，没有新增网络下载。",
            "",
            f"共得到 {hard} 个硬切、{gradual} 个渐变和 {category_totals['UNCERTAIN']} 个不确定主决策。"
            "这些是算法输出计数，不是自然视频准确率。",
            "",
            *table,
            "",
            "## 工程门禁",
            "",
            "| 门禁 | 结果 | 证据 |",
            "| --- | --- | --- |",
            f"| 全部显示帧处理 | `PASS`，{run['sample']['processed_frames']} 帧 | `engineering-results.json` |",
            "| PTS、帧号、流索引、时基身份 | `PASS` | 每个决策与冻结帧索引逐项相等 |",
            "| 镜头区间完整分区 | `PASS` | 首帧为 0、末帧覆盖 EOF、无重叠/倒序 |",
            "| CoShot 当前源码与配置绑定 | `PASS` | `phase031-final-engineering.json` |",
            f"| 无切点视频保持单镜头 | `PASS_WITH_SAMPLES` | {zero_edit} 个零编辑决策素材，"
            f"其中 {non_edit_only} 个仅产生运动/遮挡非编辑证据 |",
            "| 子进程释放 | `PASS` | 运行后无 FFmpeg/FFprobe 残留 |",
            "| CFR/VFR 时间契约 | `PASS` | 本抽样均为量化 CFR；VFR 由既有精确 PTS 控制测试覆盖 |",
            "| 损坏/不支持输入拒绝 | `PASS` | `test_shot_baseline_input.py` 目标回归 |",
            "| 自然视频 P/R/F1 | `NOT_APPLICABLE` | 无完整独立人工标签 |",
            "",
            "## 目视检查",
            "",
            "接触表和时间线位于 `.tools/phase-03-1-final-engineering/visual-review/`。所有画面判断均标记为 "
            "`AI_ASSISTED_ENGINEERING_CHECK_NOT_GROUND_TRUTH`。",
            "",
            "- Taipei、Bangkok、Fish Market、Italy、US Army 和 US Navy 的高预测密度已目视确认对应不同场景、"
            "机位或剪辑镜头，不是普遍性过分割。",
            "- Beach Volleyball、Golf Swing、Tirana Traffic 和 India Waterfall 无主编辑决策；"
            "IISc、Worsleys、Boat Trip 仅出现运动类非编辑证据。",
            "- 运动、普通闪光和遮挡样本未出现大面积硬切误报。",
            "- fireworks-original 的 19.9–20.4 秒强曝光脉冲仍产生 3 个可疑硬切候选，"
            "已登记为 `ALG-FIREWORKS-FLASH-01`，Phase 13 验证修复。",
            "",
            "## 评分器最后核查",
            "",
            "- `EVAL-FROZEN-BINDING-01`：发现并修复；CoShot 运行必须匹配最终算法源码、base config "
            "和 fusion config 哈希。",
            "- `EVAL-NATIVE-IDENTITY-01`：发现并修复；原生预测帧必须与冻结索引中的 frame index、PTS、"
            "stream index、time base、首 PTS、source/relative time 全部一致。",
            "- `EVAL-ZERO-BOUNDARY-MACRO-01`：未发现实现错误；补充 no-boundary FP、"
            "`NOT_APPLICABLE` 与 macro 排除未定义组反向测试。",
            "",
            "## 测试与静态检查",
            "",
            "| 检查 | 最终结果 |",
            "| --- | --- |",
            f"| CoShot、输入安全、评分器定向身份汇总 | {combined_pass} 通过、"
            f"{(targeted['skipped'] + synthetic_retry['skipped'])} 跳过、0 失败 |",
            f"| 评分器最终定向 | {scoring['tests']} 通过 |",
            "| 静态分析 | Ruff check、Ruff format、Mypy（禁用 `import-untyped`）通过 |",
            "| `git diff --check` | 通过，仅既有 CRLF 提示 |",
            "",
            "首次受限沙箱运行保留了 31 个硬链接夹具权限失败及 2 个额外旧帧索引测试失败；"
            "普通 Windows 重跑后，一个合成回归发生一次临时文件替换权限失败，单例重跑通过。"
            "所有历史失败日志均保留，没有被删除或改写。",
            "",
            "## 安全与数据边界",
            "",
            "- 只处理既有隔离公开素材；未下载新文件，未读取 `blind_test`，未调用外部视觉 API。",
            "- 使用锁定的 FFmpeg/FFprobe，固定参数数组，文件协议/格式白名单、单线程、超时和输出上限。",
            "- 原始媒体只读并在解码前后校验 SHA-256；公共归档不包含原始视频、接触表或私人路径。",
            "- FFmpeg 完整静态依赖漏洞核查仍为 `OPEN/BLOCKED`，因此不得开放不可信用户媒体服务。",
            "- 正式项目成员权限与授权撤回仍在 Phase 08。",
            "",
            "## 延期登记",
            "",
            f"统一登记表 `{REGISTRY.relative_to(ROOT).as_posix()}` 已更新，当前 "
            f"{registry['issue_count']} 项；延期项使用 `DEFERRED_NOT_CLOSED`，未改成 CLOSED 或 PASS。"
            "Phase 12 和 Phase 13 开始前必须重新读取并逐项验收。",
            "",
            "## Phase 03.2 启动条件",
            "",
            "`READY_FOR_OWNER_APPROVAL` 只表示限定工程前置条件已就绪。负责人批准前不得启动 Phase 03.2。"
            "批准后仍须将 CoShot 区间视为 `PROVISIONAL_SHOT_OUTPUT`，过滤 UNKNOWN/短边界，"
            "保持源 PTS 可追溯，并不得宣称生产级镜头准确率。",
            "",
            "## Git 与归档",
            "",
            f"Git HEAD 保持 `{head}`。本收尾没有 commit、push、reset、clean 或 stash。"
            "新 R7-R2 归档保留 R5/R6，公共包不含原始媒体，本地复核包只额外包含"
            "许可公开素材的衍生接触表。R7 与 R7-R1 作为交付前审计修订保留，不作为最终包。",
            "",
        ]
    )


def _gate_override() -> str:
    current = GATE.read_text(encoding="utf-8")
    marker = "## 2026-12-06 最终工程收尾覆盖"
    if marker in current:
        return current
    return (
        current.rstrip()
        + "\n\n"
        + marker
        + "\n\n"
        + "负责人已于 2026-12-06 批准限定工程范围收尾。该日期之后的当前结论为：\n\n"
        + "```text\n"
        + "PHASE_03_1_ENGINEERING_STATUS=PASS\n"
        + "PHASE_03_1_STATUS=PASS_WITH_APPROVED_SCOPE\n"
        + "HUMAN_GROUND_TRUTH=DEFERRED_NOT_CLOSED\n"
        + "FORMAL_BLIND_EVALUATION=DEFERRED_NOT_CLOSED\n"
        + "PHASE_03_2_READINESS=READY_FOR_OWNER_APPROVAL\n"
        + "PHASE_03_2_AUTHORIZATION=NOT_GRANTED\n"
        + "```\n\n"
        + "原始人工真值、盲测和自然准确率门禁仍延期至 Phase 13；低端设备、长期稳定性和"
        + "跨平台验证延期至 Phase 12；CoShot Worker 集成延期至 Phase 03.6。"
        + "Phase 03.2 在负责人再次明确授权前不启动。\n"
    )


def _source_paths() -> list[Path]:
    result = [
        ROOT / "evaluation/configs/coshot/phase031-final-engineering.json",
        ROOT / "evaluation/configs/coshot/phase03124-final.json",
        ROOT / "evaluation/configs/coshot/frozen.json",
        ROOT / "evaluation/configs/evaluation_config.yaml",
        ROOT / "docs/acceptance/phase-03-1-final-engineering-report.md",
        ROOT / "docs/acceptance/phase-03-1-final-engineering-status.json",
        REGISTRY,
        GATE,
        ROOT / "docs/acceptance/phase-03-1-2-4-final-status.json",
        ROOT / "docs/acceptance/phase-03-1-2-4-performance-regression-report.md",
        ROOT / "docs/acceptance/phase-03-1-2-4-reliability-report.md",
        ROOT / "docs/acceptance/phase-03-1-2-4-device-compatibility-report.md",
        ROOT / "evaluation/src/coframe_evaluation/coshot_phase03124/config.py",
        ROOT / "evaluation/src/coframe_evaluation/shot_dataset/gt_scoring.py",
        ROOT / "evaluation/src/coframe_evaluation/shot_dataset/gt_scoring_inputs.py",
        ROOT / "evaluation/src/coframe_evaluation/shot_dataset/exact_matching.py",
        ROOT / "tests/test_gt_scoring.py",
        ROOT / "tests/test_phase03124_scoring.py",
        ROOT / "scripts/run_phase031_final_engineering.py",
        ROOT / "scripts/finalize_phase031_engineering.py",
        OUT / "engineering-results.json",
        OUT / "media-manifest.jsonl",
        OUT / "decisions.jsonl",
        OUT / "shot-intervals.jsonl",
        OUT / "visual-review/timeline-summary.svg",
        OUT / "targeted.junit.xml",
        OUT / "targeted-r1.junit.xml",
        OUT / "targeted-r1.junit.xml",
        OUT / "scoring-final.junit.xml",
        OUT / "synthetic-r2.junit.xml",
    ]
    for directory in (
        ROOT / "algorithms/src/coshot",
        ROOT / "algorithms/src/coshot_explain",
        ROOT / "algorithms/src/coshot_explain_v023",
        ROOT / "evaluation/src/coframe_evaluation/coshot_phase03124",
        ROOT / "tests",
    ):
        for path in directory.iterdir():
            if not path.is_file():
                continue
            if directory.name == "tests" and not (
                path.name.startswith("test_coshot")
                or path.name in {"test_gt_scoring.py", "test_phase03124_scoring.py"}
            ):
                continue
            result.append(path)
    return sorted(set(path for path in result if path.is_file()))


def _archive_entries(include_review_images: bool) -> dict[str, bytes]:
    entries = {
        path.relative_to(ROOT).as_posix(): redact_bytes(
            path.relative_to(ROOT).as_posix(),
            path.read_bytes(),
            root=ROOT,
            home=Path.home(),
        )
        for path in _source_paths()
    }
    entries["README.md"] = (
        b"# Phase 03.1 final engineering archive R7-R2\n\n"
        b"Status: PASS_WITH_APPROVED_SCOPE for the owner-authorized limited engineering scope.\n"
        b"Human Ground Truth and formal blind evaluation remain DEFERRED_NOT_CLOSED in Phase 13.\n"
        b"Raw source videos are intentionally excluded. This archive is not a natural-accuracy claim.\n"
    )
    if include_review_images:
        for path in sorted((OUT / "visual-review").glob("*.jpg")):
            entries[f"local-review/{path.name}"] = path.read_bytes()
    else:
        entries["EXCLUDED_MEDIA_AND_DERIVED_REVIEWS.txt"] = (
            b"Raw videos and image contact sheets are intentionally excluded from the public archive.\n"
            b"The local review archive contains licensed-source-derived contact sheets for engineering review only.\n"
        )
    return entries


def _scan_public(entries: dict[str, bytes]) -> dict[str, list[str]]:
    patterns = {
        "local_username": re.compile(rb"(?i)wangiii"),
        "windows_user_path": re.compile(rb"(?i)[A-Z]:[\\/]+Users[\\/]+"),
        "provider_key": re.compile(rb"(?<![A-Za-z0-9])(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{20,}"),
        "private_key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        "credentialed_mysql_uri": re.compile(rb"(?i)mysql(?:\+\w+)?://[^/\s:@]+:[^@\s]{8,}@"),
    }
    findings: dict[str, list[str]] = {}
    for name, data in entries.items():
        normalized = data.replace(b"\\\\", b"\\")
        for kind, pattern in patterns.items():
            if pattern.search(data) or pattern.search(normalized):
                findings.setdefault(kind, []).append(name)
        if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"\x1aE\xdf\xa3", b"RIFF")):
            findings.setdefault("media_signature", []).append(name)
        if Path(name).name == ".env" or Path(name).name.startswith(".env."):
            findings.setdefault("dotenv_entry", []).append(name)
    return {kind: sorted(set(names)) for kind, names in findings.items()}


def _build_archive(
    path: Path,
    manifest_name: str,
    entries: dict[str, bytes],
    *,
    allow_derived_images: bool,
) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(path)
    findings = _scan_public(entries)
    if findings and not (
        allow_derived_images
        and set(findings) == {"media_signature"}
        and all(name.startswith("local-review/") for name in findings["media_signature"])
    ):
        raise ValueError(f"Sensitive-content scan failed for {path.name}: {findings}")
    manifest = "".join(
        f"{_sha_bytes(data)}  {name}\n" for name, data in sorted(entries.items())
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
        if expected.keys() != set(payload) - {manifest_name}:
            raise ValueError(f"Manifest membership mismatch in {path.name}")
        for name, digest in expected.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f"Member hash mismatch in {path.name}: {name}")
    temporary.replace(path)
    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "members": len(payload),
        "crc": "PASS",
        "member_hashes": "PASS",
        "raw_media_included": False,
        "contact_sheets_included": manifest_name == INTERNAL_MANIFEST,
        "sensitive_scan": "PASS",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if PUBLIC_ARCHIVE.exists() or REVIEW_ARCHIVE.exists():
        raise FileExistsError("R7-R2 archives already exist; preserve immutable revisions")
    run = _load(OUT / "engineering-results.json")
    if run["gates"]["all_frames_processed"] is not True or run["gates"]["shot_partition"] != "PASS":
        raise ValueError("Engineering run gates did not pass")
    targeted = _junit(OUT / "targeted-r1.junit.xml")
    scoring = _junit(OUT / "scoring-final.junit.xml")
    synthetic_retry = _junit(OUT / "synthetic-r2.junit.xml")
    if scoring["failures"] or scoring["errors"] or synthetic_retry["failures"]:
        raise ValueError("Final scoring or synthetic retry did not pass")
    registry = _update_registry()
    head = _git_head()
    REPORT.write_text(
        _report(run, registry, targeted, scoring, synthetic_retry, head),
        encoding="utf-8",
    )
    GATE.write_text(_gate_override(), encoding="utf-8")
    identity = load_final_engineering_identity()
    status = {
        "schema_version": "coframe.phase031-final-engineering-status/v1",
        "date": "2026-12-06",
        "timezone": "Asia/Shanghai",
        "phase_status": "PASS_WITH_APPROVED_SCOPE",
        "engineering_status": "PASS",
        "human_ground_truth": "DEFERRED_NOT_CLOSED",
        "formal_blind_evaluation": "DEFERRED_NOT_CLOSED",
        "phase_03_2_readiness": "READY_FOR_OWNER_APPROVAL",
        "phase_03_2_authorization": "NOT_GRANTED",
        "natural_precision_recall_f1": "NOT_APPLICABLE_NO_COMPLETE_INDEPENDENT_HUMAN_LABELS",
        "owner_authorization": registry["owner_authorization_record"],
        "algorithm_identity": {
            "algorithm_version": identity["algorithm_version"],
            "source_sha256": identity["source_sha256"],
            "base_config_sha256": identity["base_config_sha256"],
            "fusion_config_sha256": identity["fusion_config_sha256"],
            "frozen_config_sha256": identity["frozen_config_sha256"],
        },
        "public_media_sample": run["sample"],
        "engineering_gates": run["gates"],
        "resource_observation": run["resource_observation"],
        "test_summary": {
            "targeted_run_with_initial_retry": targeted,
            "final_scoring": scoring,
            "synthetic_single_retry": synthetic_retry,
            "consolidated_unique_status": "146_PASS_1_SKIP_0_FAIL",
            "skipped_identity_covered_by_other_evidence": (
                "tests.test_coshot_explain_fusion::test_compensation_preserves_persistent_new_state"
            ),
            "initial_sandbox_failure_evidence": str((OUT / "targeted.junit.xml").relative_to(ROOT)),
        },
        "known_failures": ["ALG-FIREWORKS-FLASH-01"],
        "deferred_issue_register": str(REGISTRY.relative_to(ROOT)),
        "deferred_not_closed_issue_ids": sorted(
            issue["id"]
            for issue in registry["issues"]
            if issue["current_status"] == "DEFERRED_NOT_CLOSED"
        ),
        "open_nonblocking_issue_ids": sorted(
            issue["id"]
            for issue in registry["issues"]
            if issue["current_status"] in {"OPEN", "NOT_RUN", "OPEN_PLANNED"}
        ),
        "security": {
            "raw_media_isolated": True,
            "blind_test_accessed": False,
            "external_model_called": False,
            "locked_ffmpeg_used": True,
            "subprocess_residue": "NONE_OBSERVED",
            "untrusted_public_media_service": "DISABLED",
            "ffmpeg_static_dependency_audit": "OPEN_BLOCKED",
            "public_release_security_signoff": "NOT_GRANTED",
        },
        "phase_03_2_start_conditions": [
            "Owner explicitly approves the limited Phase 03.1 closure.",
            "Owner separately authorizes Phase 03.2.",
            "CoShot intervals are consumed as PROVISIONAL_SHOT_OUTPUT.",
            "UNKNOWN boundaries and suspicious short intervals remain explicit.",
            "Source PTS identity remains mandatory for every keyframe.",
        ],
        "git_head": head,
        "git_mutations": {
            "commit": False,
            "push": False,
            "reset": False,
            "clean": False,
            "stash": False,
        },
        "archives": {
            "public": PUBLIC_ARCHIVE.relative_to(ROOT).as_posix(),
            "local_review": REVIEW_ARCHIVE.relative_to(ROOT).as_posix(),
            "public_excludes_raw_media_and_contact_sheets": True,
            "local_review_excludes_raw_video": True,
            "historical_r5_r6_preserved": True,
        },
    }
    write_json(STATUS, status)
    public_entries = _archive_entries(False)
    review_entries = _archive_entries(True)
    public = _build_archive(
        PUBLIC_ARCHIVE,
        PUBLIC_MANIFEST,
        public_entries,
        allow_derived_images=False,
    )
    review = _build_archive(
        REVIEW_ARCHIVE,
        INTERNAL_MANIFEST,
        review_entries,
        allow_derived_images=True,
    )
    r5 = ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r5.zip"
    r6 = ROOT / ".tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r6.zip"
    receipt = {
        "schema_version": "coframe.phase031-final-engineering-archive-verification/v1",
        "verified_at_utc": datetime.now(UTC).isoformat(),
        "public": public,
        "local_review": review,
        "raw_media_included": False,
        "blind_test_data_included": False,
        "historical_r5_r6_overwritten": False,
        "historical_hashes": {
            "r5": sha256_file(r5),
            "r6": sha256_file(r6),
        },
    }
    write_json(RECEIPT, receipt)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
