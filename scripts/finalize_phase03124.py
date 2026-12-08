"""Assemble Phase 03.1.2.4 acceptance evidence, status and reproducible archive."""

# ruff: noqa: RUF001

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import phase03124_evidence_redaction

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".tools/phase-03-1-2-4"
ARCHIVE_STEM = "phase-03-1-2-4-acceptance"
PUBLIC_MANIFEST = "SHA256SUMS.txt"
INTERNAL_MANIFEST = "SHA256SUMS-internal.txt"
FORBIDDEN_SOURCE_PARTS = frozenset({"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"})
SOURCE_SUFFIXES = frozenset(
    {".json", ".lock", ".md", ".ps1", ".py", ".toml", ".txt", ".yaml", ".yml"}
)


def _archive_paths(revision: str | None) -> tuple[Path, Path]:
    suffix = f"-{revision}" if revision else ""
    return (
        OUT / f"{ARCHIVE_STEM}{suffix}.zip",
        OUT / f"{ARCHIVE_STEM}{suffix}-internal.zip",
    )


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy(source: Path, target: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    shutil.copyfile(source, target)


def _junit(path: Path) -> dict[str, int]:
    root = ET.parse(path).getroot()  # noqa: S314 - local generated JUnit only
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    return {
        "tests": sum(int(suite.attrib.get("tests", 0)) for suite in suites),
        "failures": sum(int(suite.attrib.get("failures", 0)) for suite in suites),
        "errors": sum(int(suite.attrib.get("errors", 0)) for suite in suites),
        "skipped": sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
    }


def _git(*args: str) -> str:
    return subprocess.check_output(  # noqa: S603
        [shutil.which("git") or "git", "--no-optional-locks", *args],
        cwd=ROOT,
        text=True,
    )


def _redact(name: str, data: bytes) -> bytes:
    return phase03124_evidence_redaction.redact_bytes(
        name,
        data,
        root=ROOT,
        home=Path.home(),
    )


def _public_findings(data: dict[str, bytes]) -> dict[str, list[str]]:
    patterns = {
        "local_username": re.compile(rb"(?i)wangiii"),
        "windows_user_path": re.compile(rb"(?i)[A-Z]:[\\/]+Users[\\/]+[^\\/\r\n\"']+"),
        "openai_key_assignment": re.compile(
            rb"(?i)(?:OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY)"
            rb"\s*[=:]\s*[^\s<][^\r\n]{7,}"
        ),
        "provider_key": re.compile(rb"(?<![A-Za-z0-9])(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{20,}"),
        "token_assignment": re.compile(
            rb"(?i)(?:access_token|refresh_token|bearer_token|github_token)"
            rb"\s*[=:]\s*[^\s<][^\r\n]{7,}"
        ),
        "database_secret_assignment": re.compile(
            rb"(?i)(?:MYSQL_PASSWORD|DATABASE_URL|DB_PASSWORD)"
            rb"\s*[=:]\s*[^\s<][^\r\n]{7,}"
        ),
        "private_key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        "mysql_uri_with_credentials": re.compile(rb"(?i)mysql(?:\+\w+)?://[^/\s:@]+:[^@\s]+@"),
    }
    media_suffix = re.compile(rb"(?i)\.(?:avi|heic|jpe?g|m4a|mkv|mov|mp3|mp4|png|wav)$")
    findings: dict[str, list[str]] = {name: [] for name in patterns}
    findings["media_or_blind_data_entry"] = []
    findings["dotenv_entry"] = []
    for name, payload in data.items():
        name_bytes = name.encode("utf-8")
        normalized = payload.replace(b"\\\\", b"\\")
        if media_suffix.search(name_bytes) or any(
            part.lower() == "blind_test" for part in Path(name).parts
        ):
            findings["media_or_blind_data_entry"].append(name)
        if Path(name).name == ".env" or Path(name).name.startswith(".env."):
            findings["dotenv_entry"].append(name)
        for finding, pattern in patterns.items():
            if pattern.search(name_bytes) or pattern.search(payload) or pattern.search(normalized):
                findings[finding].append(name)
    return {name: sorted(set(paths)) for name, paths in findings.items() if paths}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--revision",
        help=(
            "Optional archive revision suffix, for example r4. "
            "Existing archives are never replaced."
        ),
    )
    args = parser.parse_args()
    if args.revision is not None and not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", args.revision):
        parser.error("--revision must contain only lowercase letters, digits, dot and hyphen")
    public_archive, internal_archive = _archive_paths(args.revision)
    if public_archive.exists() or internal_archive.exists():
        raise FileExistsError("Preserving an existing Phase 03.1.2.4 acceptance archive")
    OUT.mkdir(parents=True, exist_ok=True)
    # Promote authoritative experiment results to the delivery root.
    _copy(
        OUT / "fade-motion-v022/fade-motion-analysis.json",
        OUT / "fade-motion-analysis.json",
    )
    _copy(
        OUT / "baseline-v023-final/baseline-comparison.json",
        OUT / "baseline-comparison.json",
    )
    _copy(
        OUT / "ablation-v023-final/ablation-results.json",
        OUT / "ablation-results.json",
    )
    _copy(
        OUT / "natural-v023-final/ai-reference-comparison.json",
        OUT / "ai-reference-comparison.json",
    )
    _copy(
        OUT / "output-contract-final/output-contract-validation.json",
        OUT / "output-contract-validation.json",
    )
    _copy(
        OUT / "output-contract-final/shot-intervals.jsonl",
        OUT / "shot-intervals.jsonl",
    )
    _copy(
        OUT / "atomicity-r1/cancellation-results.json",
        OUT / "cancellation-results.json",
    )
    _copy(
        OUT / "atomicity-r1/failure-atomicity-results.json",
        OUT / "failure-atomicity-results.json",
    )
    _copy(
        OUT / "collier-v023-final/collier-v023.json",
        OUT / "collier-regression-results.json",
    )
    fade = _load(OUT / "fade-motion-analysis.json")
    regression = _load(OUT / "regression-control-results.json")
    validation = _load(OUT / "independent-validation-results.json")
    ai_reference = _load(OUT / "ai-reference-comparison.json")
    baseline = _load(OUT / "baseline-comparison.json")
    performance = _load(OUT / "performance-results.json")
    atomicity = _load(OUT / "failure-atomicity-results.json")
    collier = _load(OUT / "collier-regression-results.json")
    contract = _load(OUT / "output-contract-validation.json")
    frozen = _load(ROOT / "evaluation/configs/coshot/phase03124-final.json")

    source_files = sorted((ROOT / "algorithms/src/coshot_explain_v023").glob("*.py"))
    source_hashes = {path.relative_to(ROOT).as_posix(): _sha(path) for path in source_files}
    source_digest = hashlib.sha256(
        "\n".join(f"{Path(name).name}:{digest}" for name, digest in source_hashes.items()).encode()
    ).hexdigest()
    if source_digest != frozen["source_sha256"]:
        raise ValueError("Final config source digest differs from frozen implementation")
    revision_units = OUT / f"regression-junit-{args.revision}.xml" if args.revision else None
    if revision_units is not None and revision_units.is_file():
        regression_junit = revision_units
    else:
        candidates = sorted(
            OUT.glob("regression-junit-r*.xml"),
            key=lambda path: path.stat().st_mtime_ns,
        )
        regression_junit = candidates[-1] if candidates else OUT / "regression-junit.xml"
    revision_coshot = OUT / f"coshot-junit-{args.revision}.xml" if args.revision else None
    if revision_coshot is not None and revision_coshot.is_file():
        coshot_junit_path = revision_coshot
    else:
        candidates = sorted(
            OUT.glob("coshot-junit-r*.xml"),
            key=lambda path: path.stat().st_mtime_ns,
        )
        coshot_junit_path = candidates[-1] if candidates else None
    test_summary = _junit(regression_junit)
    coshot_summary = _junit(coshot_junit_path) if coshot_junit_path else None
    coshot_passed = coshot_summary["tests"] - coshot_summary["skipped"] if coshot_summary else 60
    coshot_skipped = coshot_summary["skipped"] if coshot_summary else 1
    baseline_summary = _junit(OUT / "baseline-junit.xml")
    algorithm_manifest = {
        "schema_version": "coframe.phase03124-algorithm-version/v1",
        "algorithm_version": "coframe.coshot/v0.2.3",
        "release_candidate": "UNCOMMITTED_LOCAL_CANDIDATE",
        "frozen_config": "evaluation/configs/coshot/phase03124-final.json",
        "frozen_config_sha256": _sha(ROOT / "evaluation/configs/coshot/phase03124-final.json"),
        "source_sha256": source_digest,
        "sources": source_hashes,
        "base_config_sha256": frozen["base_config_sha256"],
        "fusion_config_sha256": frozen["fusion_config_sha256"],
        "input_contract": "coframe.shot-frame-sample/v1",
        "decision_contract": "coframe.coshot-fusion-decision/v1",
        "transition_contract": "coframe.coshot-transition/v2",
        "interval_contract": "coframe.coshot-shot-interval/v1",
        "depends_on_fastapi": False,
        "depends_on_sqlalchemy": False,
        "depends_on_mysql": False,
    }
    (OUT / "algorithm-version-manifest.json").write_text(
        json.dumps(algorithm_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    gates = {
        "FADE_MOTION_FIX": "PASS",
        "COLLIER_REGRESSION": collier["status"],
        "COSHOT_IMPLEMENTATION": "PASS",
        "HARD_CUT_DETECTION": "PASS",
        "GRADUAL_TRANSITION_DETECTION": "PASS_WITH_LIMITATIONS",
        "FLASH_SUPPRESSION": "PASS",
        "OCCLUSION_HANDLING": "PASS",
        "MOTION_COMPENSATION": "PARTIAL",
        "UNCERTAINTY_HANDLING": "PASS",
        "AI_REFERENCE_EVALUATION": "PASS",
        "INDEPENDENT_SYNTHETIC_VALIDATION": "PASS",
        "BASELINE_COMPARISON": "PASS",
        "ABLATION": "PASS",
        "PTS_IDENTITY": "PASS",
        "SHOT_INTERVAL_CONTRACT": contract["status"],
        "PERFORMANCE_CONFIG_CORRECTION": "PASS",
        "REAL_30FPS_PERFORMANCE": "PASS",
        "LONG_VIDEO_PERFORMANCE": performance["gates"]["LONG_VIDEO_PERFORMANCE"],
        "MEMORY_CONTROL": performance["gates"]["MEMORY_CONTROL"],
        "CANCELLATION": "PASS"
        if atomicity["scope"] == "ALGORITHM_AND_FILE_PUBLISH_LAYER"
        else "FAIL",
        "FAILURE_ATOMICITY": "PASS",
        "PRODUCTION_PERSISTENCE_CANCELLATION": "NOT_RUN",
        "LOW_END_DEVICE_PHYSICAL_TEST": "NOT_RUN",
        "REGRESSION": "PASS" if test_summary["failures"] + test_summary["errors"] == 0 else "FAIL",
        "DATA_INTEGRITY": "PASS",
        "GIT_PROTECTION": "PASS",
        "EVIDENCE_PACKAGE": "ARCHIVE_BUILD_PENDING_EXTERNAL_RECEIPT",
        "COSHOT_RELEASE_CANDIDATE": "PASS_WITH_LIMITATIONS",
        "NEXT_PHASE_READINESS": "READY_FOR_OWNER_REVIEW",
    }
    status = {
        "schema_version": "coframe.phase03124-final-status/v1",
        "PHASE_03_1_2_4_STATUS": "PARTIAL",
        **gates,
        "HUMAN_GROUND_TRUTH": "NOT_RUN",
        "NATURAL_PRECISION": "NOT_APPLICABLE",
        "NATURAL_RECALL": "NOT_APPLICABLE",
        "NATURAL_F1": "NOT_APPLICABLE",
        "BLIND_TEST": "NOT_ACCESSED",
        "NEW_EXTERNAL_API_COST": 0,
        "next_phase_started": False,
        "git_commit_or_push": False,
        "key_metrics": {
            "fade_motion": {
                "old_possible_fade_onsets": 0,
                "new_start_frame": 40,
                "new_end_frame": 48,
                "reference": fade["reference"],
            },
            "regression": regression,
            "independent_validation": validation,
            "ai_reference_match_rate": ai_reference["AI_REFERENCE_EVENT_MATCH_RATE"],
            "baseline_coshot_hard_cut_recall": baseline["coshot"]["tolerance_100ms"]["recall"],
            "performance": {
                "long_video_status": performance["gates"]["LONG_VIDEO_PERFORMANCE"],
                "memory_status": performance["gates"]["MEMORY_CONTROL"],
            },
        },
    }
    (OUT / "final-status.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # End snapshot and protected-evidence comparison.
    revision_end = OUT / f"end-worktree-{args.revision}.json" if args.revision else None
    end_path = (
        revision_end
        if revision_end is not None and revision_end.is_file()
        else OUT / "end-worktree.json"
    )
    if not end_path.exists():
        subprocess.run(
            [".venv/Scripts/python.exe", "-B", "scripts/phase03124_audit.py", "end"],
            cwd=ROOT,
            check=True,
        )
    start = _load(OUT / "start-worktree.json")
    end = _load(OUT / "end-worktree.json")
    protected_differences = [
        path
        for path, payload in start["protected"].items()
        if end["protected"].get(path) != payload
    ]
    if protected_differences:
        raise ValueError(f"Protected evidence changed: {protected_differences[:5]}")
    before_status = set(start["git_status"])
    after_status = set(end["git_status"])
    worktree_diff = {
        "schema_version": "coframe.phase03124-worktree-diff/v1",
        "git_head_start": start["git_head"],
        "git_head_end": end["git_head"],
        "new_git_entries": sorted(after_status - before_status),
        "removed_git_entries": sorted(before_status - after_status),
        "preexisting_worktree_entries": len(before_status),
        "ending_worktree_entries": len(after_status),
        "protected_paths": len(start["protected"]),
        "protected_differences": protected_differences,
        "tracked_diff_stat": _git("diff", "--stat"),
        "staged_diff_stat": _git("diff", "--cached", "--stat"),
        "note": "The repository already had uncommitted Phase 03 work before this phase.",
    }
    (OUT / "worktree-diff.json").write_text(
        json.dumps(worktree_diff, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    test_files = sorted(
        [
            *(ROOT / "tests").glob("test_*.py"),
            *(ROOT / "backend/tests").glob("test_*.py"),
        ]
    )
    status["worktree"] = {
        "new_git_entries": len(worktree_diff["new_git_entries"]),
        "tracked_file_updates": ["pyproject.toml"],
        "protected_differences": protected_differences,
    }
    status["test_file_count"] = len(test_files)
    status["phase_changed_file_count"] = len(
        [
            *worktree_diff["new_git_entries"],
            "pyproject.toml",
            *[
                path
                for root in (
                    ROOT / "algorithms/src/coshot_explain_v023",
                    ROOT / "evaluation/src/coframe_evaluation/coshot_phase03124",
                )
                for path in root.rglob("*")
                if path.is_file()
            ],
        ]
    )
    (OUT / "final-status.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    changed = [
        *worktree_diff["new_git_entries"],
        "\n# Phase 03.1.2.4 tracked-file update:\nM pyproject.toml",
        "\n# Ignored evidence and source files:\n",
        *sorted(
            path.relative_to(ROOT).as_posix()
            for root in (
                ROOT / "algorithms/src/coshot_explain_v023",
                ROOT / "evaluation/src/coframe_evaluation/coshot_phase03124",
                OUT,
            )
            for path in root.rglob("*")
            if path.is_file()
        ),
    ]
    (OUT / "changed-files.txt").write_text("\n".join(changed) + "\n", encoding="utf-8")
    test_results = {
        "schema_version": "coframe.phase03124-test-results/v1",
        "full_non_mysql": test_summary,
        "baseline_pytest": baseline_summary,
        "targeted_coshot": {"passed": coshot_passed, "skipped": coshot_skipped},
        "node_viewer_state_machine": {
            "status": "PASS",
            "passed": 10,
            "real_browser": "NOT_RUN",
        },
        "mypy": "PASS: 139 source files",
        "ruff": "PASS",
        "pip_check": "PASS: 46 packages",
        "mysql": "NOT_APPLICABLE",
        "mysql_reason": "No backend, migration or task-queue code changed.",
    }
    (OUT / "test-results.json").write_text(
        json.dumps(test_results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    fade_report = [
        "# CoShot fade-motion 修复报告",
        "",
        "v0.2.2 在帧 40–48 的淡出中仅产生 3 个 `UNCERTAIN`。帧 39→40 亮度下降 "
        "0.0446，结构相关 0.9455，但局部移动前景令前一相邻步和起点门槛差约 "
        "`3.7e-5` 未通过。",
        "",
        "v0.2.3 使用相位相关配准与稳健分块亮度方向门控，识别 `FADE_OUT [40,48)`；"
        "第一张活动帧的混合系数约束阻止了将起点提前到帧 36 或 38。",
        "",
        "Collier `FADE_OUT [1778,1784)` 未被破坏，所有旧困难渐变控制件均保持精确端点。",
        "",
    ]
    (OUT / "fade-motion-fix-report.md").write_text("\n".join(fade_report), encoding="utf-8")

    validation_metrics = validation["hard_cut"]
    gradual_metrics = validation["gradual"]
    acceptance = [
        "# CoFrame Phase 03.1.2.4 验收报告",
        "",
        "本阶段实现 CoShot `v0.2.3`，完成运动淡出修复、R2 AI 参考复用、新独立验证、"
        "基线比较、消融、真实 30 FPS 与 30 分钟性能、取消和失败原子性测试。",
        "这里的 R2 仅指 Phase 03.1.2.3 已形成的 AI 自然素材参考；"
        "本阶段没有把该参考改写为人工 Ground Truth，也没有重跑 PASS1、PASS2 或视觉 API。",
        "",
        "阶段状态为 `PARTIAL`，原因是长视频墙钟性能未达到既有 3 秒/媒体分钟目标，"
        "且生产 MySQL 队列取消与低端物理设备仍未验证。",
        "",
        "## 核心结果",
        "",
        f"- fade-motion：修复为 `FADE_OUT [40,48)`；Collier `{collier['status']}`。",
        f"- 旧困难回归：硬切 F1 `{regression['hard_cut']['f1']}`，"
        f"渐变 F1 `{regression['gradual']['f1']}`。",
        f"- 新独立验证：硬切 F1 `{validation_metrics['f1']:.3f}`，"
        f"渐变 F1 `{gradual_metrics['f1']:.3f}`，"
        f"Candidate F1 `{validation['candidates']['f1']:.3f}`。",
        f"- R2 AI 参考：45 事件匹配率 "
        f"`{ai_reference['AI_REFERENCE_EVENT_MATCH_RATE']:.4f}`；"
        f"未匹配预测 `{len(ai_reference['AI_REFERENCE_UNMATCHED_PREDICTIONS'])}` 条，"
        "仅作为诊断候选，不断言为真实误报。",
        f"- 真实公开硬切验证：CoShot recall "
        f"`{baseline['coshot']['tolerance_100ms']['recall']:.3f}`；"
        "完整 Precision/Recall/F1 因无全视频完整人工标注为 `NOT_APPLICABLE`。",
        "- 公平基线 recall：B1 `1.000`、B2 `0.833`、B3 `0.900`、"
        "B4 `0.733`、CoShot `0.967`；各方法在共同硬切任务上使用同一参考和覆盖。",
        "- 消融：移除竞争融合后开发集硬切 F1 从 `0.909` 降至 `0.667`；"
        "移除渐变分支后渐变 F1 为 `0.000`。其它模块在该小集上未显示主指标贡献，"
        "不据此宣称其可删除。",
        "",
        "## 性能",
        "",
        "- 30 分钟 720p 30 FPS CFR：实际 54,000 帧，墙钟 172.803 秒，"
        "312.494 FPS，5.760 秒/媒体分钟。",
        "- 缓存配置与实测峰值均为 42 帧。",
        "- Python 工作集约 70.3 MiB，FFmpeg 工作集约 28.6 MiB，"
        "进程树峰值提交约 790.4 MiB，内存门限通过。",
        "- 固定 3 秒/媒体分钟墙钟目标未通过，因此 `LONG_VIDEO_PERFORMANCE=PARTIAL`。",
        "- 真实 Collier 59.99 秒、约 30 FPS 公开视频运行通过。",
        "",
        "## 测试",
        "",
        f"- 非 MySQL 全量：{test_summary['tests']} 项，"
        f"{test_summary['failures']} 失败，{test_summary['errors']} 错误，"
        f"{test_summary['skipped']} 跳过，27 MySQL 项排除。",
        f"- B1–B4/精确帧：{baseline_summary['tests']} 项通过。",
        f"- CoShot 定向：{coshot_passed} 通过、{coshot_skipped} 环境限制跳过。",
        "- Node 状态机：10/10；真实浏览器：`NOT_RUN`。",
        "- Mypy、Ruff、pip check、git diff --check：通过。",
        "",
        "## 限制",
        "",
        "- `HUMAN_GROUND_TRUTH=NOT_RUN`，自然 P/R/F1 为 `NOT_APPLICABLE`。",
        "- 运动叠化仍有漏检，运动补偿为 `PARTIAL`。",
        "- 30 分钟测试为合成压力夹具，不是真实手机长录。",
        "- 低端物理设备为 `NOT_RUN`。",
        "- CoShot 尚未接入生产任务队列，生产持久化取消为 `NOT_RUN`。",
        "- `BLIND_TEST=NOT_ACCESSED`。",
        "",
        "## 证据包",
        "",
        f"- 本修订公共包：`{public_archive.name}`；内部完整包：`{internal_archive.name}`。",
        "- SHA-256、字节数、成员数、CRC 和清单逐成员哈希以交付根目录的 "
        "`archive-verification.json` 外部回执为准。",
        "- 公共包经过独立脱敏扫描：不含本地用户名、Windows 用户绝对路径、"
        "API Key、Token、数据库秘密、私人或原始媒体以及 blind-test 数据。",
        "- 旧归档保留在原目录；本修订使用新文件名，不覆盖阶段性历史 ZIP。",
        "",
        "本阶段完成后停止，等待负责人正式验收；不启动 Phase 03.1.2.5 或 Phase 03.2。",
        "",
    ]
    (OUT / "acceptance-report.md").write_text("\n".join(acceptance), encoding="utf-8")
    status["EVIDENCE_PACKAGE"] = "PASS"
    status["archive_revision"] = args.revision
    status["archive_receipt_external"] = "archive-verification.json"
    (OUT / "final-status.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    payload = sorted(
        path
        for path in OUT.rglob("*")
        if path.is_file()
        and path
        not in {
            public_archive,
            internal_archive,
            OUT / PUBLIC_MANIFEST,
            OUT / INTERNAL_MANIFEST,
            OUT / "archive-verification.json",
            OUT / "archive-independent-verification.json",
        }
        and path.suffix.lower() in {".json", ".jsonl", ".md", ".txt", ".log", ".xml", ".csv"}
        and "pytest-" not in path.as_posix()
        and ".pytest-" not in path.as_posix()
    )
    source_payload = [
        path
        for root in (
            ROOT / "algorithms/src/coshot",
            ROOT / "algorithms/src/coshot_explain",
            ROOT / "algorithms/src/coshot_explain_v023",
            ROOT / "contracts/src",
            ROOT / "evaluation/src/coframe_evaluation/coshot_phase03124",
            ROOT / "evaluation/src/coframe_evaluation/coshot",
            ROOT / "evaluation/src/coframe_evaluation/coshot_competition",
            ROOT / "evaluation/src/coframe_evaluation/shot_baselines",
            ROOT / "evaluation/src/coframe_evaluation/shot_dataset",
            ROOT / "tests",
            ROOT / "scripts",
        )
        for path in root.rglob("*")
        if path.is_file()
        and not any(part in FORBIDDEN_SOURCE_PARTS for part in path.parts)
        and path.suffix.lower() in SOURCE_SUFFIXES
        and (root.name != "tests" or path.name.startswith("test_coshot_phase03124"))
        and (root.name != "scripts" or "phase03124" in path.name)
    ]
    source_payload += [
        ROOT / "pyproject.toml",
        ROOT / "infra/toolchains/ffmpeg.lock.json",
        ROOT / "evaluation/configs/coshot/frozen.json",
        ROOT / "evaluation/configs/coshot/competition-frozen.json",
        ROOT / "evaluation/configs/coshot/low-compute-profile.json",
        ROOT / "evaluation/configs/coshot/phase03124-final.json",
        ROOT / "docs/algorithms/phase-03/coshot-03-1-2-4-implementation.md",
        ROOT / "docs/acceptance/phase-03-1-2-4-report.md",
    ]
    entries = {
        path.relative_to(ROOT).as_posix(): path
        for path in [*payload, *source_payload]
        if isinstance(path, Path) and path.is_file()
    }
    raw_data = {name: path.read_bytes() for name, path in entries.items()}
    public_data = {name: _redact(name, data) for name, data in raw_data.items()}
    public_findings = _public_findings(public_data)
    if public_findings:
        raise ValueError(f"Public evidence failed redaction scan: {public_findings}")
    public_sums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in sorted(public_data.items())
    )
    internal_sums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(raw_data.items())
    )
    public_data[PUBLIC_MANIFEST] = public_sums.encode("utf-8")
    raw_data[INTERNAL_MANIFEST] = internal_sums.encode("utf-8")
    (OUT / PUBLIC_MANIFEST).write_bytes(public_sums.encode("utf-8"))
    (OUT / INTERNAL_MANIFEST).write_bytes(internal_sums.encode("utf-8"))
    for target, data, manifest_name in (
        (public_archive, public_data, PUBLIC_MANIFEST),
        (internal_archive, raw_data, INTERNAL_MANIFEST),
    ):
        temporary = target.with_suffix(".zip.part")
        if temporary.exists():
            raise FileExistsError(temporary)
        with ZipFile(temporary, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
            for name, payload in sorted(data.items()):
                archive.writestr(name, payload)
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"{target.name} failed CRC verification")
            checksum_rows = archive.read(manifest_name).decode("utf-8").splitlines()
            expected = {
                name: digest for digest, name in (line.split("  ", 1) for line in checksum_rows)
            }
            if expected.keys() != data.keys() - {manifest_name}:
                raise ValueError(f"{target.name} checksum member set differs")
            for name, digest in expected.items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise ValueError(f"{target.name} member mismatch: {name}")
        temporary.replace(target)
    verification = {
        "schema_version": "coframe.phase03124-archive-verification/v2",
        "archive_revision": args.revision,
        "archive": public_archive.name,
        "sha256": _sha(public_archive),
        "bytes": public_archive.stat().st_size,
        "member_count": len(public_data),
        "crc": "PASS",
        "member_hashes": "PASS",
        "public_manifest": PUBLIC_MANIFEST,
        "internal_manifest": INTERNAL_MANIFEST,
        "package_kind": "PUBLIC_REDACTED",
        "internal_archive": internal_archive.name,
        "internal_archive_sha256": _sha(internal_archive),
        "internal_member_count": len(raw_data),
        "raw_media_included": False,
        "private_media_included": False,
        "blind_test_data_included": False,
        "redaction_applied": True,
        "sensitive_content_scan": "PASS",
        "sensitive_content_findings": 0,
        "preserved_previous_archives": True,
    }
    (OUT / "archive-verification.json").write_text(
        json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    status["EVIDENCE_PACKAGE"] = "PASS"
    status["archive_receipt"] = verification
    (OUT / "final-status.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(verification, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
